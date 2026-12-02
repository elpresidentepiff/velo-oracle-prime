# Historical-access investigation — leaked credentials

**Purpose:** determine whether anyone other than the owner used the credentials that were public in the repository. Rotation stops future use; this investigation looks for past use.

**Owner-side only.** The agent has no Supabase, Railway or Racing API production access. Do not put raw IP addresses, tokens, request bodies or personal data in this repository. Keep raw evidence in a restricted folder and record only counts, categories and hashes here.

---

## 1. Exposure windows

| Credential | First public commit | Days public at 2026-12-01 | Live at audit? |
|---|---|---|---|
| Supabase `service_role` JWT | 2025-12-21 | 345 | **Yes** |
| Supabase PAT `sbp_2a77…` | 2025-12-21 | 345 | No (401) |
| Racing API pair `cHHx…` / `D2Zl…` | 2026-05-20 | 195 | **Yes** |
| Racing API pair `VkP2…` / `fqvq…` | 2025-12-21 | 345 | No (401) |
| Racing API pair `2cYS…` / `6lSM…` | 2025-10-12 | 415 | No (401) |
| Supabase anon JWT | 2026-03-10 | 266 | Public by design |

Investigation window: **2025-10-12 00:00 UTC to 2026-12-01 23:59 UTC**, with extra attention to the periods when the live credentials were public.

---

## 2. Evidence sources and queries

### 2.1 Supabase

| Source | What to look for | Where |
|---|---|---|
| Project API logs | Requests with the leaked service-role JWT, unusual IPs/user agents, bursts, `select=*`, writes to learning tables | Supabase Dashboard → Logs → API / Postgres |
| Postgres logs | `SET ROLE service_role`, mass deletes/updates, schema changes, RLS changes | Logs → Postgres |
| Auth logs | New users, sign-ins, password changes, MFA changes | Authentication → Logs |
| Organization audit log | Token creation/revocation, project member changes, billing changes | Organization → Audit Log |
| Database backups | Unexpected restore points or snapshot changes | Settings → Backups |

Suggested filters (adjust to the dashboard's query syntax):

```text
request.path like /rest/v1/%
request.headers.apikey = <leaked-key-fingerprint>
request.headers.user-agent not like "supabase-js/%"
response.status = 200
```

If the dashboard cannot filter by key fingerprint, export the API log for the exposure window and grep locally in a restricted folder.

### 2.2 Railway

| Source | What to look for |
|---|---|
| Deploy logs | Deploys the owner did not trigger, new services, changed start commands |
| HTTP/edge logs | Requests from unexpected regions, bursts, 401/403 spikes |
| Variables | `SUPABASE_SERVICE_ROLE_KEY` or `RACING_API_*` changed outside the owner's actions |
| Metrics | CPU/network spikes at unusual hours, egress to unknown destinations |

Project: `sincere-empathy`; service: `velo-results-sigma`; config `railway.eod.toml`.

### 2.3 GitHub

| Source | What to look for |
|---|---|
| Audit log | Clone/download events, new deploy keys, new collaborators, branch protection changes |
| Traffic | Clone/view spikes around disclosure or after security posts |
| Forks | Forks created after the exposure; forks retain history even after a purge |
| Secret scanning | Alerts for the same credential families |
| Commit authors | Commits by unknown authors or email addresses |

### 2.4 Racing API provider

| Source | What to look for |
|---|---|
| Account login history | Logins from unknown IPs/devices |
| API usage | Request volume, endpoints, dates outside VÉLØ's normal schedule |
| Billing/usage | Unexpected overage or plan changes |
| Support | Ask the provider for access logs if the dashboard does not expose them |

---

## 3. Indicators of compromise

Record `yes / no / unknown` for each. A `yes` is not proof of malicious use, but it requires escalation.

| Indicator | Result | Evidence reference |
|---|---|---|
| API requests with the leaked service-role JWT from an unknown IP | | |
| Mass `SELECT` on `velo_*`, `canonical_*`, `racing_*` tables | | |
| Writes/deletes in learning, verdict or model tables | | |
| New Supabase users, API keys, webhooks or project members | | |
| RLS disabled or policies dropped | | |
| New Railway service/deploy/variable not made by the owner | | |
| GitHub clone spike or new fork after disclosure | | |
| Racing API usage outside VÉLØ's schedule | | |
| Racing API login from an unknown device | | |

---

## 4. Evidence log

| # | Date/time UTC | Source | Query / filter | Result (counts only) | Evidence hash | Reviewer |
|---|---|---|---|---|---|---|
| 1 | | | | | | |
| 2 | | | | | | |

Store raw exports in a restricted folder outside the repository. If an export must be referenced, record its SHA-256 hash, not its contents.

---

## 5. Decision

| Outcome | Criteria | Action |
|---|---|---|
| **No evidence found** | All sources reviewed; no unknown access; no unexplained writes/deploys | Record the review dates and close the investigation with a residual-risk note |
| **Inconclusive** | Logs unavailable, retention expired, or provider cannot supply them | State the gap; increase monitoring; consider notifying affected users if data exposure is possible |
| **Evidence found** | Unknown access, unexplained writes, new keys/users, or data exfiltration indicators | Preserve logs, escalate to the owner, rotate again, review data protection obligations, consider legal/regulatory advice |

Do not close the investigation merely because rotation succeeded. Rotation and historical access are separate questions.

---

## 6. Close-out

- [ ] All four sources reviewed for the full window.
- [ ] Evidence log filled with counts and hashes.
- [ ] Decision recorded with reviewer initials and date.
- [ ] Raw evidence stored outside the repo, access restricted.
- [ ] Incident report updated with the outcome (no secrets, no raw IPs).
