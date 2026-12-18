"""Transport-independent bridge foundation. No network connections on import."""
import sqlite3
from contextlib import closing, contextmanager
from dataclasses import dataclass

PLATFORMS = frozenset(("escargot", "crosstalk", "telegram"))
COMMANDS = {"开始Skyski互联": True, "停止Skyski互联": False}

@dataclass(frozen=True)
class Endpoint:
    platform: str
    address: str

    def __post_init__(self):
        if self.platform not in PLATFORMS or not self.address or len(self.address) > 256:
            raise ValueError("Invalid endpoint")

class Bridge:
    def __init__(self, path):
        self.path = path
        with self.transaction() as c:
            c.executescript("""
            CREATE TABLE IF NOT EXISTS contacts (
              platform TEXT NOT NULL, address TEXT NOT NULL,
              room TEXT NOT NULL, enabled INTEGER NOT NULL DEFAULT 0,
              PRIMARY KEY(platform,address)
            );
            CREATE TABLE IF NOT EXISTS grants (
              actor TEXT NOT NULL, platform TEXT NOT NULL, address TEXT NOT NULL,
              PRIMARY KEY(actor,platform,address),
              FOREIGN KEY(platform,address) REFERENCES contacts(platform,address)
            );
            CREATE TABLE IF NOT EXISTS events (
              platform TEXT NOT NULL, address TEXT NOT NULL, event_id TEXT NOT NULL,
              PRIMARY KEY(platform,address,event_id)
            );
            CREATE TABLE IF NOT EXISTS inbox (
              id INTEGER PRIMARY KEY, platform TEXT NOT NULL, address TEXT NOT NULL,
              event_id TEXT NOT NULL, nickname TEXT NOT NULL, body TEXT NOT NULL,
              created_at TEXT DEFAULT CURRENT_TIMESTAMP,
              UNIQUE(platform,address,event_id)
            );
            CREATE INDEX IF NOT EXISTS inbox_endpoint ON inbox(platform,address,id);
            CREATE TABLE IF NOT EXISTS outbox (
              id INTEGER PRIMARY KEY, platform TEXT NOT NULL, address TEXT NOT NULL,
              body TEXT NOT NULL, actor TEXT, status TEXT NOT NULL DEFAULT 'pending',
              created_at TEXT DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS grant_versions (
              actor TEXT PRIMARY KEY, version INTEGER NOT NULL
            );
            CREATE TABLE IF NOT EXISTS grant_revision (
              id INTEGER PRIMARY KEY CHECK(id=1), revision INTEGER NOT NULL
            );
            INSERT OR IGNORE INTO grant_revision VALUES(1,0);
            CREATE TABLE IF NOT EXISTS revoked_claims (
              job INTEGER PRIMARY KEY, FOREIGN KEY(job) REFERENCES outbox(id)
            );
            CREATE TABLE IF NOT EXISTS audit (
              id INTEGER PRIMARY KEY, actor TEXT NOT NULL, action TEXT NOT NULL,
              platform TEXT NOT NULL, address TEXT NOT NULL,
              created_at TEXT DEFAULT CURRENT_TIMESTAMP
            );
            """)

    @contextmanager
    def transaction(self):
        with closing(sqlite3.connect(self.path, timeout=10)) as c:
            c.execute("PRAGMA foreign_keys=ON")
            c.execute("PRAGMA busy_timeout=10000")
            with c:
                c.execute("BEGIN IMMEDIATE")
                yield c

    def register(self, endpoint, room, enabled=False):
        """Trusted owner operation; do not expose directly to untrusted clients."""
        if not room or len(room) > 128:
            raise ValueError("Invalid room")
        with self.transaction() as c:
            c.execute("INSERT INTO contacts VALUES(?,?,?,?)",
                      (endpoint.platform, endpoint.address, room, int(enabled)))

    @staticmethod
    def version(c,actor):
        row=c.execute("SELECT version FROM grant_versions WHERE actor=?",(actor,)).fetchone()
        return row[0] if row else 0

    @staticmethod
    def revision(c):
        return c.execute("SELECT revision FROM grant_revision WHERE id=1").fetchone()[0]

    @staticmethod
    def bump_version(c,actor):
        c.execute("INSERT INTO grant_versions VALUES(?,1) ON CONFLICT(actor) DO UPDATE SET version=version+1",(actor,))
        c.execute("UPDATE grant_revision SET revision=revision+1 WHERE id=1")

    def grant_version(self,actor):
        with self.transaction() as c:
            return self.version(c,actor)

    def grant(self, actor, endpoint, allowed, expected_version=None, *, expected_revision=None):
        """Owner operation; stable identity supplied by authenticated email backend."""
        if not actor or len(actor) > 128 or type(allowed) is not bool:
            raise ValueError("Invalid grant")
        with self.transaction() as c:
            if expected_version is not None:
                if type(expected_version) is not int or expected_version<0:
                    raise ValueError("Invalid version")
                if self.version(c,actor)!=expected_version:
                    raise sqlite3.IntegrityError("Stale grant version")
            if expected_revision is not None:
                if type(expected_revision) is not int or expected_revision<0:
                    raise ValueError("Invalid revision")
                if self.revision(c)!=expected_revision:
                    raise sqlite3.IntegrityError("Stale grant revision")
            self.bump_version(c,actor)
            if allowed:
                c.execute("INSERT OR IGNORE INTO grants VALUES(?,?,?)",
                          (actor, endpoint.platform, endpoint.address))
            else:
                c.execute("DELETE FROM grants WHERE actor=? AND platform=? AND address=?",
                          (actor, endpoint.platform, endpoint.address))
                self.cancel_scope(c,"actor=? AND platform=? AND address=?",
                                  (actor,endpoint.platform,endpoint.address))
            c.execute("INSERT INTO audit(actor,action,platform,address) VALUES(?,?,?,?)",
                      (actor, "grant" if allowed else "revoke", endpoint.platform, endpoint.address))

    @staticmethod
    def cancel_scope(c,where,args):
        # Only internal, constant SQL predicates. Remember revocations of
        # claimed jobs even if a subsequent grant restores current permission.
        c.execute("INSERT OR IGNORE INTO revoked_claims(job) SELECT id FROM outbox WHERE status='sending' AND "+where,args)
        return c.execute("UPDATE outbox SET status='cancelled' WHERE status='pending' AND "+where,args).rowcount

    def revoke_actor(self, actor):
        """Atomically remove all explicit grants and cancel this actor's pending jobs.

        A transport may already have claimed a job. Mark it non-retryable,
        but do not change its sending state or claim it has been recalled.
        """
        if not isinstance(actor, str) or not actor or len(actor) > 128:
            raise ValueError("Invalid actor")
        with self.transaction() as c:
            self.bump_version(c,actor)
            c.execute("""INSERT INTO audit(actor,action,platform,address)
                SELECT actor,'revoke',platform,address FROM grants WHERE actor=?""", (actor,))
            revoked = c.execute("DELETE FROM grants WHERE actor=?", (actor,)).rowcount
            cancelled = self.cancel_scope(c,"actor=?",(actor,))
            return {"revoked": revoked, "cancelled": cancelled}

    @staticmethod
    def validate_body(body):
        if not isinstance(body,str) or not body.strip() or len(body) > 4000:
            raise ValueError("Message must contain 1-4000 characters")

    @staticmethod
    def queue(c, endpoint, body, actor=None):
        c.execute("INSERT INTO outbox(platform,address,body,actor) VALUES(?,?,?,?)",
                  (endpoint.platform, endpoint.address, body, actor))
        return c.execute("SELECT last_insert_rowid()").fetchone()[0]

    def send_as(self, actor, endpoint, body):
        """Call only after authentication; grants are independent of mail roles."""
        self.validate_body(body)
        with self.transaction() as c:
            row = c.execute("""SELECT 1 FROM grants g JOIN contacts t
              ON g.platform=t.platform AND g.address=t.address
              WHERE g.actor=? AND g.platform=? AND g.address=? AND t.enabled=1""",
              (actor, endpoint.platform, endpoint.address)).fetchone()
            if not row:
                raise PermissionError("Messaging access not granted")
            job = self.queue(c, endpoint, body, actor)
            c.execute("INSERT INTO audit(actor,action,platform,address) VALUES(?,?,?,?)",
                      (actor, "send_queued", endpoint.platform, endpoint.address))
            return job

    def receive(self, source, event_id, nickname, body, *, own_message=False):
        """Trusted adapter entry point. Adapters must supply stable IDs and detect echoes."""
        self.validate_body(body)
        if own_message:
            return []
        if not event_id or len(event_id)>256:
            raise ValueError("Invalid event ID")
        with self.transaction() as c:
            contact = c.execute("SELECT room,enabled FROM contacts WHERE platform=? AND address=?",
                                (source.platform,source.address)).fetchone()
            if not contact:
                return []
            result = c.execute("INSERT OR IGNORE INTO events VALUES(?,?,?)",
                               (source.platform,source.address,event_id))
            if not result.rowcount:
                return []
            if body in COMMANDS and source.platform != "telegram":
                c.execute("UPDATE contacts SET enabled=? WHERE platform=? AND address=?",
                          (int(COMMANDS[body]),source.platform,source.address))
                if not COMMANDS[body]:
                    self.cancel_scope(c,"platform=? AND address=?",(source.platform,source.address))
                return []
            if not contact[1]:
                return []
            name = " ".join(str(nickname).split())[:80]
            c.execute("INSERT INTO inbox(platform,address,event_id,nickname,body) VALUES(?,?,?,?,?)",
                      (source.platform,source.address,event_id,name,body))
            payload = f"[{source.platform}] {name}: {body}"
            targets = c.execute("""SELECT platform,address FROM contacts
              WHERE room=? AND enabled=1 AND NOT(platform=? AND address=?)""",
              (contact[0],source.platform,source.address)).fetchall()
            return [self.queue(c,Endpoint(p,a),payload) for p,a in targets]

    def pending(self, limit=100):
        """Inspection only. Transport claiming/delivery not implemented."""
        if not 1 <= limit <= 1000:
            raise ValueError("Invalid limit")
        with self.transaction() as c:
            return c.execute("SELECT id,platform,address,body,actor FROM outbox WHERE status='pending' ORDER BY id LIMIT ?",(limit,)).fetchall()
