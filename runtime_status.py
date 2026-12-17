"""Local supervisor observations, not proof of live message delivery."""
import time
from bridge_core import PLATFORMS

STATES = frozenset(("connecting", "authenticated", "retrying", "cleanup_failed", "stopped"))
STALE_AFTER = 20

class RuntimeStatus:
    def __init__(self, bridge, clock=time.time):
        self.bridge = bridge
        self.clock = clock
        with bridge.transaction() as c:
            c.execute("""CREATE TABLE IF NOT EXISTS runtime_status (
                platform TEXT PRIMARY KEY, state TEXT NOT NULL, observed REAL NOT NULL
            )""")

    def report(self, platform, state):
        if platform not in PLATFORMS or state not in STATES:
            raise ValueError("Invalid runtime observation")
        with self.bridge.transaction() as c:
            c.execute("""INSERT INTO runtime_status VALUES (?, ?, ?)
                ON CONFLICT(platform) DO UPDATE SET state=excluded.state,
                observed=excluded.observed""", (platform, state, self.clock()))

    def heartbeat(self, platforms):
        # Called only by the supervisor holding these providers' process locks.
        if not set(platforms) <= PLATFORMS:
            raise ValueError("Invalid platform")
        with self.bridge.transaction() as c:
            c.executemany("UPDATE runtime_status SET observed=? WHERE platform=? AND state!='stopped'",
                          [(self.clock(), p) for p in platforms])

    def snapshot(self):
        with self.bridge.transaction() as c:
            rows = {p: (s, t) for p, s, t in c.execute(
                "SELECT platform,state,observed FROM runtime_status")}
        now = self.clock()
        result = {}
        for p in sorted(PLATFORMS):
            if p not in rows:
                result[p] = "unknown"
                continue
            s, t = rows[p]
            if s not in STATES:
                result[p] = "unknown"
            elif s == "stopped":
                result[p] = s
            elif not 0 <= now - t <= STALE_AFTER:
                result[p] = "stale"
            else:
                result[p] = s
        return result
