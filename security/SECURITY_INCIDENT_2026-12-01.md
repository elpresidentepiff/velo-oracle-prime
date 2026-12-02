# Security incident — live credentials in a public repository

**Repository:** `github.com/elpresidentepiff/velo-oracle-prime` (public, created 2025-12-04)
**Detected:** 2026-12-01, 22:55–22:57 UTC
**Severity:** CRITICAL
**Status:** OPEN — working tree cleaned, CI gate added; **provider-side rotation is still required and only the owner can do it.**

---

## 1. Summary

A full working-tree scan with gitleaks 8.30.1 produced 3,996 raw matches. Triage reduced that to **eight real credential values in three families, spread across 12 files**. Two of them were still accepted by the provider at the time of the check:

| # | Credential | Where it lived | First public commit | Days public | Live check 2026-12-01 22:57 UTC | Verdict |
|---|---|---|---|---|---|---|
| 1 | **Supabase `service_role` JWT** for project `ltbsxbvfsxtnharjvqcm` (exp 2035-11-19) | `evidence/GATE_B_SECRETS_HYGIENE.md:75` | 2025-12-21 | 345 | `GET /rest/v1/` → **200** | **LIVE — rotate now** |
| 2 | Supabase personal access token `sbp_2a77…` | `evidence/GATE_B_SECRETS_HYGIENE.md` (3 places), `evidence/RELEASE_CHECKLIST_V1_EVIDENCE.md` (3 places) | 2025-12-21 | 345 | `GET /v1/projects/<ref>` → 401 | Revoked/expired; revoke explicitly anyway |
| 3 | Racing API Basic Auth pair `cHHx…` / `D2Zl…` | `scripts/audit/check_results.py`, four archived scripts | 2026-05-20 | 195 | `GET /v1/courses/regions` → **200** | **LIVE — rotate now** |
| 4 | Racing API Basic Auth pair `VkP2…` / `fqvq…` | `docs/QUICK_START.md`, `docs/PRODUCTION_DEPLOYMENT.md`, `docs/archive/PHASE1_1_EVIDENCE_PACK.md` | 2025-12-21 | 345 | 401 | Dead; change the password if the account still exists |
| 5 | Racing API Basic Auth pair `2cYS…` / `6lSM…` | `docs/VELO_DEVELOPER_BLUEPRINT.md` | 2025-10-12 (initial commit) | 415 | 401 | Dead; change the password if the account still exists |
| 6 | Supabase anon JWT (same project) | `docs/archive/PHASE2_DEPLOYMENT.md` (3 places) | 2026-03-10 | 266 | Public by design | Removed from docs; not a secret |

The anon key is public by design and is not the incident. The service-role key is the incident: it bypasses Row Level Security and gives full read/write access to every table in the project. Anyone who cloned or forked this public repository since December 2025 could hold it.

**The most uncomfortable finding:** `evidence/GATE_B_SECRETS_HYGIENE.md` is the release checklist's own secrets-hygiene evidence file. It records the rotation as "NOT COMPLETED" — and prints the live service-role JWT and the Supabase PAT two lines below that statement. The control existed on paper and shipped the key in the same document.

---

## 2. What I changed locally

All of this is in the working tree only. Nothing was pushed, and no Supabase or Racing API setting was touched.

1. **Scrubbed 12 files** (values replaced with `<REDACTED-…>`, `<set-in-railway>`, `${RACING_API_USERNAME}`, or `os.getenv(...)`):
   - `evidence/GATE_B_SECRETS_HYGIENE.md`
   - `evidence/RELEASE_CHECKLIST_V1_EVIDENCE.md`
   - `docs/archive/PHASE2_DEPLOYMENT.md`
   - `docs/archive/PHASE1_1_EVIDENCE_PACK.md`
   - `docs/PRODUCTION_DEPLOYMENT.md`
   - `docs/QUICK_START.md`
   - `docs/VELO_DEVELOPER_BLUEPRINT.md`
   - `scripts/audit/check_results.py`
   - `archive/legacy/2026-05-19-cleanup/scripts/check_results_0422.py`
   - `archive/legacy/2026-05-19-cleanup/scripts/explore_racing_api.py`
   - `archive/legacy/2026-05-19-cleanup/scripts/fetch_results_0422.py`
   - `archive/legacy/2026-05-19-cleanup/scripts/fetch_results_0423.py`
