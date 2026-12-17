import tempfile
import unittest
from pathlib import Path
from bridge_core import Bridge
from runtime_status import RuntimeStatus, STALE_AFTER
from owner_web import dashboard

class StatusTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.bridge = Bridge(Path(temp.name)/"db")
        self.now = 1000
        self.status = RuntimeStatus(self.bridge, lambda: self.now)

    def test_independent_states_and_heartbeat(self):
        self.assertEqual(set(self.status.snapshot().values()), {"unknown"})
        self.status.report("escargot", "authenticated")
        self.status.report("crosstalk", "retrying")
        self.now += STALE_AFTER + 1
        self.status.heartbeat(["escargot"])
        self.assertEqual(self.status.snapshot(), {
            "escargot": "authenticated", "crosstalk": "stale", "telegram": "unknown"})

    def test_stopped_and_clock_rollback(self):
        self.status.report("telegram", "stopped")
        self.status.report("escargot", "connecting")
        self.now -= 1
        self.assertEqual(self.status.snapshot()["escargot"], "stale")
        self.status.heartbeat(["telegram"])
        self.assertEqual(self.status.snapshot()["telegram"], "stopped")

    def test_reject_untrusted_status(self):
        with self.assertRaises(ValueError):
            self.status.report("telegram", "credential")
        with self.assertRaises(ValueError):
            self.status.report("invalid", "connecting")

    def test_dashboard_shows_observation_not_delivery(self):
        RuntimeStatus(self.bridge).report("escargot", "authenticated")
        html = dashboard(self.bridge, "test-token")
        self.assertIn("平台运行状态", html)
        self.assertIn("已认证（未验证投递）", html)
        self.assertIn("尚无记录", html)
