"""Runs in the selected WSL distribution, under the same user as the TUI."""
import base64
import fcntl
import getpass
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request


def emit(**fields):
    print(json.dumps(fields, ensure_ascii=False), flush=True)


def require(ok, message):
    if not ok:
        raise ValueError(message)


def command(args, timeout=40):
    proc = subprocess.run(args, stdin=subprocess.DEVNULL, capture_output=True,
                          encoding="utf-8", errors="replace", timeout=timeout)
    if proc.returncode:
        diagnostic = (proc.stderr + proc.stdout).lower()
        hint = ""
        if any(word in diagnostic for word in ("password", "unauthorized", "401")):
            hint = ". Check WSL server authentication or use the same user's shared service"
        raise ValueError(f"{Path(args[0]).name} {args[1]} exited {proc.returncode}{hint}")
    return proc.stdout.strip()


def executable(explicit):
    home = Path.home()
    paths = [explicit] if explicit else [
        shutil.which("opencode"), home / ".opencode/bin/opencode", home / ".local/bin/opencode",
        home / ".local/share/pnpm/opencode", home / ".bun/bin/opencode"]
    for path in filter(None, paths):
        candidate = Path(path)
        if candidate.is_absolute() and candidate.is_file() and os.access(candidate, os.X_OK):
            require(candidate.resolve().suffix.lower() != ".exe", "Select a WSL-native OpenCode executable")
            return str(candidate)
    raise ValueError("WSL OpenCode executable missing. Supply --bin with its absolute Linux path or install OpenCode for this user.")


def validate_server(url):
    parts = urllib.parse.urlsplit(url)
    require(parts.scheme == "http" and parts.hostname in {"localhost", "127.0.0.1", "::1"}
            and parts.port and not parts.username and not parts.password
            and parts.path in {"", "/"} and not parts.query and not parts.fragment,
            "--server requires http://loopback:port")
    return url.rstrip("/")


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


