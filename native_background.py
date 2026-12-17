"""Native background process controller; no PID-based termination."""
import argparse
import json
import os
from pathlib import Path
import secrets
import subprocess
import sys
import threading
import time
from bridge_service import serve, settings
from process_lock import process_lock
from runtime_config import load, ConfigError, unique_pairs

def write_json(path, value):
    tmp=path.with_name(path.name+"."+secrets.token_hex(8)+".tmp")
    try:
        tmp.write_text(json.dumps(value),encoding="utf-8")
        os.replace(tmp,path)
    finally:
        tmp.unlink(missing_ok=True)

def read_json(path):
    try:
        value=json.loads(path.read_text(encoding="utf-8"))
        return value if isinstance(value,dict) else {}
    except (OSError,ValueError):
        return {}

def busy(path):
    try:
        with process_lock(path):
            return False
    except OSError:
        return True

def status(data):
    if not busy(data/"background.lock"):
        return {"state":"stopped"}
    value=read_json(data/"background.json")
    if value.get("state") in ("starting","running","stopping") and isinstance(value.get("instance"),str):
        return value
    return {"state":"starting"}

def run_child(cfg, creds, args):
    data=cfg.data
    state=data/"background.json"
    request=data/"background-stop.json"
    with process_lock(data/"background.lock"):
        # A new instance never honors a stop request from an earlier launch.
        request.unlink(missing_ok=True)
        base={"instance":args.instance,"state":"starting"}
        write_json(state,base)
        stop=threading.Event()
        done=threading.Event()
        def monitor():
            while not done.wait(.2):
                if read_json(request).get("instance")==args.instance:
                    stop.set()
                    return
        watcher=threading.Thread(target=monitor)
        watcher.start()
        try:
            def ready(a,w):
                write_json(state,dict(base,state="running",api_port=a,web_port=w))
            serve(cfg,creds,stop,api_port=args.api_port,web_port=args.web_port,
                  management_only=args.management_only,ready=ready)
        finally:
            done.set()
            watcher.join()
            state.unlink(missing_ok=True)
            request.unlink(missing_ok=True)

def start(cfg,args):
    data=cfg.data
    if busy(data/"background.lock") or busy(data/"service.lock"):
        raise RuntimeError("Service already running or starting")
    instance=secrets.token_hex(16)
    command=[sys.executable,"-u",str(Path(__file__).resolve()),"run",
             "--config",str(Path(args.config).resolve()),"--instance",instance,
             "--api-port",str(args.api_port),"--web-port",str(args.web_port)]
    if args.management_only:
        command.append("--management-only")
    options={"creationflags":subprocess.DETACHED_PROCESS|subprocess.CREATE_NEW_PROCESS_GROUP} if os.name=="nt" else {"start_new_session":True}
    # No credentials on the command line. Log stays in the private data directory.
    with (data/"background.log").open("ab") as log:
        child=subprocess.Popen(command,stdin=subprocess.DEVNULL,stdout=log,stderr=log,
                               close_fds=True,**options)
    deadline=time.monotonic()+args.timeout
    while time.monotonic()<deadline:
        if child.poll() is not None:
            raise RuntimeError("Background process exited; check private log")
        s=status(data)
        if s.get("instance")==instance and s.get("state")=="running":
            return
        time.sleep(.1)
    # Do not kill an unknown process or overwrite its state.
    raise RuntimeError("Startup not confirmed; use status or stop")

def stop_background(data,timeout):
    s=status(data)
    if s["state"]=="stopped":
        return
    instance=s.get("instance")
    if not instance:
        raise RuntimeError("Startup not yet identifiable; retry stop")
    write_json(data/"background-stop.json",{"instance":instance})
    deadline=time.monotonic()+timeout
    while time.monotonic()<deadline:
        if not busy(data/"background.lock"):
            return
        time.sleep(.1)
    raise RuntimeError("Shutdown not confirmed; no forced termination attempted")

