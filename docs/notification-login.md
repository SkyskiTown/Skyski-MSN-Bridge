# Notification login / 登录协商与传输

Development only. Implements offline VER/CVR/TWN USR negotiation, explicit ticket-provider boundary, bounded trusted notification redirects, account checks, and opt-in legacy TCP framing. No real password handling or HTTPS ticket acquisition; no live login, roster, presence, or service-specific challenge handling yet. The server allowlist must be independently configured for each provider. Arbitrary server-provided addresses and CVR URLs are rejected or ignored. Legacy MSNP TCP carries messages and tickets without transport encryption; explicit owner opt-in is required. Never send raw passwords over it. Socket timeout is per read; an overall handshake deadline remains to be implemented before live use.

Protocol reference: https://wiki.nina.chat/wiki/Protocols/MSNP/MSNP8/Authentication ; https://www.hypothetic.org/docs/msn/notification/authentication-example.php .

CrossTalk official patching guide identifies ms.msgrsvcs.ctsrv.xyz and pp.login.ugnet.xyz for older clients: https://crosstalk.im/guides/patching . These are research leads, not a verified bot login contract. Escargot official guide: https://escargot.chat/connect/guides/ . Verify HTTPS endpoints and TLS trust, and the real notification redirect hosts, separately before enabling live login. No credential is sent by the new login module. No insecure fallback.

Previous CI: 50020697009, commit 9723d034, four successful Windows/Linux jobs. Seven new offline tests added. Next: independently verified ticket-provider implementations, notification contact synchronization, full dual-worker integration, Web UI, Email integration, deployment and end-to-end validation.
