"""Durable delivery state. One active worker per platform is required."""
from bridge_core import PLATFORMS

class Delivery:
    def __init__(self, bridge):
        self.bridge = bridge
        with bridge.transaction() as c:
            c.execute("CREATE TABLE IF NOT EXISTS transport_cursor (platform TEXT PRIMARY KEY, offset INTEGER NOT NULL)")
            c.execute("CREATE TABLE IF NOT EXISTS delivery_result (job INTEGER PRIMARY KEY, detail TEXT NOT NULL, FOREIGN KEY(job) REFERENCES outbox(id))")

    def offset(self, platform):
        with self.bridge.transaction() as c:
            r = c.execute("SELECT offset FROM transport_cursor WHERE platform=?", (platform,)).fetchone()
            return r[0] if r else 0

    def advance(self, platform, offset):
        with self.bridge.transaction() as c:
            c.execute("INSERT INTO transport_cursor VALUES(?,?) ON CONFLICT(platform) DO UPDATE SET offset=max(offset,excluded.offset)", (platform,offset))

    def recover(self, platform):
        """Only run after verifying no other sender for this platform is active."""
        with self.bridge.transaction() as c:
            c.execute("UPDATE outbox SET status='unknown' WHERE platform=? AND status='sending'", (platform,))

    def claim(self, platform, *, addresses=None):
        if platform not in PLATFORMS:
            raise ValueError("Invalid platform")
        with self.bridge.transaction() as c:
            # Check current permission and opt-in again before claiming.
            c.execute("""UPDATE outbox SET status='cancelled' WHERE platform=? AND status='pending'
                AND (NOT EXISTS(SELECT 1 FROM contacts t WHERE t.platform=outbox.platform AND t.address=outbox.address AND t.enabled=1)
                OR (actor IS NOT NULL AND NOT EXISTS(SELECT 1 FROM grants g WHERE g.actor=outbox.actor AND g.platform=outbox.platform AND g.address=outbox.address)))""",(platform,))
            if addresses is None:
                r = c.execute("SELECT id,address,body FROM outbox WHERE platform=? AND status='pending' ORDER BY id LIMIT 1",(platform,)).fetchone()
            else:
                allowed = set(addresses)
                r = next((row for row in c.execute("SELECT id,address,body FROM outbox WHERE platform=? AND status='pending' ORDER BY id",(platform,)) if row[1] in allowed), None)
            if r:
                c.execute("UPDATE outbox SET status='sending' WHERE id=?",(r[0],))
            return r

    def finish(self, job, status, detail=""):
        if status not in ("sent","failed","unknown","pending"):
            raise ValueError("Invalid status")
        with self.bridge.transaction() as c:
            r = c.execute("UPDATE outbox SET status=? WHERE id=? AND status='sending'",(status,job))
            if r.rowcount != 1:
                raise RuntimeError("Job is not sending")
            c.execute("INSERT OR REPLACE INTO delivery_result VALUES(?,?)",(job,detail[:100]))
