"""Bounded discard of a rejected, explicitly framed HTTP request body."""
import re
import time

def discard_rejected_body(handler,maximum):
    # Never decode, dispatch or trust rejected data. Do not try to drain
    # ambiguous framing, oversized bodies or a client waiting for 100 Continue.
    headers=handler.headers
    if headers.get_all("Transfer-Encoding") or headers.get_all("Expect"):
        return
    lengths=headers.get_all("Content-Length") or []
    if len(lengths)!=1 or not re.fullmatch(r"[0-9]{1,6}",lengths[0]):
        return
    remaining=int(lengths[0])
    if not 0<remaining<=maximum:
        return
    deadline=time.monotonic()+2
    previous=handler.connection.gettimeout()
    try:
        while remaining:
            timeout=deadline-time.monotonic()
            if timeout<=0:
                break
            handler.connection.settimeout(timeout)
            data=handler.rfile.read1(min(remaining,8192))
            if not data:
                break
            remaining-=len(data)
    except OSError:
        pass
    finally:
        handler.connection.settimeout(previous)
