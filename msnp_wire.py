"""Experimental MSNP8/9 wire primitives; no authentication or live connection."""
import re
from dataclasses import dataclass
from email import policy
from email.parser import BytesParser

class ProtocolError(ValueError):
    pass

@dataclass(frozen=True)
class Frame:
    command: str
    args: tuple
    payload: bytes = b""

# Only commands whose payload format is understood for this experimental profile.
PAYLOAD_COMMANDS = frozenset(("MSG", "NOT", "PAG", "QRY", "PGD"))

class Decoder:
    def __init__(self, max_line=4096, max_payload=65536):
        self.max_line = max_line
        self.max_payload = max_payload
        self.buffer = bytearray()
        self.header = None
        self.failed = False

    def feed(self, data):
        if self.failed:
            raise ProtocolError("Decoder closed after invalid frame")
        self.buffer.extend(data)
        frames = []
        try:
            while True:
                if self.header is None:
                    end = self.buffer.find(b"\r\n")
                    if end < 0:
                        if len(self.buffer) > self.max_line + 1:
                            raise ProtocolError("Command too long")
                        break
                    if end > self.max_line:
                        raise ProtocolError("Command too long")
                    line = bytes(self.buffer[:end])
                    del self.buffer[:end+2]
                    if not re.fullmatch(rb"(?:[A-Z]{3}|[0-9]{3})(?: [!-~]+)*", line):
                        raise ProtocolError("Malformed command")
                    command, *args = line.decode("ascii").split(" ")
                    if command not in PAYLOAD_COMMANDS or (command == "QRY" and len(args) == 1):
                        frames.append(Frame(command,tuple(args)))
                        continue
                    if not args or not re.fullmatch(r"[0-9]{1,9}",args[-1]):
                        raise ProtocolError("Missing payload length")
                    size = int(args[-1])
                    if size > self.max_payload:
                        raise ProtocolError("Payload too long")
                    self.header = (command,tuple(args),size)
                command,args,size = self.header
                if len(self.buffer) < size:
                    break
                payload = bytes(self.buffer[:size])
                del self.buffer[:size]
                self.header = None
                frames.append(Frame(command,args,payload))
        except ProtocolError:
            self.failed = True
            self.buffer.clear()
            self.header = None
            raise
        return frames

    def finish(self):
        if self.failed or self.header is not None or self.buffer:
            raise ProtocolError("Incomplete or invalid stream")

def encode(command, *args, payload=None):
    if not re.fullmatch(r"[A-Z]{3}",command):
        raise ProtocolError("Invalid command")
    if any(not re.fullmatch(r"[!-~]+", str(a)) for a in args):
        raise ProtocolError("Invalid argument")
    if (payload is not None) != (command in PAYLOAD_COMMANDS):
        raise ProtocolError("Incorrect payload usage")
    items = [command,*map(str,args)]
    if payload is not None:
        if not isinstance(payload,bytes) or len(payload)>65536:
            raise ProtocolError("Invalid payload")
        items.append(str(len(payload)))
    line = " ".join(items).encode("ascii")
    if len(line)>4096:
        raise ProtocolError("Command too long")
    return line+b"\r\n"+(payload or b"")

def text_payload(text):
    if not isinstance(text,str) or not text.strip():
        raise ProtocolError("Empty message")
    body = text.replace("\r\n","\n").replace("\r","\n").replace("\n","\r\n").encode("utf-8")
    payload = b"MIME-Version: 1.0\r\nContent-Type: text/plain; charset=UTF-8\r\n\r\n"+body
    # Conservative legacy switchboard limit; splitting is a separate concern.
    if len(payload)>1200:
        raise ProtocolError("Legacy message exceeds local 1200-byte limit")
    return payload

def read_text(frame):
    if frame.command != "MSG" or b"\r\n\r\n" not in frame.payload:
        return None
    m = BytesParser(policy=policy.default).parsebytes(frame.payload)
    if m.defects or m.is_multipart() or m.get_content_type()!="text/plain":
        return None
    if m.get_content_charset("utf-8").lower() not in ("utf-8","us-ascii","ascii"):
        return None
    try:
        data = m.get_payload(decode=True)
        return data.decode(m.get_content_charset("utf-8"),errors="strict") if data is not None else None
    except (UnicodeError, LookupError, ValueError):
        return None
