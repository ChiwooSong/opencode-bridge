"""Run with WSL python3. No OpenCode installation or provider access needed."""
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "opencode-bridge/scripts"))
import worker


class SupervisionTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        env = patch.dict(os.environ, XDG_STATE_HOME=temp.name)
        env.start()
        self.addCleanup(env.stop)
        self.conn = Mock()
        self.conn.state.return_value = "idle"
        self.conn.run.return_value = {"message": "msg_plan1", "text": "review me"}
        self.sid = "ses_fixture"
        self.req = {"operation": "send", "task": "read only", "phase": "plan", "model": None}

    def send(self, **overrides):
        worker.dispatch(self.conn, {**self.req, **overrides}, self.sid)

    def test_busy_blocks_before_submission(self):
        self.conn.state.return_value = "running"
        with self.assertRaisesRegex(ValueError, "active"):
            self.send()
        self.conn.run.assert_not_called()

    def test_build_requires_current_plan(self):
        with self.assertRaisesRegex(ValueError, "latest bridge plan"):
            self.send(phase="build", approved_plan="unrelated")
        self.send()
        self.send(phase="build", approved_plan="msg_plan1", task="change one file")
        self.assertEqual(self.conn.run.call_count, 2)

    def test_duplicate_and_interrupted_delivery(self):
        self.send()
        with self.assertRaisesRegex(ValueError, "already has a receipt"):
            self.send()
        self.conn.run.side_effect = OSError("disconnect")
        with self.assertRaises(OSError):
            self.send(task="second")
        with self.assertRaisesRegex(ValueError, "unresolved"):
            self.send(task="another")
        key = worker.read_marker(worker.receipt_root() / (self.sid + ".pending"))
        self.conn.history.return_value = []
        with self.assertRaisesRegex(ValueError, "No matching"):
            self.send(operation="reconcile", bridge_id=key)
        self.conn.history.return_value = [{"bridge_id": key}]
        self.send(operation="reconcile", bridge_id=key)
        self.assertEqual(self.conn.run.call_count, 2)

    def test_truncated_wrong_session_and_provider_errors(self):
        event = {"type": "step_start", "sessionID": self.sid, "part": {"messageID": "msg_test"}}
        for events in ([event], [{**event, "sessionID": "ses_other"}],
                       [{**event, "type": "error", "error": {"type": "provider.error"}}]):
            with self.subTest(events=events), self.assertRaises(ValueError):
                worker.result("\n".join(map(json.dumps, events)), 0, self.sid)

    def test_unknown_status_fails_closed(self):
        conn = object.__new__(worker.Connection)
        conn.modern = True
        conn.check_service = Mock()
        conn.info = Mock()
        conn.api = Mock(return_value={"data": {"unrecognized": {}}})
        with self.assertRaisesRegex(ValueError, "Unknown status"):
            conn.state(self.sid)

    def test_fallback_directory_rejected_before_cli_lookup(self):
        with tempfile.TemporaryDirectory() as other, self.assertRaisesRegex(ValueError, "requested project"):
            worker.Connection({"project": other})


if __name__ == "__main__":
    unittest.main()
