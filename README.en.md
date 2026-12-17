# Skyski-MSN-Bridge

Current develop checkpoint (2026-12-17): experimental Python bridge, separate provider workers, SQLite routing and delivery, local owner dashboard and Email internal API. Runtime status CI passed (50057603836). Whole-user grant revocation is implemented; new tests pending CI; Email deactivation linkage, native Windows and Docker packaging, live verification and production security remain unfinished. The old plan below is historical and not the current repository status. See docs/development.md and docs/internal-api.md. No production release.

Development branch update (2026-12-17): development has started. The previous planning text below is historical; the current scope is simultaneous Escargot and CrossTalk, Telegram, a shared Web UI for Windows native and Linux Docker, and separate messaging permissions integrated with Skyski-Shared-Email. Core routing and experimental Telegram transport are implemented but untested. No deployable release. See docs/development.md and docs/protocol-research.md.


**Status: Planned / Not started.**

This private repository currently stores the development plan only. No implementation, deployable build, or release exists yet.

## Next steps

1. Validate Escargot authentication, contact management, MSNP sessions and bidirectional text messaging on Debian.
2. Evaluate Node.js msnclient and libpurple / purple-msn for compatibility, licensing, maintainability and secure authentication.
3. Integrate the Telegram Bot API and verify bidirectional messaging in a designated group.
4. Implement independent per-contact opt-in/out, routing, persistence, reconnect, deduplication and loop prevention.
5. Verify interoperability with the existing Telegram-Minecraft bridge.
6. Complete Docker Compose deployment, automated tests, real-account integration tests and stability tests before release.

## Scope and architecture

The project bridges MSN Messenger / Windows Live Messenger via Escargot and one designated Telegram group. It runs entirely on Debian, preferably with Docker Compose, without Windows, Wine, XP virtual machines, WHS v1 or Lenovo D400. The existing Telegram-Minecraft project remains independent; no new Spigot plugin is in scope.

A dedicated Escargot bot account communicates with MSN contacts through an MSN adapter. A central routing core connects the adapter to a Telegram Bot API adapter. The existing Minecraft bridge may optionally exchange messages via the same Telegram group. No separate MSN server is required.

## Planned features

- Bidirectional text relay, sender and source labels, and fan-out to other opted-in MSN contacts without echoing to the original sender.
- Independent per-contact controls: start, stop, help, status and nickname configuration (retain the Chinese command strings specified in the Chinese README).
- Restrict authorized contacts and the destination group; persist opt-in state and necessary message identifiers.
- Reconnect with backoff, bounded queues, rate limits, timeouts, deduplication and loop prevention.
- Bounded logs; do not log credentials, bot tokens or unnecessary message contents.
- Unicode text and emoji support, with length handling according to platform limits.

## Provisional technology

Debian 12/13; Docker Compose; headless Node.js with msnclient/MSNP9 as the first candidate, libpurple / purple-msn as an alternative; official Telegram Bot API with long polling; SQLite persistent volume; JSON examples and secrets stored separately; Docker restart policy. No public inbound port is required. Outbound connectivity to Escargot and Telegram is required.

All dependency choices remain subject to verification, including licensing, authentication and TLS certificate validation. Do not disable TLS verification.

## Existing Minecraft bridge

Bot-to-bot interoperability is conditional on Telegram's current API behavior, permissions, settings and filtering by the existing bridge. Verify both directions using the official documentation and real integration tests. Prefer existing configuration or interfaces rather than rewriting the Spigot plugin. The core MSN-Telegram service must work independently of Minecraft.

## Acceptance and release

Verify real-account authentication, contact state, concurrent conversations, multilingual messaging, group routing, opt-in/out, restart persistence, network recovery, rate limits and loop prevention. Test Docker builds and lifecycle, record actual resource usage, and document Minecraft compatibility separately. Maintain Chinese and English Markdown and TXT documentation. Use develop for future development and main for explicitly approved stable content or the initial plan. Never commit real credentials or private chat logs. Do not claim production readiness without actual testing.

## References to evaluate

- https://escargot.chat/
- https://github.com/tutmonde/msnclient
- https://github.com/Zombie-Ryushu/purple-msn
- https://core.telegram.org/bots/api
- https://core.telegram.org/bots/features#bot-to-bot-communication

## Current progress

Scope and proposed architecture documented. Technical validation, coding, tests and real-service integration have not started. Historical source code has not been recovered.

## Confirmed Minecraft integration: vanutp/tgbridge

The user has confirmed vanutp/tgbridge (MIT). Website: https://tgbridge.vanutp.dev/ ; source: https://github.com/vanutp/tgbridge .

- Keep Skyski-MSN-Bridge scoped to MSN and Telegram group messaging; do not reimplement the Minecraft plugin.
- Prefer separate bot tokens for each bridge and configure the same group and topic (if applicable). Never run independent pollers with the same bot token.
- Test Telegram bot-to-bot messaging in both directions, including TGBridge permissions, message filters, prefixes and topic configuration. This is not yet validated.
- If direct relay fails, evaluate a minimal optional adapter using the existing TGBridge developer API (https://tgbridge.vanutp.dev/en/api). Do not modify the existing instance without user approval.
- Acceptance: MSN to Minecraft, Minecraft to MSN and human Telegram messages to both sides, without duplication or loops. The core MSN-Telegram bridge must work independently of TGBridge.
- Listed platforms include Paper, Purpur, Folia, Fabric, Forge and NeoForge; do not assume official support for unmodified Spigot. Confirm the actual server implementation and version.

References: https://tgbridge.vanutp.dev/en/quickstart ; https://tgbridge.vanutp.dev/en/reference ; https://tgbridge.vanutp.dev/en/api ; https://modrinth.com/plugin/tgbridge

Deployment checkpoint (2026-12-17): unified local service, Linux Docker Compose and Windows foreground launcher added; new CI pending. Native Windows background lifecycle and actual service validation still pending. See docs/deployment.md.

Native background checkpoint: Docker smoke CI 50069190377 passed. Start-Background.cmd, Stop.cmd, Status.cmd and optional Install-Autostart.ps1 added; lifecycle CI pending. Logon task is not an SCM service. See docs/deployment.md.

Cross-container checkpoint: native lifecycle CI 50079497395 passed. Optional Linux Shared-Email sidecar network namespace override added; real transport smoke test pending. Host browser owner UI access in sidecar mode remains pending. See docs/deployment.md.

Scheduled task checkpoint: sidecar transport CI 50082421522 passed. Direct Windows logon task runtime and actual registration/start/stop/removal test added; CI pending. See docs/deployment.md.

Owner sidecar access: Windows task CI 50086468581 passed. Optional host-local owner UI tunnel added; CI pending. See docs/deployment.md.

Full-app checkpoint: owner tunnel CI 50096511551 passed. Added real deployed Email + Bridge sidecar integration and outage recovery acceptance; new CI pending. See docs/deployment.md.

Joint SSO checkpoint: all eight jobs in 50100964940 passed. Added real HTTPS Console + Email + Bridge browser regression; new CI pending. Central account disable is not yet a permanent Bridge grant revocation. See docs/deployment.md.

Security checkpoint: joint SSO CI 50121614659 passed. Durable claimed-job revocation and pre-dispatch/retry checks added; CI pending. In-flight delivery is not recallable. See docs/internal-api.md.
