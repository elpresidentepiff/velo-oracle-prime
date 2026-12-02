# Rotation checklist — leaked credentials

Use with `security/SECURITY_INCIDENT_2026-12-01.md` (full evidence and commands).
Owner handover: `security/OWNER_HANDOVER_SECURITY.md`.
History purge: `security/HISTORY_PURGE_RUNBOOK.md`.
Access investigation: `security/HISTORICAL_ACCESS_INVESTIGATION.md`.
Do the steps in order. Do not close this checklist until every box is ticked.

## 0. Before you start

- [ ] Read the incident report.
- [ ] Know which services use the Supabase key: Railway project `sincere-empathy` (`velo-results-sigma`, any ingestion worker), GitHub Actions secrets, local `.env`.
- [ ] Have the Supabase dashboard and The Racing API login ready.

## 1. Supabase service-role key (CRITICAL)

- [ ] Project `ltbsxbvfsxtnharjvqcm` → Project Settings → API Keys.
- [ ] Create a new secret key `velo-server-2026-12` (preferred), **or** generate a new JWT secret (breaking).
- [ ] Update Railway variables (`SUPABASE_SERVICE_ROLE_KEY`, any `SUPABASE_KEY` with service-role use).
- [ ] Update GitHub Actions secrets and local `.env`.
- [ ] Redeploy `velo-results-sigma`.
- [ ] Old key returns 401.
- [ ] New key returns 200; `/api/dashboard-truth` is healthy.
- [ ] Disable legacy keys / finish JWT rotation.

## 2. Supabase personal access token

- [ ] Revoke unknown tokens at <https://supabase.com/dashboard/account/tokens>.
- [ ] Review the organization audit log for actions you did not perform.

## 3. Racing API (LIVE pair `cHHx…` / `D2Zl…`)

- [ ] Sign in at <https://www.theracingapi.com>.
- [ ] Change password / regenerate Basic Auth credentials.
- [ ] Update Railway `RACING_API_USERNAME` / `RACING_API_PASSWORD`.
- [ ] Old pair returns 401.
- [ ] New pair returns 200.
- [ ] Change or close the two dead accounts (`VkP2…`, `2cYS…`) if still yours.

## 4. GitHub

- [ ] Settings → Code security → Secret scanning: ON.
- [ ] Push protection: ON.
- [ ] Dependabot alerts and security updates: ON.
- [ ] `secret-scan` CI job required on `main`.

## 5. History (after rotation)

- [ ] Run `scripts/security/verify_supabase_anon_access.py` with the anon key; attach the sanitized report.
- [ ] Complete `security/HISTORICAL_ACCESS_INVESTIGATION.md`.
- [ ] Decide: purge history with `git filter-repo` **or** accept the old values remain in history.
- [ ] Record the decision and date in the incident report.
- [ ] If purging: follow `security/HISTORY_PURGE_RUNBOOK.md`; coordinate force-push, close/reopen PRs, warn forks.

## 6. Close-out

- [ ] Re-run `scripts/security/scan_secrets.sh` → 0 findings.
- [ ] Update `security/SECURITY_INCIDENT_2026-12-01.md` status from OPEN to CLOSED, with rotation date and initials.
- [ ] Commit the incident report, `.gitleaks.toml`, scan script and CI change.
