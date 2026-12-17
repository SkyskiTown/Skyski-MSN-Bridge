"""Unified local service: transport runtime, internal API and owner Web UI."""
import argparse
import os
import signal
import threading
from contextlib import ExitStack
from bridge_core import Bridge
from bridge_api import API, key, server as api_server
from owner_web import server as web_server
from bridge_runtime import run
from process_lock import process_lock
from runtime_config import load, ConfigError

def settings(env):
    values = tuple(env.get(k, "") for k in
                   ("BRIDGE_ADMIN_KEY", "BRIDGE_GATEWAY_KEY", "BRIDGE_OWNER_PASSWORD"))
    for value in values:
        key(value)
    if len(set(values)) != len(values):
        raise ValueError("Use three separate private credentials")
    return values

def serve(cfg, credentials, stop, *, api_port=8765, web_port=8766,
          management_only=False, runtime=run, ready=lambda *_: None):
    if not management_only and not (cfg.msn or cfg.telegram_token):
        raise ConfigError("Enable a provider or explicitly select management-only")
    if management_only and (cfg.msn or cfg.telegram_token):
        raise ConfigError("Disable all providers for management-only mode")
    cfg.data.mkdir(mode=0o700, parents=True, exist_ok=True)
    with ExitStack() as stack:
        stack.enter_context(process_lock(cfg.data/"service.lock"))
        bridge = Bridge(cfg.data/"bridge.db")
        admin, gateway, owner = credentials
        if len(set(credentials)) != 3:
            raise ValueError("Use separate credentials")
        api = stack.enter_context(api_server(API(bridge, admin, gateway), api_port))
        web = stack.enter_context(web_server(bridge, owner, web_port))
        threads = []
        servers = []
        failed = threading.Event()

        def supervise(target):
            try:
                target()
            except Exception:
                failed.set()
            finally:
                if not stop.is_set():
                    failed.set()
                    stop.set()

        def start(target, name):
            t = threading.Thread(target=supervise, args=(target,), name=name)
            t.start()
            threads.append(t)

        try:
            for httpd, name in ((api, "internal-api"), (web, "owner-web")):
                start(httpd.serve_forever, name)
                servers.append(httpd)
            if not management_only:
                start(lambda: runtime(cfg, stop, lambda p,s: print(p+": "+s, flush=True)),
                      "provider-runtime")
            ready(api.server_port, web.server_port)
            stop.wait()
        finally:
            stop.set()
            for httpd in servers:
                httpd.shutdown()
            for t in threads:
                t.join()
        if failed.is_set():
            raise RuntimeError("Service component failed")

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", default="config.json")
    parser.add_argument("--api-port", type=int, default=8765)
    parser.add_argument("--web-port", type=int, default=8766)
    parser.add_argument("--management-only", action="store_true")
    parser.add_argument("--check-config", action="store_true")
    args = parser.parse_args()
    try:
        cfg = load(args.config, os.environ)
        credentials = settings(os.environ)
        if not (1 <= args.api_port <= 65535 and 1 <= args.web_port <= 65535) or args.api_port == args.web_port:
            raise ValueError("Distinct valid ports required")
        if args.management_only == bool(cfg.msn or cfg.telegram_token):
            raise ConfigError("Select management-only for disabled providers only")
        if args.check_config:
            print("Service configuration valid; no network connection attempted.")
            return 0
        stop = threading.Event()
        for sig in (signal.SIGINT, signal.SIGTERM):
            signal.signal(sig, lambda *_: stop.set())
        serve(cfg, credentials, stop, api_port=args.api_port, web_port=args.web_port,
              management_only=args.management_only,
              ready=lambda a,w: print(f"Local API: {a}; owner Web: {w}", flush=True))
    except Exception:
        print("Service startup or shutdown failed; check private configuration, ports and locks.")
        return 1
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
