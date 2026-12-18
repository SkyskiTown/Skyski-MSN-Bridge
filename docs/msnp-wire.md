# MSNP wire layer / MSNP 协议基础

Experimental offline framing for MSNP8/9. This is not a complete protocol client. Commands use CRLF and selected payload commands use byte lengths; TCP chunks may split any part of a frame. Text payloads use MIME and UTF-8. See:
- https://wiki.nina.chat/wiki/Protocols/MSNP/Reference/Commands
- https://wiki.nina.chat/wiki/Protocols/MSNP/Notification/Authentication
- https://www.hypothetic.org/docs/msn/research/msnp9.php
- https://wiki.nina.chat/wiki/Protocols/MSNP/MSNP8/SB_Messages

No live credentials, no login attempts, no actual server authentication. Service-specific negotiation, authentication, redirect trust, notification and switchboard connections, ACK handling, contact synchronization and challenge validation are pending. Do not apply this decoder blindly to another MSNP version; unsupported payload commands must be handled before a live connection. Local size limits are conservative, not an assertion about every server.

Service research: https://escargot.chat/support/faq/ ; https://www.crosstalk.im/compat ; https://www.crosstalk.im/blog/post/5 . CrossTalk currently displays an account breach notice at https://www.crosstalk.im/ ; use new unique test credentials only after password reset and verifying the official service. No personal credentials in repo, CI, or logs. Do not disable TLS validation.

CI: standard GitHub-hosted Ubuntu and Windows runners, Python 3.11 and 3.13, no secrets, no live account access. Windows legacy OS support and Docker deployment not tested by this matrix. Public source does not authorize publication of deployment data.

## Frame deadline audit
The receive loop now enforces one absolute monotonic deadline per complete frame, rather than restarting the full socket timeout for every fragment. Closes the connection on deadline or malformed framing. Regression uses a deterministic fragmented fake socket; actual provider network behavior remains unverified.
