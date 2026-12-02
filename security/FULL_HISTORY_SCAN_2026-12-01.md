# Full-history secret scan — 2026-12-01

**Repository:** `elpresidentepiff/velo-oracle-prime`
**Scanner:** gitleaks 8.30.1, policy `.gitleaks.toml`
**Scope:** all refs, 1,377 commits, 1.70 GB patch stream (repository unshallowed for this scan)
**Result:** 13,846 raw findings; 0 credential values retained in this document.

---

## 1. Why this scan used `stdin`

`gitleaks git` returned `0 commits scanned` on this build, both on the full repository and on a minimal one-commit test repository. `gitleaks dir` and `gitleaks stdin` worked. The full history was therefore scanned as a patch stream:

```bash
git log -p -U0 --all --no-color \
  | gitleaks stdin --config .gitleaks.toml --redact \
      --report-format json --report-path "$TMP_REPORT" --exit-code 0
```

The raw JSON report was parsed for counts only and deleted immediately. It was never committed, attached, or pasted.

**Warning:** gitleaks `--redact` redacts the `Secret` field but does not reliably redact the `Match` field for composite rules (notably the Racing API Basic Auth rule). Raw reports are therefore treated as secret material.

---

## 2. Findings by rule

| Rule | Findings | Interpretation |
|---|---:|---|
| `generic-api-key` | 13,766 | Mostly historical data, fixtures, docs and placeholder values. Not triaged line-by-line; must not be treated as 13,766 real credentials. |
| `jwt` | 38 | Supabase anon/service-role JWTs across history, including the live service-role token. |
| `supabase-personal-access-token` | 20 | Supabase PAT appearances across history. The audited PAT returned 401 on 2026-12-01 and is treated as revoked/expired, but must be explicitly revoked. |
| `racing-api-basic-auth` | 18 | Racing API Basic Auth pairs across history. Includes the live `cHHx…` / `D2Zl…` pair. |
| `curl-auth-user` | 4 | Basic Auth credentials in historical command examples. |

**Meaningful credential families:** Supabase PAT, Supabase JWT (anon and service-role), Racing API Basic Auth. This is consistent with the tree audit: 8 real credentials in 12 files.

---

## 3. Exposure timeline (from the incident report)

| Date | Event |
|---|---|
| 2025-10-12 | Initial commit includes Racing API pair #3 in the developer blueprint. |
| 2025-12-04 | Repository becomes public. |
| 2025-12-21 | Release-checklist evidence commits the live Supabase service-role JWT and PAT; Quick Start and Production Deployment guides commit Racing API pair #1. |
| 2026-03-10 | Archived Phase 2 guide commits the anon JWT (public by design, removed from docs). |
| 2026-05-20 | Repository-hygiene commit adds `scripts/audit/check_results.py` with Racing API pair #2 — still live at audit time. |
| 2026-12-01 | Tree scrub; tree scan returns 0 findings; live checks confirm two live credentials. |
| **Pending** | Owner rotates the live Supabase service-role key and Racing API pair; Railway redeploys; history purge after revocation. |

Days public at audit: 195–415 days depending on the credential.

---

## 4. Limitations

- The `stdin` scan counts every appearance in every commit, so one credential can produce multiple findings. Counts are not unique credentials.
- `stdin` mode does not reliably attribute each finding to a commit or file. The incident report's dates come from targeted `git log` review of the 12 affected files.
- `generic-api-key` is noisy. It is retained in the count for completeness, not as a claim of 13,766 live secrets.
- The scan proves history contains credential material. It does not prove whether anyone accessed it. That is the historical-access investigation (owner-side logs).

---

## 5. Current tree status

`scripts/security/scan_secrets.sh` scans the working tree with the same policy and returns **0 findings**. CI runs the same scan on every pull request and push to `main`.

---

## 6. Required follow-up

1. Owner rotates the two live credentials; see `security/ROTATION_CHECKLIST.md`.
2. Owner checks Supabase, Railway and GitHub audit logs; see `security/HISTORICAL_ACCESS_INVESTIGATION.md`.
3. Only after rotation and owner approval, run the history-purge procedure in `security/HISTORY_PURGE_RUNBOOK.md`.
4. Do not publish the raw report or any `Match` value.
