"""Cross-platform exclusive process lock, compatible with telegram_worker."""
import os
from contextlib import contextmanager

@contextmanager
def process_lock(path):
    with path.open("a+b") as f:
        if os.name=="nt":
            import msvcrt
            f.seek(0)
            if not f.read(1):
                f.write(b"0")
                f.flush()
            f.seek(0)
            msvcrt.locking(f.fileno(),msvcrt.LK_NBLCK,1)
            try:
                yield
            finally:
                f.seek(0)
                msvcrt.locking(f.fileno(),msvcrt.LK_UNLCK,1)
        else:
            import fcntl
            fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
            try:
                yield
            finally:
                fcntl.flock(f,fcntl.LOCK_UN)
