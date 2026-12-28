# Plan 8: chat safeguards before announcing (short design)

Issues #9 (rate limits never trigger) and #1 (p99 CPU over the 10 ms free limit). $0, Cloudflare free plan only.

## Why
The owner wants chat safe enough to announce the site. Expected traffic is low.

## What we found
- **Workers AI can't run out first.** A topic search costs about 0.05 of the 10,000 free daily neurons, so about 180k searches a day. Name lookups cost nothing.
- **The Worker's 100k requests/day is the real cap.** A request the Worker refuses still counts, so no limiter inside the Worker protects it. When it is hit, Cloudflare answers with its own error page, with no CORS headers, so the browser sees a failed fetch, the same as being offline.
- The map is static on Hostinger and keeps working whatever happens to chat.

## Approaches
1. **Keep today's approximate limits and make running out graceful (chosen by the owner).** Smallest change; fits a quiet launch.
2. Exact per-person limits with a Durable Object. Precise, but it doesn't protect the 100k cap and adds a second 100k/day cap. Rejected.
3. A Cloudflare firewall rate-limit rule in front of the Worker. It stops floods before they count, but needs DNS moved from Hostinger to Cloudflare and a chat subdomain. Kept in reserve if real abuse appears.

## Design
**A. Graceful failure (web).** Because the browser can't tell "daily cap hit" from "offline", the `offline` message becomes: "Search can't be reached right now. It may be resting for today: try again later, or search by name above." `resting` (AI quota) and `rate_limited` stay as they are. Test: a failed fetch shows the new message.

**B. Rate limits (#9).** No code change. `PER_IP` 10/60 s, `GLOBAL` 300/60 s and the per-isolate fallback stay as a cheap, approximate first filter. Docs (NOTES, DEPLOY) say plainly that they are approximate and what happens at each cap. #9 is closed with that reasoning and a pointer to option 3.

**C. CPU diagnosis (#1).**
- The Worker logs one line per chat request: `{n}`, its request number within the isolate (no IP, no question). It stays in; it's cheap and useful later. *(My call.)*
- Measure with `scripts/chat_load.sh` against the live Worker, spaced out so searches aren't refused, while `wrangler tail --format json` captures each request's CPU time next to its `n`. This replaces `scripts/worker_cpu.py`, which needs the invalid `.env` API token. *(My call.)*
- Report p50/p90/p99 and whether the slow requests are the isolate's first ones (startup billed to the request) or scattered (GC).
- **Decision point:** the fix depends on the answer, so it comes back to the owner with numbers: shrink or split startup work, cut per-request allocation, or accept the tail (no 1102 errors seen so far). #1 is updated with the findings.

Deploying the logging change to the live Worker happens only on the owner's go.

## Non-goals
Durable Objects, DNS moves, paid plans, changing the limits' numbers, the "ask" mode (#8).
