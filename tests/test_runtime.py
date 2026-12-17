import json
import tempfile
import threading
import unittest
from pathlib import Path
from runtime_config import load,ConfigError
from process_lock import process_lock
from bridge_runtime import run

def provider(name):
    return dict(enabled=True,allow_legacy_tcp=True,account="bot@example.invalid",
        notification_hosts=[f"ns.{name}.example.invalid"],
        notification_address=f"ns.{name}.example.invalid:1863",
        switchboard_hosts=[f"sb.{name}.example.invalid"],
        auth_host=f"login.{name}.example.invalid",
        auth_url=f"https://login.{name}.example.invalid/login2.srf",
        product_id="test-product")

class RuntimeTests(unittest.TestCase):
    def setUp(self):
        t=tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.root=Path(t.name)
        self.file=self.root/"config.json"
        self.env={"ESCARGOT_PASSWORD":"fake-a","CROSSTALK_PASSWORD":"fake-b",
                  "ESCARGOT_PRODUCT_KEY":"test-a","CROSSTALK_PRODUCT_KEY":"test-b",
                  "TELEGRAM_BOT_TOKEN":"123:fake"}
    def config(self,value):
        self.file.write_text(json.dumps(value),encoding="utf-8")
        return load(self.file,self.env)
    def test_default_disabled(self):
        cfg=self.config({})
        self.assertEqual(cfg.msn,())
        self.assertIsNone(cfg.telegram_token)
        with self.assertRaises(ConfigError):
            run(cfg,threading.Event(),lambda *a:None)
    def test_config_and_secret_repr(self):
        cfg=self.config({"escargot":provider("escargot"),"crosstalk":provider("crosstalk"),"telegram":{"enabled":True}})
        self.assertEqual(cfg.data,(self.root/"data").resolve())
        self.assertTrue(cfg.data.is_absolute())
        self.assertEqual(len(cfg.msn),2)
        for value in self.env.values():
            self.assertNotIn(value,repr(cfg))
    def test_isolation_and_consent(self):
        a=provider("escargot")
        b=provider("crosstalk")
        b["auth_host"]=a["auth_host"]
        b["auth_url"]=a["auth_url"]
        with self.assertRaises(ConfigError):
            self.config({"escargot":a,"crosstalk":b})
        a["allow_legacy_tcp"]=False
        with self.assertRaises(ConfigError):
            self.config({"escargot":a})
    def test_no_embedded_secret_or_duplicate(self):
        with self.assertRaises(ConfigError):
            self.config({"telegram":{"token":"secret"}})
        self.file.write_text('{"telegram":{},"telegram":{}}',encoding="utf-8")
        with self.assertRaises(ConfigError):
            load(self.file,self.env)
    def test_relative_data_directory_canonical_identity(self):
        cfg=self.config({"data_dir":"nested/../data"})
        expected=self.root/"data"
        expected.mkdir()
        self.assertTrue(cfg.data.samefile(expected))
        self.assertEqual(cfg.data,expected.resolve())
    def test_missing_secret(self):
        del self.env["ESCARGOT_PASSWORD"]
        with self.assertRaises(ConfigError):
            self.config({"escargot":provider("escargot")})
    def test_lock_and_release(self):
        path=self.root/"test.lock"
        with process_lock(path):
            with self.assertRaises(OSError):
                with process_lock(path):
                    self.fail("Duplicate lock")
        with process_lock(path):
            pass
    def test_two_workers_independent_mock(self):
        cfg=self.config({"escargot":provider("escargot"),"crosstalk":provider("crosstalk")})
        stop=threading.Event()
        other=threading.Event()
        states=[]
        def factory(bridge,delivery,c):
            if c.name=="escargot":
                raise RuntimeError("mock failure")
            class Mock:
                def run(self,s):
                    other.set()
                    s.wait(5)
                def close(self):
                    pass
            return Mock()
        def report(name,status):
            states.append((name,status))
            if name=="escargot" and status=="retrying" and other.is_set():
                stop.set()
        timer=threading.Timer(2,stop.set)
        timer.start()
        try:
            run(cfg,stop,report,msn_factory=factory)
        finally:
            timer.cancel()
        self.assertTrue(other.is_set())
        self.assertIn(("escargot","retrying"),states)
        self.assertIn(("crosstalk","authenticated"),states)
        from bridge_core import Bridge
        from runtime_status import RuntimeStatus
        self.assertEqual(RuntimeStatus(Bridge(cfg.data/"bridge.db")).snapshot(), {
            "escargot": "stopped", "crosstalk": "stopped", "telegram": "unknown"})
