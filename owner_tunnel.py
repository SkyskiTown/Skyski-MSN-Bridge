"""Opt-in host-local access to the owner UI in a trusted Docker sidecar.

The destination is always the owner Web listener, never the internal API.
Docker access is privileged; do not run this as a public proxy.
"""
import argparse
import os
import re
import socket
import socketserver
import subprocess
import sys
import threading

HOST="127.0.0.1"
PORT=8766
TIMEOUT=30

def stdio_relay():
    with socket.create_connection((HOST,PORT),timeout=5) as remote:
        remote.settimeout(TIMEOUT)
        def upstream():
            try:
                while True:
                    chunk=os.read(sys.stdin.fileno(),65536)
                    if not chunk:
                        break
                    remote.sendall(chunk)
            except OSError:
                pass
            finally:
                try:
                    remote.shutdown(socket.SHUT_WR)
                except OSError:
                    pass
        # A blocked stdin reader must not hold the relay open after HTTP EOF.
        threading.Thread(target=upstream,daemon=True).start()
        while True:
            data=remote.recv(65536)
            if not data:
                break
            sys.stdout.buffer.write(data)
            sys.stdout.buffer.flush()

def docker_command(container):
    if not re.fullmatch(r"[0-9a-f]{64}",container):
        raise ValueError("Use the exact full container ID")
    return ["docker","exec","-i",container,"python","/app/owner_tunnel.py","--stdio"]

def server(command,port=PORT):
    # port override is for local unit tests only; CLI always uses PORT.
    slots=threading.BoundedSemaphore(8)
    class Handler(socketserver.BaseRequestHandler):
        def handle(self):
            if not slots.acquire(blocking=False):
                return
            try:
                self.relay()
            finally:
                slots.release()
        def relay(self):
            self.request.settimeout(TIMEOUT)
            with subprocess.Popen(command,stdin=subprocess.PIPE,stdout=subprocess.PIPE,
                                  stderr=subprocess.DEVNULL,bufsize=0) as child:
                def abort():
                    if child.poll() is None:
                        try:
                            child.kill()
                        except OSError:
                            pass
                deadline=threading.Timer(TIMEOUT,abort)
                deadline.daemon=True
                deadline.start()
                def upstream():
                    try:
                        while True:
                            data=self.request.recv(65536)
                            if not data:
                                break
                            pending=memoryview(data)
                            while pending:
                                written=child.stdin.write(pending)
                                if not written:
                                    raise OSError("Closed relay pipe")
                                pending=pending[written:]
                    except (OSError,ValueError):
                        pass
                    finally:
                        try:
                            child.stdin.close()
                        except OSError:
                            pass
                sender=threading.Thread(target=upstream,daemon=True)
                sender.start()
                try:
                    while True:
                        data=child.stdout.read(65536)
                        if not data:
                            break
                        self.request.sendall(data)
                except OSError:
                    pass
                finally:
                    deadline.cancel()
                    abort()
                    try:
                        self.request.shutdown(socket.SHUT_RDWR)
                    except OSError:
                        pass
                    sender.join(timeout=2)
                    child.wait(timeout=5)
    class LocalServer(socketserver.ThreadingTCPServer):
        allow_reuse_address=True
        daemon_threads=True
        def handle_error(self,request,client_address):
            # Do not log credentials, cookies, form data or raw exception details.
            pass
    return LocalServer((HOST,port),Handler)

def main():
    parser=argparse.ArgumentParser()
    mode=parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--container")
    mode.add_argument("--stdio",action="store_true",help=argparse.SUPPRESS)
    args=parser.parse_args()
    try:
        if args.stdio:
            stdio_relay()
        else:
            with server(docker_command(args.container)) as tunnel:
                print("Owner UI: http://127.0.0.1:8766/ (local only)",flush=True)
                tunnel.serve_forever()
    except KeyboardInterrupt:
        return 0
    except Exception:
        print("Owner tunnel failed; check Docker access, container ID and local port.",file=sys.stderr)
        return 1
    return 0

if __name__=="__main__":
    raise SystemExit(main())
