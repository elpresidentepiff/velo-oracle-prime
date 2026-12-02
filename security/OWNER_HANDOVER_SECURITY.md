# Owner handover — Phase 1 security completion

**Status:** GitHub-side containment is implemented. Phase 1 is **not complete** until the owner rotates the two live credentials and records the verification.

**Agent boundary:** no Supabase, Railway or Racing API production access. Every action below is owner-side. Do not paste credential values into this repository, an issue, a PR or a chat.

---

## Action 1 — Rotate the live Supabase `service_role` key (CRITICAL)

**Why:** the JWT was public for 345 days and returned HTTP 200 on 2026-12-01. It bypasses RLS on project `ltbsxbvfsxtnharjvqcm`.

1. Supabase Dashboard → project `ltbsxbvfsxtnharjvqcm` → Project Settings → API Keys.
2. Create a new secret key (preferred name `velo-server-2026-12`), or rotate the JWT secret if the project requires it.
3. Update Railway service variables for every active service in project `sincere-empathy`: at minimum `velo-results-sigma`; also any scoring/dashboard/worker service that reads `SUPABASE_SERVICE_ROLE_KEY`.
4. Update GitHub Actions secrets and local `.env` files.
5. Redeploy/restart each service.
6. Verify:
   - Old key: `GET {SUPABASE_URL}/rest/v1/` with `apikey: <old>` → **401**.
   - New key: same request → **200**.
   - `/api/dashboard-truth` responds and the latest EOD record is present.
7. Revoke the old key in the dashboard.
8. Record the date/time, service list and status codes in the incident issue.

**Rollback:** keep the old key active until the new key is verified on every service. If a service fails, revert its variable to the old key, fix the service, then revoke the old key.

---

## Action 2 — Rotate the live Racing API pair

**Why:** the `cHHx…` / `D2Zl…` pair was public for 195 days and returned HTTP 200 on 2026-12-01.

1. Sign in at <https://www.theracingapi.com>.
2. Change the password / regenerate Basic Auth credentials.
3. Update Railway `RACING_API_USERNAME` / `RACING_API_PASSWORD` **only if an active service still uses them**. The Racing API is retired for live use; if no service needs it, delete the variables instead.
4. Verify old pair → **401**; new pair → **200**.
5. Change or close the two dead accounts (`VkP2…`, `2cYS…`) if they are still yours.
6. Record the date/time and status codes.

**Rollback:** keep the old pair active until the new pair is verified, then revoke.

---

## Action 3 — Verify anon access with the public key

**Why:** 34 public tables have no RLS; 12 have RLS but no policy. Static review cannot prove the live grant state.

```bash
export SUPABASE_URL="https://ltbsxbvfsxtnharjvqcm.supabase.co"
export SUPABASE_ANON_KEY="<anon-key>"
python scripts/security/verify_supabase_anon_access.py --output /secure/velo-anon-report.json
```

Expected output: every sensitive table is `DENIED` or `EMPTY`; `races` and `runners` may be `PUBLIC` (they have explicit anon policies). A `LEAK` line means anon can read a table that should be protected.

Also run the three SQL queries in `security/RLS_REVIEW_2026-12-01.md` §5 and attach the results (no row data).

**Do not apply** `security/proposed/2026-12-01_enable_rls_unprotected_tables.sql` until the read policies for the dashboard/API are defined and tested in staging.

---

## Action 4 — Historical-access investigation

Follow `security/HISTORICAL_ACCESS_INVESTIGATION.md`. Check Supabase API/Postgres/auth/audit logs, Railway deploy/HTTP logs, GitHub audit/traffic/fork data, and Racing API login/usage history for the exposure window. Record counts and hashes only; keep raw IPs and request bodies in a restricted folder outside the repository.

**Decision:** no evidence / inconclusive / evidence found. Rotation does not answer this question.

---

## Action 5 — History purge (only after Actions 1 and 2)

Follow `security/HISTORY_PURGE_RUNBOOK.md`. Do not run it before the old credentials are dead. It rewrites every commit SHA, requires a force-push, invalidates open PR heads and does not affect forks.

---

## Action 6 — GitHub repository settings

- [ ] Settings → Code security → Secret scanning: ON.
- [ ] Push protection: ON.
- [ ] Dependabot alerts and security updates: ON.
- [ ] Make the `secret-scan` CI job a required check on `main`.
- [ ] Review the 29 open PRs for secrets before merging (the scanner runs on PRs, but review the diff).
- [ ] Enable audit-log streaming if the plan supports it.

---

## Action 7 — Railway cleanup

- [ ] Confirm the authoritative services in project `sincere-empathy` (see #174).
- [ ] Remove `RACING_API_*` variables from services that no longer use the retired API.
- [ ] Confirm only one 21:00 EOD owner exists: `velo-results-sigma` with `/railway.eod.toml` and `VELO_SIGMA_RUN_TYPE=results_reconciliation_eod`.
- [ ] Confirm `score-daily.yml` is manual-only in GitHub Actions.
- [ ] Redeploy after the Supabase key change and capture the deploy ID.

---

## Evidence to return

Return only:

- Status codes for old/new credentials (401/200).
- Service names and deploy IDs.
- The sanitized anon-probe JSON (status and row counts only).
- The RLS SQL query results (table names, `rowsecurity`, policy names/roles; no row data).
- The historical-access decision and evidence hashes.
- The history-purge date and verification result, if performed.

Do not return the credential values, raw logs, IP addresses or database rows.

---

## What is already done in the repository

| Control | Location |
|---|---|
| 8 credentials scrubbed from 12 files | `security/SECURITY_INCIDENT_2026-12-01.md` |
| gitleaks policy | `.gitleaks.toml` |
| Working-tree and staged scans | `scripts/security/scan_secrets.sh` |
| Value-free report sanitizer | `scripts/security/summarize_gitleaks.py` |
| Blocking CI secret scan | `.github/workflows/ci.yml` |
| Pre-commit hook | `.pre-commit-config.yaml` |
| Fake-secret regression tests | `tests/security/test_secret_scan_regression.py` |
| Full-history summary | `security/FULL_HISTORY_SCAN_2026-12-01.md` |
| Credential consumer inventory | `security/CREDENTIAL_CONSUMER_INVENTORY.md` |
| Retired Racing API gate | `scripts/security/check_retired_dependencies.sh` |
| RLS review and ratchet | `security/RLS_REVIEW_2026-12-01.md`, `tests/security/test_rls_static.py` |
| Anon probe | `scripts/security/verify_supabase_anon_access.py` |
