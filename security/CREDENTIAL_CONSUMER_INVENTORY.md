# Credential consumer inventory — 2026-12-01

**Purpose:** know every place that reads a credential before rotating it, so rotation does not silently break the pipeline and so no retired consumer keeps a live key.

**Method:** exact-name search across `*.py`, `*.sh`, `*.yml`, `*.yaml`, `*.toml`, `*.md`, `*.json`, `*.txt`. Counts are references, not unique runtime secrets. No credential values are recorded here.

---

## 1. Summary

| Environment variable | Refs | Files | Top directories | Classification | Rotation impact |
|---|---:|---:|---|---|---|
| `SUPABASE_SERVICE_ROLE_KEY` | 269 | 191 | scripts 90, archive 64, docs 26, tests 21, app 19, src 16, workers 12 | **ACTIVE — privileged** | High: every server-side Supabase writer/reader must receive the new key |
| `RACING_API_PASSWORD` | 77 | 50 | archive 25, docs 22, workers 7, tests 5 | **RETIRED** | None if no live consumer; remove the variable after rotation |
| `RACING_API_KEY` | 10 | 8 | docs 6, src 4 | **RETIRED** | Low; remove legacy references |
| `RACING_API_PASS` | 5 | 2 | archive 3, workers 2 | **RETIRED alias** | Low; remove |
| `SUPABASE_ANON_KEY` | 37 | 17 | evidence 15, docs 9, app 4 | **PUBLIC by design** | None; anon key is safe to expose, but must not be confused with service-role |

Out of scope for this incident but tracked for the next pass: `OPENROUTER_API_KEY` (13 refs / 7 files), `ANTHROPIC_API_KEY` (9 / 8), `ZEP_API_KEY`, `FORMFAV_API_KEY`, `DEEPSEEK_API_KEY`.

---

## 2. `SUPABASE_SERVICE_ROLE_KEY` — active privileged consumer

**What it can do:** bypass RLS on the entire Supabase project. It is the highest-impact credential in the repository.

**Consumer classes:**

| Class | Examples | Runtime? | Required after rotation? |
|---|---|---|---|
| App runtime | `app/core/runtime_env.py`, `app/services/*`, `app/main.py` | Yes | Yes |
| Workers | `workers/*` (12 refs) | Some | Only for active workers |
| Ops scripts | `scripts/ops/*` (90 refs) | Yes | Yes for active EOD/scoring jobs |
| Tests | `tests/*` (21 refs) | CI/local | Yes where integration tests run |
| Archive/docs | `archive/*`, `docs/*` | No | No; should not contain a live key |

**Rotation checklist:**

1. Create the new service-role key in Supabase project `ltbsxbvfsxtnharjvqcm`.
2. Update Railway service variables for every active service (`velo-results-sigma`, scoring, dashboard, workers).
3. Update GitHub Actions secrets if any workflow reads it.
4. Redeploy/restart every service; verify a write and a read.
5. Revoke the old key; verify old key returns 401 and new key returns 200.
6. Remove `RACING_API_*` variables from Railway if no active service uses them.
7. Record the verification in the incident issue; do not record the key.

**Failure mode if skipped:** the old key remains valid until 2035 and anyone with the public git history can bypass RLS.

---

## 3. `RACING_API_PASSWORD` / `RACING_API_KEY` / `RACING_API_PASS` — retired

**Status:** The Racing API is permanently decommissioned for live use (`docs/current/ONE_TRUTH.md`). The guard modules `src/integrations/racing_client.py` and `src/integrations/racing_api.py` raise on instantiation. Production imports are blocked by `scripts/security/check_retired_dependencies.sh`.

**Consumers:**

- `archive/` and `docs/` — historical references; no runtime.
- `workers/` — legacy names; verify no active worker reads them. `workers/mutation_monitor.py` was rewritten to fail closed because its fetcher module no longer exists.
- `tests/` — guard tests only.
- `src/` — the guard modules; no network calls.

**Action:** after the owner confirms no active service uses the Racing API, remove `RACING_API_*` from Railway and delete the old provider credentials. The public history still contains them, so rotation is mandatory even though the code is retired.

---

## 4. `SUPABASE_ANON_KEY` — public client credential

**Status:** public by design; safe to ship to a browser only when RLS is correct. It is not a substitute for the service-role key.

**Consumers:** `app/` (client), `scripts/`, docs/evidence. It must never be used for privileged writes.

**Risk:** if a public table has no RLS, the anon key can read it when a grant exists. See `security/RLS_REVIEW_2026-12-01.md`.

---

## 5. Owner verification commands

Use the anon key (never the service-role key) for the read-only verification:

```bash
export SUPABASE_URL="https://ltbsxbvfsxtnharjvqcm.supabase.co"
export SUPABASE_ANON_KEY="<anon-key>"
python scripts/security/verify_supabase_anon_access.py
```

The script prints HTTP status and row counts only; it never prints row data. A table that returns rows to anon is a finding, not a pass, unless it is explicitly documented as public.

---

## 6. Change log

| Date | Change |
|---|---|
| 2026-12-01 | Inventory created after tree scrub; counts are references in the working tree, not historical counts. |