2. **Added `.gitleaks.toml`** with default rules plus custom rules for Supabase PATs (`sbp_` + 40 hex), service-role JWTs (base64url payload contains `service_role`), and Racing API Basic Auth assignments. Known false positives in scraped race data and documentation placeholders are allowlisted by path/regex, not by disabling rules.
3. **Added `scripts/security/scan_secrets.sh`** — one command, no local install needed.
4. **Added a blocking `secret-scan` job to `.github/workflows/ci.yml`** — every PR and push to `main`/`feature/v10-launch` now scans the working tree and fails on a finding.
5. **Re-ran the scan:** `gitleaks dir .` → **0 findings** across 512 MB of the working tree (23.4 s). Files larger than 10 MB (parquet training data, one 11 MB JSONL) are skipped by policy and documented below.

Scrubbing the working tree does **not** remove the values from git history. The repository is public; the old commits remain reachable on GitHub. Rotation is the only remediation that actually revokes access.

---

## 3. Rotation runbook (owner action, ~20 minutes)

### 3.1 Supabase service-role key — do this first

The project ref is `ltbsxbvfsxtnharjvqcm`. The leaked key is a legacy JWT signed with the project's JWT secret, valid until 2035.

**Preferred path — new API keys (zero downtime, if the project shows them):**

1. Supabase Dashboard → project `ltbsxbvfsxtnharjvqcm` → **Project Settings → API Keys**.
2. If **publishable / secret keys** are available: create a new secret key named `velo-server-2026-12`.
3. Update the server-side consumers:
   - Railway project `sincere-empathy`, service `velo-results-sigma`: `SUPABASE_SERVICE_ROLE_KEY` (and any `SUPABASE_KEY` that needs service-role privileges).
   - Any GitHub Actions secret or local `.env` that uses the old key.
4. Redeploy `velo-results-sigma` and check `/api/dashboard-truth` is healthy.
5. Disable the legacy JWT keys (or rotate the JWT secret) once the new key is confirmed working.

**Fallback — rotate the JWT secret (breaking, immediate):**

1. **Project Settings → API → JWT Settings → Generate new JWT secret.**
2. This invalidates the leaked service-role key *and* the anon key immediately.
3. Update **every** consumer before or at the same time: Railway `velo-results-sigma`, `velo-daily-ingestion` (if it still exists), GitHub Actions secrets, local `.env` files, and any external script.
4. Redeploy and verify.

**Verification:**

```bash
# old key must now return 401
curl -s -o /dev/null -w '%{http_code}\n' \
  "https://ltbsxbvfsxtnharjvqcm.supabase.co/rest/v1/" \
  -H "apikey: $OLD_KEY" -H "Authorization: Bearer $OLD_KEY"

# new key must return 200
curl -s -o /dev/null -w '%{http_code}\n' \
  "https://ltbsxbvfsxtnharjvqcm.supabase.co/rest/v1/" \
  -H "apikey: $NEW_KEY" -H "Authorization: Bearer $NEW_KEY"
```

### 3.2 Supabase personal access token

The token already returns 401, which suggests it was revoked or expired. Make it explicit:

1. Go to <https://supabase.com/dashboard/account/tokens>.
2. Revoke every token you do not recognise, and revoke the leaked one if it is still listed.
3. Check the organization audit log for management actions you did not perform.

### 3.3 Racing API credentials

The live pair is the one in `scripts/audit/check_results.py` (`cHHx…` / `D2Zl…`).

1. Sign in to <https://www.theracingapi.com> with the account that owns that pair.
2. Change the password / regenerate the Basic Auth credentials.
3. Update Railway variables `RACING_API_USERNAME` and `RACING_API_PASSWORD` (project `sincere-empathy`, and any other service that uses them).
4. Verify the old pair returns 401 and the new pair returns 200:

```bash
curl -s -o /dev/null -w '%{http_code}\n' \
  -u "$RACING_API_USERNAME:$RACING_API_PASSWORD" \
  "https://api.theracingapi.com/v1/courses/regions"
```

