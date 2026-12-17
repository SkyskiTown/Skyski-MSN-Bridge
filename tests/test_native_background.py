import http.client
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import unittest

SCRIPT=Path(__file__).resolve().parents[1]/"native_background.py"

def free_ports():
    with socket.socket() as a,socket.socket() as b:
        a.bind(("127.0.0.1",0))
        b.bind(("127.0.0.1",0))
        return a.getsockname()[1],b.getsockname()[1]

class NativeLifecycleTests(unittest.TestCase):
    def test_detached_start_stop_status_and_restart(self):
        with tempfile.TemporaryDirectory() as d:
            config=Path(d)/"config.json"
            config.write_text("{}",encoding="utf-8")
            api,web=free_ports()
            env=dict(os.environ,BRIDGE_ADMIN_KEY="a"*48,BRIDGE_GATEWAY_KEY="g"*48,BRIDGE_OWNER_PASSWORD="w"*48)
            def command(action,extra=(),secrets=True):
                e=env.copy()
                if not secrets:
                    for k in ("BRIDGE_ADMIN_KEY","BRIDGE_GATEWAY_KEY","BRIDGE_OWNER_PASSWORD"):
                        e.pop(k,None)
                return subprocess.run([sys.executable,str(SCRIPT),action,"--config",str(config),
                    "--timeout","15",*extra],env=e,capture_output=True,text=True,timeout=25)
            flags=("--management-only","--api-port",str(api),"--web-port",str(web))
            self.assertEqual(json.loads(command("status",secrets=False).stdout)["state"],"stopped")
            try:
                result=command("start",flags)
                self.assertEqual(result.returncode,0,result.stdout+result.stderr)
                self.assertEqual(json.loads(command("status",secrets=False).stdout)["state"],"running")
                self.assertNotEqual(command("start",flags).returncode,0)
                c=http.client.HTTPConnection("127.0.0.1",web,timeout=5)
                try:
                    c.request("GET","/")
                    response=c.getresponse()
                    self.assertEqual(response.status,200)
                    self.assertIn("所有者登录",response.read().decode())
                finally:
                    c.close()
                self.assertEqual(command("stop",secrets=False).returncode,0)
                self.assertEqual(json.loads(command("status",secrets=False).stdout)["state"],"stopped")
                self.assertEqual(command("start",flags).returncode,0)
            finally:
                result=command("stop",secrets=False)
                self.assertEqual(result.returncode,0,result.stdout+result.stderr)
            self.assertEqual(json.loads(command("status",secrets=False).stdout)["state"],"stopped")
