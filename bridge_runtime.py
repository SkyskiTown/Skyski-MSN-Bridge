"""Experimental unified entry point. Does not expose HTTP endpoints."""
import argparse
import os
import signal
import threading
import time
from runtime_status import RuntimeStatus
from contextlib import ExitStack
from bridge_core import Bridge
from delivery import Delivery
from msnp_connect import authenticate
from msnp_roster import Roster
from msnp_worker import Worker
from passport_twn import PassportTicketProvider
from process_lock import process_lock
from runtime_config import load,ConfigError
from telegram_adapter import Telegram,BotError

def make_msn(bridge,delivery,config):
    roster=Roster(config.product_id,config.product_key)
    tickets=PassportTicketProvider(config.auth_url,approved_host=config.auth_host)
    conn=authenticate(config.notification,config.initial_address,config.account,
                      config.password,tickets,allow_legacy_tcp=True,version=config.version)
    try:
        return Worker(bridge,delivery,config.name,config.account,roster,conn,config.switchboards)
    except Exception:
        conn.close()
        raise

def msn_loop(factory,delivery,platform,stop,report):
    delay=1
    while not stop.is_set():
        worker=None
        try:
            delivery.recover(platform)
            report(platform,"connecting")
            worker=factory()
            report(platform,"authenticated")
            worker.run(stop)
            if not stop.is_set():
                report(platform,"retrying")
        except Exception:
            report(platform,"retrying")
        finally:
            if worker is not None:
                try:
                    worker.close()
                except Exception:
                    report(platform,"cleanup_failed")
        if stop.wait(delay):
            break
        delay=min(delay*2,60)
    report(platform,"stopped")

def telegram_loop(bot,delivery,stop,report):
    delay=1
    while not stop.is_set():
        retry_after=0
        try:
            delivery.recover("telegram")
            report("telegram","connecting")
            bot.identify()
            report("telegram","authenticated")
            while not stop.is_set():
                for _ in range(10):
                    if stop.is_set() or not bot.deliver_one():
                        break
                    if stop.wait(0.1):
                        break
                if not stop.is_set():
                    bot.poll()
                delay=1
        except BotError as e:
            retry_after=max(0,e.retry_after)
            report("telegram","retrying")
        except Exception:
            report("telegram","retrying")
        if stop.wait(max(delay,retry_after)):
            break
        delay=min(delay*2,60)
    report("telegram","stopped")

def run(config,stop,report,*,msn_factory=make_msn,telegram_factory=Telegram):
    enabled=[c.name for c in config.msn]+(["telegram"] if config.telegram_token else [])
    if not enabled:
        raise ConfigError("Enable at least one provider before running")
    config.data.mkdir(mode=0o700,parents=True,exist_ok=True)
    with ExitStack() as stack:
        # Acquire all relevant locks before any thread or queue recovery.
        for name in sorted(enabled):
            stack.enter_context(process_lock(config.data/(name+".lock")))
        bridge=Bridge(config.data/"bridge.db")
        delivery=Delivery(bridge)
        observations=RuntimeStatus(bridge)
        external_report=report
        def report(name,status):
            observations.report(name,status)
            external_report(name,status)
        for name in enabled:
            observations.report(name,"connecting")
        threads=[]
        for cfg in config.msn:
            factory=lambda cfg=cfg:msn_factory(bridge,delivery,cfg)
            threads.append(threading.Thread(target=msn_loop,args=(factory,delivery,cfg.name,stop,report),name=cfg.name))
        if config.telegram_token:
            bot=telegram_factory(bridge,delivery,config.telegram_token)
            threads.append(threading.Thread(target=telegram_loop,args=(bot,delivery,stop,report),name="telegram"))
        started=[]
        try:
            for thread in threads:
                thread.start()
                started.append(thread)
            next_heartbeat=time.monotonic()+5
            while not stop.wait(0.5):
                if any(not t.is_alive() for t in started):
                    raise RuntimeError("Provider thread ended unexpectedly")
                if time.monotonic()>=next_heartbeat:
                    observations.heartbeat(enabled)
                    next_heartbeat=time.monotonic()+5
        finally:
            stop.set()
            for thread in started:
                thread.join()
            for name in enabled:
                observations.report(name,"stopped")

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--config",default="config.json")
    p.add_argument("--check-config",action="store_true")
    args=p.parse_args()
    try:
        cfg=load(args.config,os.environ)
        if args.check_config:
            print("Configuration valid; no network connection attempted.")
            return 0
        stop=threading.Event()
        for sig in (signal.SIGINT,signal.SIGTERM):
            signal.signal(sig,lambda *_:stop.set())
        run(cfg,stop,lambda name,status:print(name+": "+status,flush=True))
    except ConfigError as e:
        print(str(e))
        return 2
    except Exception:
        print("Runtime initialization or shutdown failed; check configuration and process locks.")
        return 1
    return 0

if __name__=="__main__":
    raise SystemExit(main())
