"""Windows entry point. Use argv for paths and UTF-8 stdin for task content."""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys


def report(**fields):
    print(json.dumps(fields, ensure_ascii=False), flush=True)


def capture(argv):
    proc = subprocess.run(argv, capture_output=True, timeout=40)
    if proc.returncode:
        raise ValueError(f"{Path(argv[0]).name} {argv[1]} failed (exit {proc.returncode})")
    encoding = "utf-16-le" if b"\0" in proc.stdout else "utf-8-sig"
    return proc.stdout.decode(encoding).strip().lstrip("\ufeff")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("operation", choices=["setup", "sessions", "create", "status", "send", "history", "reconcile"])
    parser.add_argument("--distro")
    parser.add_argument("--user")
    parser.add_argument("--project", default=os.getcwd(), help="Absolute Windows or WSL path")
    parser.add_argument("--bin", help="Absolute WSL OpenCode executable")
    parser.add_argument("--server", help="Loopback URL of the target WSL server")
    parser.add_argument("--cli-only", action="store_true", help="Use an existing session through run --server without management API calls")
    parser.add_argument("--tui-confirmed", action="store_true", help="Target server, project, session and idle state were checked in the TUI for this submission")
    parser.add_argument("--session")
    parser.add_argument("--phase", choices=["plan", "build"])
    parser.add_argument("--model")
    parser.add_argument("--approved-plan", help="Message ID of the plan independently reviewed by Claude")
    parser.add_argument("--bridge-id", help="Pending receipt inspected before recovery")
    parser.add_argument("--task-file", type=Path, help="UTF-8 Windows file containing the assignment")
    args = parser.parse_args()
    if args.cli_only and not args.server:
        parser.error("--cli-only requires --server")
    if args.cli_only and args.operation not in {"setup", "status", "send"}:
        parser.error("CLI-only supports setup, status and send. Inspect sessions and history in the target TUI.")
    if args.cli_only and args.operation == "send" and not args.tui_confirmed:
        parser.error("Check the target project, session ID and idle state in the TUI, then pass --tui-confirmed")
    if args.operation in ("status", "history", "send", "reconcile") and not args.session:
        parser.error("--session is required")
    if args.operation == "send" and not (args.task_file and args.phase):
        parser.error("send requires --task-file and --phase")
    if args.operation == "send" and args.phase == "build" and not args.approved_plan:
        parser.error("build requires --approved-plan from this session")
    if args.operation == "reconcile" and not args.bridge_id:
        parser.error("reconcile requires --bridge-id")
    if os.name != "nt" or not shutil.which("wsl.exe") or not shutil.which("claude"):
        raise ValueError("Windows, wsl.exe and Claude Code on PATH are required")
    distros = [s.strip() for s in capture(["wsl.exe", "-l", "-q"]).splitlines() if s.strip()]
    candidates = [s for s in distros if not s.lower().startswith("docker-desktop")]
    distro = args.distro or (candidates[0] if len(candidates) == 1 else None)
    if args.operation == "setup":
        report(claude=capture([shutil.which("claude"), "--version"]), distributions=distros,
               selected=distro, windows_opencode=shutil.which("opencode"))
    if distro not in distros:
        raise ValueError(f"Select an installed distribution with --distro. Candidates: {candidates}")
    wsl = ["wsl.exe", "-d", distro]
    if args.user:
        wsl.extend(["-u", args.user])
    guest = capture([*wsl, "--exec", "wslpath", "-a", "-u", str(Path(__file__).with_name("worker.py").resolve())])
    if not (args.project.startswith("/") or Path(args.project).is_absolute()):
        raise ValueError("--project requires an absolute path")
    request = vars(args).copy()
    del request["task_file"]
    if args.operation == "send":
        request["task"] = args.task_file.read_text(encoding="utf-8-sig")
        if not request["task"].strip():
            raise ValueError("Empty assignment")
    result = subprocess.run([*wsl, "--cd", args.project, "--exec", "python3", "-I", guest],
                            input=json.dumps(request).encode("utf-8"))
    if result.returncode:
        print(f"WSL bridge exited {result.returncode}. Check the selected user, project and python3.", file=sys.stderr)
    return result.returncode


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    try:
        sys.exit(main())
    except (OSError, ValueError, subprocess.TimeoutExpired) as error:
        report(state="blocked", detail=str(error))
        sys.exit(2)
