"""Experimental single-process Telegram worker; run only with explicit configuration."""
import os
import time
from pathlib import Path
from bridge_core import Bridge
from delivery import Delivery
from telegram_adapter import Telegram, BotError

def main():
    token = os.environ.get("TELEGRAM_BOT_TOKEN","")
    data = Path(os.environ.get("BRIDGE_DATA_DIR","data"))
    data.mkdir(mode=0o700, parents=True, exist_ok=True)
    # OS lock held for entire process, released on exit/crash.
    with (data/"telegram.lock").open("a+b") as lock:
        if os.name == "nt":
            import msvcrt
            lock.seek(0)
            if not lock.read(1):
                lock.write(b"0")
                lock.flush()
            lock.seek(0)
            msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
        else:
            import fcntl
            fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        bridge = Bridge(data/"bridge.db")
        delivery = Delivery(bridge)
        bot = Telegram(bridge,delivery,token)
        delivery.recover("telegram")
        delay = 1
        while True:
            try:
                for _ in range(10):
                    if not bot.deliver_one():
                        break
                    time.sleep(0.1)
                bot.poll()
                delay = 1
            except BotError as e:
                print("Telegram unavailable; retrying.",flush=True)
                time.sleep(max(delay,e.retry_after))
                delay = min(delay*2,60)

if __name__ == "__main__":
    main()
