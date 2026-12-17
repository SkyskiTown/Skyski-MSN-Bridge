import http.client
import json
import tempfile
import threading
import unittest
from pathlib import Path
from bridge_service import serve, settings
from runtime_config import load, ConfigError

KEYS=("a"*48,"g"*48,"w"*48)

class ServiceTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path=Path(temp.name)/"config.json"
        self.path.write_text("{}",encoding="utf-8")
        self.cfg=load(self.path,{})

    def test_credentials_and_explicit_management_only(self):
        with self.assertRaises(ValueError):
            settings({})
        with self.assertRaises(ValueError):
            settings(dict(BRIDGE_ADMIN_KEY=KEYS[0],BRIDGE_GATEWAY_KEY=KEYS[0],BRIDGE_OWNER_PASSWORD=KEYS[2]))
        with self.assertRaises(ConfigError):
            serve(self.cfg,KEYS,threading.Event())

    def test_local_service_lifecycle_and_duplicate_lock(self):
        stop=threading.Event()
        ready=threading.Event()
        ports=[]
        errors=[]
        def on_ready(a,w):
            ports.extend((a,w))
            ready.set()
        def launch():
            try:
                serve(self.cfg,KEYS,stop,api_port=0,web_port=0,
                      management_only=True,ready=on_ready)
            except Exception as e:
                errors.append(e)
                ready.set()
        t=threading.Thread(target=launch)
        t.start()
        try:
            self.assertTrue(ready.wait(10))
            self.assertFalse(errors)
            a,w=ports
            c=http.client.HTTPConnection("127.0.0.1",a,timeout=5)
            try:
                c.request("POST","/v1/im/contacts",json.dumps({"actor":"email:1"}),
                          {"Content-Type":"application/json","Authorization":"Bearer "+KEYS[1]})
                resp=c.getresponse()
                self.assertEqual(resp.status,200)
                self.assertEqual(json.loads(resp.read()),{"contacts":[]})
            finally:
                c.close()
            c=http.client.HTTPConnection("127.0.0.1",w,timeout=5)
            try:
                c.request("GET","/")
                resp=c.getresponse()
                self.assertEqual(resp.status,200)
                self.assertIn("所有者登录",resp.read().decode())
            finally:
                c.close()
            with self.assertRaises(OSError):
                serve(self.cfg,KEYS,threading.Event(),api_port=0,web_port=0,management_only=True)
        finally:
            stop.set()
            t.join(15)
        self.assertFalse(t.is_alive())
        self.assertFalse(errors)
        # A clean shutdown releases the service lock for a subsequent start.
        stop.set()
        serve(self.cfg,KEYS,stop,api_port=0,web_port=0,management_only=True)