PRIVATE_KEYS=frozenset(("BRIDGE_ADMIN_KEY","BRIDGE_GATEWAY_KEY","BRIDGE_OWNER_PASSWORD",
    "ESCARGOT_PASSWORD","ESCARGOT_PRODUCT_KEY","CROSSTALK_PASSWORD","CROSSTALK_PRODUCT_KEY","TELEGRAM_BOT_TOKEN"))

def credentials_environment(env, path):
    if not path:
        return dict(env)
    # Optional private file for Task Scheduler. Never source executable shell text.
    with Path(path).open(encoding="utf-8-sig") as stream:
        raw=json.load(stream,object_pairs_hook=unique_pairs)
    if not isinstance(raw,dict) or set(raw)-PRIVATE_KEYS or any(
            not isinstance(v,str) or len(v)>1024 or "\x00" in v for v in raw.values()):
        raise ValueError("Invalid private credentials file")
    result={k:v for k,v in env.items() if k.upper() not in PRIVATE_KEYS}
    result.update(raw)
    return result

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("action",choices=("start","stop","status","run","scheduled"))
    parser.add_argument("--config",default="config.json")
    parser.add_argument("--api-port",type=int,default=8765)
    parser.add_argument("--web-port",type=int,default=8766)
    parser.add_argument("--management-only",action="store_true")
    parser.add_argument("--timeout",type=float,default=90)
    parser.add_argument("--instance",default="")
    parser.add_argument("--credentials-file")
    args=parser.parse_args()
    try:
        if not 0<args.timeout<=300:
            raise ValueError("Invalid timeout")
        # Status/stop only require the data path. Normal config loading requires
        # provider secrets, so supply placeholders solely for the path lookup.
        # Use the same strict parser and never launch with these placeholders.
        env=credentials_environment(os.environ,args.credentials_file) if args.action=="scheduled" else os.environ.copy()
        if args.credentials_file and args.action!="scheduled":
            raise ValueError("Private credentials file is supported only for scheduled launch")
        if args.action in ("stop","status"):
            for provider in ("ESCARGOT","CROSSTALK"):
                env[provider+"_PASSWORD"]="unused-"+provider
                env[provider+"_PRODUCT_KEY"]="unused-"+provider
            env["TELEGRAM_BOT_TOKEN"]="1:unused"
        cfg=load(args.config,env)
        cfg.data.mkdir(mode=0o700,parents=True,exist_ok=True)
        if args.action=="status":
            s=status(cfg.data)
            # Instance identifier is internal; no credentials or message data.
            print(json.dumps({k:v for k,v in s.items() if k!="instance"}))
            return 0
        if args.action=="scheduled":
            # Task Scheduler owns this long-running process, not a detached child.
            if args.management_only==bool(cfg.msn or cfg.telegram_token):
                raise ConfigError("Select management-only for disabled providers only")
            if not (1<=args.api_port<=65535 and 1<=args.web_port<=65535) or args.api_port==args.web_port:
                raise ValueError("Distinct valid ports required")
            args.instance=secrets.token_hex(16)
            run_child(cfg,settings(env),args)
            return 0
        if args.action=="run":
            if len(args.instance)!=32 or any(c not in "0123456789abcdef" for c in args.instance):
                raise ValueError("Invalid instance")
            run_child(cfg,settings(os.environ),args)
            return 0
        with process_lock(cfg.data/"background-control.lock"):
            if args.action=="stop":
                stop_background(cfg.data,args.timeout)
                print("Background service stopped.")
            else:
                settings(os.environ)
                if args.management_only==bool(cfg.msn or cfg.telegram_token):
                    raise ConfigError("Select management-only for disabled providers only")
                if not (1<=args.api_port<=65535 and 1<=args.web_port<=65535) or args.api_port==args.web_port:
                    raise ValueError("Distinct valid ports required")
                start(cfg,args)
                print("Background service started.")
        return 0
    except Exception:
        print("Background operation failed or not confirmed; check status, private log and configuration.")
        return 1

if __name__=="__main__":
    raise SystemExit(main())