class Connection:
    def __init__(self, request):
        self.project = str(Path.cwd().resolve())
        expected = request["project"]
        if not expected.startswith("/"):
            expected = command(["wslpath", "-a", "-u", expected])
        require(Path(expected).resolve(strict=True) == Path(self.project),
                "WSL did not enter the requested project directory")
        self.bin = executable(request["bin"])
        self.version = command([self.bin, "--version"])
        help_text = command([self.bin, "run", "--help"])
        cli_only = request.get("cli_only", False)
        self.session_flag = "-s" if cli_only and re.search(r"(?<!\S)-s\b", help_text) else "--session"
        self.modern = "--server" in help_text and (cli_only or re.search(r"\bv?2\.\d+\.", self.version) is not None)
        legacy = "--attach" in help_text and re.search(r"\bv?1\.\d+\.", self.version)
        if cli_only:
            require(self.modern and request.get("server"), "CLI-only requires run --server and an explicit loopback URL")
        require((self.modern or legacy) and all(x in help_text for x in ("--format", self.session_flag, "--agent")),
                f"Unsupported run capabilities in {self.version}")
        self.server = validate_server(request["server"]) if request["server"] else None
        self.target = ["--server" if self.modern else "--attach", self.server] if self.server else []

    def check_service(self):
        if self.modern and not self.server:
            # A private server's empty activity map cannot establish that a TUI is idle.
            info = self.api("/info")
            service_url = validate_server(command([self.bin, "service", "status"]))
            require(service_url in info.get("urls", []), "CLI is not using the reported shared service")

    def api(self, path, body=None, timeout=12):
        if self.modern:
            args = [self.bin, "api", "POST" if body is not None else "GET", "/api" + path, *self.target]
            if body is not None:
                args.extend(["--data", json.dumps(body)])
            return json.loads(command(args))
        require(self.server, "OpenCode 1.x needs --server pointing at the target TUI/serve loopback endpoint for supervised dispatch")
        url = self.server + path + ("&" if "?" in path else "?") + urllib.parse.urlencode({"directory": self.project})
        req = urllib.request.Request(url, data=json.dumps(body).encode() if body is not None else None,
                                     headers={"Content-Type": "application/json", "Accept": "application/json"})
        password = os.getenv("OPENCODE_SERVER_PASSWORD")
        if password:
            credentials = os.getenv("OPENCODE_SERVER_USERNAME", "opencode") + ":" + password
            req.add_header("Authorization", "Basic " + base64.b64encode(credentials.encode()).decode())
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())
        with opener.open(req, timeout=timeout) as response:
            return json.load(response)

    def run(self, sid, phase, model, task):
        if self.modern:
            args = [self.bin, "run", *self.target, self.session_flag, sid, "--agent", phase, "--format", "json"]
            if model:
                args.extend(["--model", model])
            # Pass the packet literally, even if it contains quotes, shell syntax or newlines.
            proc = subprocess.run([*args, "--", task], stdin=subprocess.DEVNULL, capture_output=True,
                                  encoding="utf-8", errors="replace", timeout=900)
            return result(proc.stdout, proc.returncode, sid)
        body = {"agent": phase, "parts": [{"type": "text", "text": task}]}
        if model:
            provider, _, name = model.partition("/")
            require(provider and name, "Use provider/model for --model")
            body["model"] = {"providerID": provider, "modelID": name}
        row = self.api(f"/session/{sid}/message", body, timeout=900)
        info = row["info"]
        require(info.get("sessionID") == sid and info.get("role") == "assistant" and info.get("id")
                and info.get("finish") in {"stop", "end_turn"} and not info.get("error"),
                "Incomplete OpenCode server reply; inspect session history")
        content = "\n".join(p["text"] for p in row["parts"] if p.get("type") == "text")
        require(content.strip(), "Empty assistant reply")
        return {"message": info["id"], "text": content}

    def info(self, sid):
        row = self.api("/session/" + sid)
        if self.modern:
            row = row["data"]
        directory = row.get("location", {}).get("directory") if self.modern else row.get("directory")
        require(row.get("id") == sid and directory and Path(directory).resolve() == Path(self.project),
                "Session does not belong to the selected project")
        return row

    def state(self, sid):
        self.check_service()
        self.info(sid)
        active = self.api("/session/active")["data"] if self.modern else self.api("/session/status")
        require(isinstance(active, dict) and all(re.fullmatch(r"ses_[\w-]+", k) and isinstance(v, dict)
                                                and "type" in v for k, v in active.items()), "Unknown status response")
        if sid not in active:
            return "idle"
        return active[sid]["type"]

    def sessions(self):
        if self.server and not self.modern:
            rows = self.api("/session")
        else:
            rows = json.loads(command([self.bin, "session", "list", "--format", "json", *self.target]))
        require(isinstance(rows, list), "Unknown session list response")
        return [{k: row.get(k) for k in ("id", "title", "directory")} for row in rows
                if row.get("directory") and Path(row["directory"]).resolve() == Path(self.project)]

    def history(self, sid):
        self.info(sid)
        rows = self.api(f"/session/{sid}/message?limit=20")
        rows = rows["data"] if self.modern else rows
        result = []
        for row in rows:
            info = row if self.modern else row["info"]
            kind = info.get("type") if self.modern else info.get("role")
            parts = row.get("content", []) if self.modern else row.get("parts", [])
            content = "\n".join(p.get("text", "") for p in parts if p.get("type") == "text")
            item = {"id": info.get("id"), "type": kind}
            if kind == "assistant":
                item["text"] = content[:8000]
                item["finish"] = info.get("finish")
            if kind == "user":
                tag = re.search(r"\[bridge ([0-9a-f]{20})\]", info.get("text", "") or content)
                item["bridge_id"] = tag.group(1) if tag else None
            if kind == "idle":
                item["outcome"] = info.get("outcome")
            result.append(item)
        return result


def result(stdout, returncode, sid):
    texts, finish, message_id = [], None, None
    for line in stdout.splitlines():
        event = json.loads(line)
        require(event.get("sessionID") == sid, "Uncorrelated run event")
        part = event.get("part", {})
        if event.get("type") == "error":
            err = event.get("error", {})
            raise ValueError(f"OpenCode error: {err.get('type') or err.get('name') or 'unknown'}")
        if event.get("type") == "step_start":
            finish, texts, message_id = None, [], part.get("messageID")
        elif event.get("type") in {"text", "step_finish"}:
            require(message_id and part.get("messageID") == message_id, "Uncorrelated message part")
            if event["type"] == "text":
                texts.append(part["text"])
            else:
                finish = part.get("reason")
    require(returncode == 0 and finish in {"stop", "end_turn"} and any(texts),
            f"Incomplete response (exit={returncode}, finish={finish})")
    return {"message": message_id, "text": "\n".join(texts)}


def receipt_root():
    return Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local/state") / "claude-opencode-bridge"


def read_marker(path):
    return path.read_text(encoding="ascii").strip() if path.exists() else None


def plan_marker(req, conn, message):
    if req.get("cli_only"):
        return json.dumps([conn.server, conn.project, message])
    return message


def latest_plan(req, conn, sid):
    marker = read_marker(receipt_root() / (sid + ".plan"))
    if marker and marker.startswith("["):
        server, project, message = json.loads(marker)
        if req.get("cli_only") and (server, project) == (conn.server, conn.project):
            return message
        return None
    return None if req.get("cli_only") else marker