5. The other two pairs (`VkP2…`, `2cYS…`) are already dead. If those accounts are still yours, change their passwords or close them so they cannot be reactivated.

### 3.4 Railway

Project `sincere-empathy` is where the live services run. After updating variables:

1. Redeploy `velo-results-sigma` (the 21:00 UTC results job).
2. Confirm the next scheduled run succeeds and `/api/dashboard-truth` reports a fresh run.
3. If `velo-daily-ingestion` is still referenced anywhere, either restore it with the new keys or remove the reference (it was reported as REMOVED in issue #174).

### 3.5 GitHub

1. Repository → **Settings → Code security** → enable **Secret scanning** and **Push protection**. Public repositories get both free.
2. Enable **Dependabot alerts** and **Dependabot security updates**.
3. Keep the new `secret-scan` CI job required for merges to `main`.

### 3.6 Git history (after rotation, optional but recommended)

Rotation makes the old values worthless. If you also want them gone from history:

```bash
# install git-filter-repo, then from a fresh clone:
git filter-repo --replace-text <(cat <<'EOF'
<leaked-service-jwt>==>REDACTED
<leaked-pat>==>REDACTED
<leaked-racing-user>==>REDACTED
<leaked-racing-pass>==>REDACTED
EOF
)
git push --force --all
git push --force --tags
```

Caveats: force-pushing rewrites every commit hash, breaks open PRs and forks, and does not reach caches, forks, or clones that already exist. **Rotation is the fix; history rewriting is cleanup.** If you choose not to rewrite, record that decision here.

---

## 4. Verification checklist

- [ ] Old Supabase service-role key returns **401**.
- [ ] New Supabase key returns **200** and `/api/dashboard-truth` is healthy.
- [ ] Supabase PAT list contains no unknown tokens; audit log reviewed.
- [ ] Old Racing API pair returns **401**; new pair returns **200**.
- [ ] Railway `velo-results-sigma` redeployed and next run succeeds.
- [ ] GitHub secret scanning and push protection enabled.
- [ ] `secret-scan` CI job green on `main`.
- [ ] History-purge decision recorded (done / accepted risk).
- [ ] This incident file updated with the rotation date and the operator's initials.

---

## 5. Evidence

**Raw scan before remediation:** 3,996 matches — 3,922 `generic-api-key` (almost all feature names such as `jockey_sr_30d` in scraped JSONL/HTML), 70 `curl-auth-header` (documentation placeholders such as `YOUR_API_KEY`), 3 `jwt`, 1 `curl-auth-user` (the Racing API pair in `docs/QUICK_START.md`).

**After remediation:** `gitleaks dir . --config .gitleaks.toml` → `no leaks found`, 512,766,575 bytes scanned in 23.4 s.

**Skipped by policy:** files larger than 10 MB — four parquet training files (31–47 MB), `data/new_build/training/v3_velocity_candidates_train.parquet` (13 MB), and `data/rpdc_backfill/rpdc_tags_historical.jsonl` (11 MB). These are binary/large data artifacts; they are not scanned by CI either. If you want them covered, run a one-off scan with `--max-target-megabytes 0` on a machine with time and memory to spare.

**Live checks:** only HTTP status codes were read; no data was written and no response bodies were retained.

---

## 6. Timeline

| Date | Event |
|---|---|
| 2025-10-12 | Initial commit includes Racing API pair #3 (`2cYS…`) in the developer blueprint. |
| 2025-12-04 | Repository created public. |
| 2025-12-21 | Release-checklist evidence commits the live Supabase service-role JWT and PAT; Quick Start and Production Deployment guides commit Racing API pair #1. |
| 2026-03-10 | Archived Phase 2 guide commits the anon JWT. |
| 2026-05-20 | Repository-hygiene commit adds `scripts/audit/check_results.py` with Racing API pair #2 (`cHHx…`) — still live today. |
| 2026-12-01 22:55 | gitleaks scan; triage; live status checks. |
| 2026-12-01 23:00 | Working tree scrubbed; `.gitleaks.toml`, scan script and CI job added; scan returns 0. |
| **Pending** | Owner rotates Supabase service-role key and Racing API credentials; Railway redeployed; checklist above completed. |
