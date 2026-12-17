"""Actual Windows Task Scheduler lifecycle; run only on dedicated Windows CI."""
import http.client
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time

ROOT=Path(__file__).resolve().parents[1]
TASK="Skyski-MSN-Bridge"

def ps(*args,check=True):
    return subprocess.run(["powershell.exe","-NoProfile","-NonInteractive","-ExecutionPolicy","Bypass",*args],
                          check=check,text=True,capture_output=True,timeout=60)

def main():
    assert os.name=="nt"
    # Do not modify a pre-existing task, even in a test environment.
    ps("-Command",f"if (Get-ScheduledTask -TaskName '{TASK}' -ErrorAction SilentlyContinue) {{ exit 1 }}")
    with tempfile.TemporaryDirectory(prefix="MSN task smoke ") as d:
        root=Path(d)
        for p in ROOT.glob("*.py"):
            shutil.copy2(p,root/p.name)
        shutil.copy2(ROOT/"Install-Autostart.ps1",root/"Install-Autostart.ps1")
        (root/"config.json").write_text("{}",encoding="utf-8")
        creds=root/"credentials.local.json"
        creds.write_text(json.dumps({"BRIDGE_ADMIN_KEY":"a"*48,"BRIDGE_GATEWAY_KEY":"g"*48,
                                     "BRIDGE_OWNER_PASSWORD":"w"*48}),encoding="utf-8")
        install=["-File",str(root/"Install-Autostart.ps1")]
        registered=False
        def ctl(action):
            return subprocess.run([sys.executable,str(root/"native_background.py"),action,
                "--config",str(root/"config.json"),"--timeout","20"],capture_output=True,text=True,timeout=30)
        try:
            ps(*install,"-ManagementOnly","-PythonExe",sys.executable,"-CredentialsFile",str(creds))
            registered=True
            ps("-Command",f"$t=Get-ScheduledTask -TaskName '{TASK}'; if ($t.Principal.RunLevel -ne 'Limited' -or $t.Principal.LogonType -ne 'Interactive' -or $t.Triggers[0].CimClass.CimClassName -ne 'MSFT_TaskLogonTrigger') {{ exit 1 }}")
            assert ps(*install,"-ManagementOnly","-PythonExe",sys.executable,"-CredentialsFile",str(creds),check=False).returncode!=0
            ps("-Command",f"Start-ScheduledTask -TaskName '{TASK}'")
            deadline=time.monotonic()+45
            while time.monotonic()<deadline:
                result=ctl("status")
                if result.returncode==0 and json.loads(result.stdout).get("state")=="running":
                    break
                time.sleep(1)
            else:
                raise AssertionError("Scheduled service did not start: "+ps("-Command",f"Get-ScheduledTaskInfo -TaskName '{TASK}' | Format-List").stdout)
            conn=http.client.HTTPConnection("127.0.0.1",8766,timeout=5)
            try:
                conn.request("GET","/")
                res=conn.getresponse()
                assert res.status==200 and "所有者登录" in res.read().decode()
            finally:
                conn.close()
            assert ps(*install,"-Remove",check=False).returncode!=0
            result=ctl("stop")
            assert result.returncode==0,result.stdout
            deadline=time.monotonic()+20
            while time.monotonic()<deadline:
                state=ps("-Command",f"(Get-ScheduledTask -TaskName '{TASK}').State").stdout.strip()
                if state!="Running":
                    break
                time.sleep(1)
            else:
                raise AssertionError("Scheduled task did not exit")
            assert json.loads(ctl("status").stdout)["state"]=="stopped"
            ps(*install,"-Remove")
            registered=False
            ps("-Command",f"if (Get-ScheduledTask -TaskName '{TASK}' -ErrorAction SilentlyContinue) {{ exit 1 }}")
            print("Task registration, execution, HTTP, graceful stop and removal passed.")
        finally:
            if registered:
                ctl("stop")
                # Emergency cleanup is only for the test-created task on CI.
                ps("-Command",f"Stop-ScheduledTask -TaskName '{TASK}' -ErrorAction SilentlyContinue",check=False)
                ps(*install,"-Remove",check=False)

if __name__=="__main__":
    main()