def dispatch(conn, req, sid):
    root = receipt_root()
    root.mkdir(parents=True, exist_ok=True, mode=0o700)
    pending = root / (sid + ".pending")
    plan = root / (sid + ".plan")
    with (root / (sid + ".lock")).open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if req.get("cli_only"):
            require(req["operation"] == "send" and req.get("tui_confirmed"),
                    "Confirm the session, project and idle state in the target TUI before sending")
        else:
            require(conn.state(sid) == "idle", "Session is active; submission blocked")
        if req["operation"] == "reconcile":
            key = req["bridge_id"]
            require(key and read_marker(pending) == key, "Pending receipt does not match")
            require(any(m.get("bridge_id") == key for m in conn.history(sid)),
                    "No matching user message in recent history. Inspect the TUI; use a fresh session if delivery remains unknown.")
            pending.unlink()
            emit(state="delivery_confirmed", session=sid, bridge_id=key)
            return
        require(not pending.exists(), "Previous delivery is unresolved. Inspect status and history.")
        if req["phase"] == "build":
            require(req.get("approved_plan") and latest_plan(req, conn, sid) == req["approved_plan"],
                    "Build requires the latest bridge plan message ID from this session")
        key = hashlib.sha256((sid + "\0" + req["phase"] + "\0" + req["task"]).encode()).hexdigest()[:20]
        receipt = root / (sid + "-" + key)
        require(not receipt.exists(), "This assignment already has a receipt. Inspect status and history before any follow-up.")
        if req["phase"] == "plan":
            plan.unlink(missing_ok=True)
        pending.write_text(key, encoding="ascii")
        with receipt.open("x", encoding="ascii") as log:
            log.write("dispatching\n")
        emit(state="dispatching", session=sid, bridge_id=key)
        answer = conn.run(sid, req["phase"], req["model"], f"[bridge {key}]\n" + req["task"])
        with receipt.open("a", encoding="ascii") as log:
            log.write("returned\n")
        if req["phase"] == "plan":
            plan.write_text(plan_marker(req, conn, answer["message"]), encoding="ascii")
        pending.unlink()
        emit(state="awaiting_claude_review", session=sid, bridge_id=key, **answer)


def main():
    req = json.load(sys.stdin)
    op = req["operation"]
    if op == "setup":
        emit(user=getpass.getuser(), project=str(Path.cwd().resolve()), python=sys.version.split()[0])
    conn = Connection(req)
    sid = req.get("session")
    if sid is not None:
        require(re.fullmatch(r"ses_[A-Za-z0-9_-]+", sid), "Invalid session ID")
    if req.get("cli_only"):
        if op == "setup":
            emit(state="cli_available", binary=conn.bin, version=conn.version, server=conn.server,
                 server_auth="untested", model_access="untested", remote_activity="unknown")
        elif op == "status":
            emit(session=sid, state="unknown", source="local_receipts", pending=read_marker(receipt_root() / (sid + ".pending")),
                 latest_plan=latest_plan(req, conn, sid))
        elif op == "send":
            dispatch(conn, req, sid)
        else:
            raise ValueError("Inspect the session in the TUI; this operation requires the management API")
        return
    if op == "setup":
        emit(binary=conn.bin, version=conn.version, transport="shared-service" if conn.modern and not conn.server else conn.server or "CLI")
        rows = conn.sessions()
        emit(project_sessions=len(rows))
        conn.check_service()
        active = conn.api("/session/active").get("data") if conn.modern else conn.api("/session/status")
        require(isinstance(active, dict), "Unknown status endpoint")
        emit(state="connected", model_access="untested")
    elif op == "sessions":
        emit(project=conn.project, sessions=conn.sessions())
    elif op == "create":
        conn.check_service()
        row = conn.api("/session", {"location": {"directory": conn.project}} if conn.modern else {})
        sid = (row["data"] if conn.modern else row)["id"]
        conn.info(sid)
        emit(state="created", session=sid, project=conn.project)
    elif op == "status":
        emit(session=sid, state=conn.state(sid), pending=read_marker(receipt_root() / (sid + ".pending")),
             latest_plan=latest_plan(req, conn, sid))
    elif op == "history":
        emit(session=sid, messages=conn.history(sid))
    elif op in {"send", "reconcile"}:
        dispatch(conn, req, sid)


if __name__ == "__main__":
    os.umask(0o077)
    try:
        main()
    except (ValueError, OSError, KeyError, TypeError, AttributeError, subprocess.TimeoutExpired) as exc:
        # TimeoutExpired includes the entire command (and hence the prompt) in str(exc).
        reason = "Timed out; inspect the session before further dispatch" if isinstance(exc, subprocess.TimeoutExpired) else str(exc)
        emit(state="blocked", detail=reason)
        sys.exit(2)
