# PHOENIX MASTER REGISTER

> **Clean-room publication note (2026-12-02):** this branch is a single clean-room
> snapshot on top of `7dc59d4`. The development commits `e283389`, `e59b85de`,
> `7691b767`, `8e556557` and `884c246c` are not part of this published history; they
> remain in the development bundle. References to "this commit" below mean the
> clean-room commit. No live credential was rotated, printed or added by this branch;
> external credential configuration is unchanged.

**Status:** ACTIVE — this is the single canonical engineering register for Operation Phoenix.
**Owner:** Steven Ospina (production actions) / Manus (GitHub engineering).
**Created:** 2026-12-01 (UTC).
**Repository:** `elpresidentepiff/velo-oracle-prime`.
**Canonical rule:** if a fact is not in this register, it is not a Phoenix fact. Do not create a competing register; update this file.

---

## 1. Baseline truth

| Fact | Value | Evidence |
|---|---|---|
| Remote `main` at audit start | `7dc59d409aa51b8d6ce274c0626af67fd44c116c` | `git ls-remote origin refs/heads/main` |
| Recovered trust branch | `trust/security-gate-eod` | local branch |
| Recovered trust commit | `e283389` — `trust: scrub leaked credentials, lock the build, add secret scan and green gate, label EOD runs` | `git show --stat e283389` |
| Recovered change size | 36 files, +882 / −60 | `git show --stat e283389` |
| Full history | 1,377 commits (repository unshallowed 2026-12-01) | `git rev-list --count HEAD` |
| Remote branches | 68 | `git ls-remote --heads origin` |
| Open pull requests | 29 | GitHub API, 2026-12-01 |
| Open issues | 56 | GitHub API, 2026-12-01 |
| Test suite | 2,897 collected; 2,786 passed; 67 failed; 44 skipped; 0 errors | `/tmp/pytest_phoenix_final.log`, `/tmp/phoenix_junit_final.xml` (HEAD `018503ee`) |
| Trust gate | 244 passed; 8 skipped | `scripts/quality/run_gate.sh` |
| Locked runtime | Python 3.12; 93-package `requirements.lock` | fresh-venv reproduction, `/home/ubuntu/lockcheck_gate.log` |
| Working-tree secret scan | 0 findings across 513 MB | gitleaks 8.30.1, `.gitleaks.toml` |
| Credential exposures found | 8 real credentials in 12 files | `security/SECURITY_INCIDENT_2026-12-01.md` |
| Credentials still live at audit | Supabase `service_role` JWT (`ltbsxbvfsxtnharjvqcm`, exp 2035-11-19); Racing API pair `cHHx…` / `D2Zl…` | live HTTP checks 2026-12-01 22:57 UTC |
| Latest scored day | 39 races, 392 runners, 39 verdicts | dashboard truth |
| Latest EOD | 0 runners | dashboard truth / `run_results_sigma.py` |

**Rule:** repository evidence is not production verification. Production status is only confirmed by a live Railway/Supabase check performed by the owner.

---

## 2. Phase status

| Phase | Scope | Status | Evidence / blocker |
|---|---|---|---|
| 0 | Recover one truth, audit branches/PRs/issues/archives, create this register | **IN PROGRESS** | Register created; branch/PR/issue audit captured; PR triage and duplicate disposition still open |
| 1 | Security containment | **IN PROGRESS** | Tree scrub, `.gitleaks.toml`, CI secret scan, incident report, rotation checklist done in `e283389`; pre-commit, fake-secret regression, history scan, consumer inventory, RLS review, anon-verification runbook added in this work; **actual rotation is owner-side and therefore Phase 1 is not complete** |
| 2 | One reliable production pipeline | IN PROGRESS | Empty-run guard added (PHX-035); commit SHA already written on run open (PHX-020). #174/#172 need Railway owner access; #76 needs reproduction |
| 3 | Trustworthy data | NOT STARTED | Needs #179, #189; data migrations owner-side |
| 4 | Build/tests/repo consolidation | PARTIAL | Lock + gate + test baseline recovered (2,786 passed / 67 failed / 44 skipped; gate 244/8); 70 failures triaged into categories, 3 VFU threshold tests passed this run with no new failures; quarantine owner/reason/exit conditions still to be formalised |
| 5 | Model/feature audit | NOT STARTED | Model registry and stacker reproduction pending |
| 6 | Evidence/learning architecture | NOT STARTED | Immutable prediction ledger and verdict contract pending |
| 7 | Fundamental Pricing #239–#245 | NOT STARTED | Start with #240/#242, shadow-only |
| 8 | Command centre truth | NOT STARTED | Depends on Phases 2–7 |
| 9 | Locked-box forward validation | NOT STARTED | User proposal: 30 consecutive racing dates, ≥300 settled selections; not proof of profitability |

---

## 3. Workstream register

Statuses: `DONE` (implemented and tested), `IN PROGRESS`, `BLOCKED` (named blocker), `OWNER` (production action outside GitHub), `PARKED`.

| ID | Item | Issue | Dependency | Status | Location | SHA | Test / evidence | Blocker |
|---|---|---|---|---|---|---|---|---|
| PHX-000 | Recover trust commit | — | — | DONE | `trust/security-gate-eod` | `e283389` | 36 files; 2,765 passed / 70 failed / 44 skipped; gate 227/8 | Not pushed: GitHub connector unavailable |
| PHX-001 | Scrub 8 credentials from 12 files | — | — | DONE | `security/SECURITY_INCIDENT_2026-12-01.md` | `e283389` | tree scan 0 findings | Values were public for 195–415 days |
| PHX-002 | gitleaks policy + CI secret-scan job | — | PHX-001 | DONE | `.gitleaks.toml`, `scripts/security/scan_secrets.sh`, `.github/workflows/ci.yml` | `e283389` | CI job blocks on findings | — |
| PHX-003 | Pre-commit secret scan | — | PHX-002 | DONE | `.pre-commit-config.yaml`, `scripts/security/scan_secrets.sh --staged` | this commit | hook definition + manual staged scan | Contributors must run `pre-commit install` |
| PHX-004 | Fake-secret regression test | — | PHX-002 | DONE | `tests/security/test_secret_scan_regression.py` | this commit | blocks if scanner misses a synthetic `sbp_` token | gitleaks binary must be available in CI |
| PHX-005 | Full-history scan without publishing values | — | PHX-001 | DONE | `security/FULL_HISTORY_SCAN_2026-12-01.md` | this commit | 1,377 commits / 1.70 GB patch stream; 13,846 raw findings; sanitized counts only | gitleaks `git` mode returned 0 commits on this build; `stdin` workaround documented |
| PHX-006 | Credential consumer inventory | — | PHX-001 | DONE | `security/CREDENTIAL_CONSUMER_INVENTORY.md` | this commit | exact env-var counts by directory | — |
| PHX-007 | Rotate live Supabase `service_role` key | — | PHX-006 | OWNER | `security/ROTATION_CHECKLIST.md` | — | owner verifies old key 401 / new key 200; Railway redeploy | Owner-side Supabase/Railway access |
| PHX-008 | Rotate live Racing API pair | — | PHX-006 | OWNER | `security/ROTATION_CHECKLIST.md` | — | owner verifies old pair 401 / new pair 200 | Owner-side provider access |
| PHX-009 | Historical-access investigation | — | PHX-007/008 | OWNER | `security/HISTORICAL_ACCESS_INVESTIGATION.md` | this commit | Supabase/Railway/GitHub audit-log queries and evidence table | Owner-side logs |
| PHX-010 | History purge after revocation | — | PHX-007/008 | OWNER | `security/HISTORY_PURGE_RUNBOOK.md` | this commit | backup, `git filter-repo`, force-push coordination, verification | Must not run before rotation |
| PHX-011 | RLS review | — | — | DONE | `security/RLS_REVIEW_2026-12-01.md` | this commit | 64 tables created; 30 RLS-enabled; 34 without RLS; 12 RLS-enabled without policies | Production RLS state must be verified by owner |
| PHX-012 | Anon-access verification | — | PHX-011 | OWNER | `scripts/security/verify_supabase_anon_access.py` | this commit | owner runs with `SUPABASE_URL` + `SUPABASE_ANON_KEY`; no row data printed | Anon key not in sandbox |
| PHX-013 | Static RLS ratchet test | — | PHX-011 | DONE | `tests/security/test_rls_static.py`, `security/RLS_BASELINE.txt` | this commit | fails on new unprotected `public` table | Baseline gaps are documented, not approved |
| PHX-014 | Retired Racing API import gate | #219 | — | DONE | `scripts/security/check_retired_dependencies.sh` | this commit | fails on new production import of `racing_client`/`racing_api` | Existing guard shims intentionally allowed |
| PHX-033 | Remove remaining production Racing API call sites | #219 | PHX-014 | DONE | `src/cli.py`, `src/data/data_pipeline.py`, `workers/mutation_monitor.py`, `scripts/ops/run_results_sigma.py` | this commit | `tests/security/test_retired_racing_api.py`, `tests/test_racing_api_live_path_seal.py`; gate 227 passed / 8 skipped; retired dependency gate OK | EOD `--source api` fallback removed; non-cache source now fails closed with `RETIRED_RESULTS_SOURCE` |
| PHX-034 | Audit remaining direct Racing API HTTP consumers | #219 | PHX-033 | NOT STARTED | `app/data/racing_api_client.py`, `app/services/v17_feature_extractor.py`, `workers/ingestion_scheduler.py`, `workers/velo_vox/agent_loop.py`, `scripts/ops/run_international_sigma.py`, `src/agents/velo_scout.py` | — | No test yet | Import gate only blocks production imports; direct `requests`/env-var usage still present. Do not remove `RACING_API_*` secrets until each consumer is migrated or proven inactive |
| PHX-035 | EOD cannot PASS on zero races/results | — | PHX-015 | DONE (code) | `scripts/ops/rp_cloud_eod.py` (`_verify_pipeline_run`) | this commit | `tests/test_rp_cloud_eod.py`: PASS with 0 races, 0 results, or missing counts raises `empty run`; non-zero PASS accepted; gate 232/8 | Railway deploy pending; production run still must be observed by owner |
| PHX-036 | Test suite writes tracked data/log artifacts | — | — | NOT STARTED | `data/reports/`, `logs/`, `data/new_build/reports/` | — | full suite at `44087b7c` dirtied 30+ tracked files; all restored, none committed | Isolate test output with tmp paths or ignore generated artifacts; never commit them as test evidence |
| PHX-015 | EOD run-type fix | — | — | DONE (code) | `scripts/ops/run_results_sigma.py`, `scripts/ops/run_full_raceday_eod.py` | `e283389` | contract tests; Railway deploy pending | Owner deploy |
| PHX-016 | Remove duplicate 21:00 GitHub schedule | #213 | — | DONE (code) | `.github/workflows/score-daily.yml` | `e283389` | manual-only schedule | Railway cron still owns 21:00 |
| PHX-017 | 70-failure triage | — | — | IN PROGRESS | `/home/ubuntu/pytest_after_all.log` | `e283389` | 27 model artifact/quarantine; 14 validation endpoint/P0 503; 8 missing doctrine docs; 8 New Build fixtures; 5 VFU thresholds; 8 misc | Quarantine owner/exit conditions; P0 endpoints |
| PHX-018 | Quarantine manifest with owner/reason/issue/exit/CI visibility | — | PHX-017 | IN PROGRESS | `docs/engineering/VELO_QUARANTINE_PLAN_V1.md` | — | must not hide failures | Need named owner per item |
| PHX-019 | Pipeline status endpoint | — | PHX-015 | DONE (code) | `scripts/ops/pipeline_status.py` | this commit | `tests/test_pipeline_status.py`: 9 passed; reports scoring + Sigma status/run ID/commit/races/results, flags `SIGMA_FALSE_PASS_EMPTY_RUN`, zero runners, commit mismatch, stalled runs; exit 0/2/3; gate 244/8 | Read-only CLI/JSON artifact; exposing it as an HTTP service still needs Railway |
| PHX-020 | Deployed commit SHA in every pipeline record | — | — | DONE (code) | `scripts/ops/run_results_sigma.py` (`_open_sigma_run`) | this commit | `tests/test_sigma_pipeline_run_contract.py` proves `commit_sha` is sent on open; unknown SHA is `null`, never guessed | Production column/values still owner-verified |
| PHX-021 | #174 Railway service map and Sigma evidence repair | #174 | PHX-019 | OWNER | `docs/current/PHOENIX_RAILWAY_HANDOVER.md` (to create) | — | owner handover required | No Railway access |
| PHX-022 | #172 failed cron/source-policy/alert verification | #172 | PHX-021 | OWNER | — | — | owner evidence | No Railway access |
| PHX-023 | #76 GX workflow exit 5 | #76 | — | DONE (code) | `.github/workflows/gx-validate.yml`, `tests/test_gx_workflow_contract.py` | this commit | GX 1.25.0 pinned; 7/7 `tests/test_gx_validation.py` pass locally on Python 3.12; contract test blocks `continue-on-error`, exit-5 pass and `set +e`; gate 235/8 | CI run not observed (no push); workflow now fails honestly if GX is missing |
| PHX-024 | #179 1 Nov reconciliation (36 vs 38) | #179 | PHX-020 | NOT STARTED | — | — | immutable identities, no fuzzy names | Data access |
| PHX-025 | #189 US race-date collision containment | #189 | — | PARKED (US scope) | — | — | UK/IE first; do not serve US | User parked US expansion |
| PHX-026 | Canonical model registry | — | PHX-017 | NOT STARTED | — | — | classify production/shadow/experimental/blocked/dormant/retired | — |
| PHX-027 | Stacker reproduction (−0.023 vs market 1.091) | — | PHX-026 | NOT STARTED | — | — | reproduce before any blend change | No live weight change |
| PHX-028 | Immutable proof-of-prediction ledger | — | PHX-019 | NOT STARTED | — | — | append-only, pre-off timestamp, artifact hash, commit SHA | Schema design |
| PHX-029 | Verdict contract | — | PHX-028 | NOT STARTED | — | — | typed verdict, no fuzzy identity | — |
| PHX-030 | Fundamental Pricing #240/#242 first | #240, #242 | PHX-028 | NOT STARTED | — | — | shadow-only; no Prime weight change | — |
| PHX-031 | Fundamental Pricing #243 → #241 → #245 → #244 → #239 | #239–#245 | PHX-030 | NOT STARTED | — | — | dependency order enforced | — |
| PHX-032 | Locked-box forward validation | — | PHX-028 | NOT STARTED | — | — | 30 dates / ≥300 settled selections; freeze versions/hashes | User proposal, not proof |

---

## 4. Open pull request triage (29 open)

### 4.1 Disposition summary

| Group | PRs | Disposition |
|---|---|---|
| Dependabot | #164, #162, #161, #160, #159, #158, #157, #156 (8) | Keep separate; batch-review after Phase 1; do not mix with security PR |
| Duplicate learning settlement | #216, #183 (2) | Keep one; close the superseded branch after diff review |
| Superseded by trust work | #213 (1) | Close after `e283389` merges: duplicate 21:00 GitHub schedule already removed |
| Overlaps trust work | #219 (1) | Compare static Racing API import scan with `scripts/security/check_retired_dependencies.sh`; keep the stronger gate |
| Dashboard/denominator | #218, #184 (2) | Separate product-truth fixes; not Phase 1 blockers |
| Rich Context | #186, #185, #184 (3) | Shadow-only; Phase 5 audit |
| World | #200 (1) | US/World scope parked; keep open, do not merge |
| Champion Intent | #201 (1, draft) | Phase 5 model audit |
| Fundamental Pricing | #246 (1, draft) | Phase 7; depends on #240 |
| Narrative/Journey | #238, #235 (2) | Phase 5/7 evidence review |
| Prices/FormFav | #198, #191 (2) | Phase 2/3 data trust |
| Risk/learning/CI fixes | #221, #220, #217 (3) | Review after Phase 1; #217 overlaps lint gate |
| Evo² | #168 (1, draft) | Research lane; Phase 5 |
| Audit | #201 (counted above) | — |

**Rule:** do not merge a PR just to reduce the count. Each PR needs a test result and a production-impact statement.

### 4.2 PRs that touch the Phase 1 security perimeter

| PR | Branch | Why it matters | Action |
|---|---|---|---|
| #213 | `fix/remove-duplicate-sigma-schedule` | Removes the second 21:00 owner; trust commit already does this | Verify diff; close as superseded |
| #219 | `fix/risk-02-racing-api-import-scan` | Static Racing API import scan | Compare with PHX-014; keep one blocking gate |
| #217 | `fix/bug-02-ruff-gate` | Makes ruff a test gate | Keep separate; could expose existing lint debt |
| #216 / #183 | learning settlement branches | Duplicate governed settlement work | Diff both; keep one |
| #221 | `fix/risk-01-price-unavailable` | Prevents placeholder-price losses from poisoning learning | Phase 3 data trust |

---

## 5. Branch audit summary (68 remote branches)

| Prefix | Count | Meaning | Action |
|---|---:|---|---|
| `fix/` | 28 | Bug/CI fixes, many stale | Triage by PR linkage; close merged/superseded |
| `feat/` | 15 | Feature lanes | Phase 5/7 review |
| `dependabot/` | 8 | Dependency bumps | Batch review |
| `claude/` | 3 | Agent experiments | Archive or close if no PR |
| `research/` | 2 | Evo²/research | Park until Phase 5 |
| `ops/` | 2 | Operational branches | Check against Railway handover |
| `feature/` | 2 | Feature lanes | Review |
| `main` | 1 | Canonical | Protected |
| other (`audit/`, `chore/`, `ci/`, `codex/`, `docs/`, `merge/`, `phase1-coverage-contract`) | 7 | Mixed | Triage individually |

**Branches overlapping this work:**

- `fix/remove-duplicate-sigma-schedule` — superseded by PHX-016.
- `fix/risk-02-racing-api-import-scan` — overlaps PHX-014.
- `fix/bug-01-sr-denominator` — separate; do not fold into security PR.
- `fix/bug-02-ruff-gate` — separate; may expose lint debt.
- `fix/learning-settlement-rebase` and `merge/phase1-source-seal-20261107` — duplicate; keep one.
- `trust/security-gate-eod` — this recovery branch; not yet pushed.

---

## 6. Archived / quarantined modules

| Path | State | Impact | Action |
|---|---|---|---|
| `quarantine/app/ml/model_ops/loader.py` | Present in quarantine; `app/ml/model_ops/loader.py` absent | 27 model tests fail with artifact/loader errors | Phase 4/5: decide restore or formal quarantine with owner, reason, issue, exit condition, CI visibility |
| `archive/dead_scripts/ingest_rp_stats.py` | Archived Racing API-era script | Not runtime; contains retired source references | Do not reintroduce; scan gate PHX-014 |
| `src/agents/README_QUARANTINED.md` | Quarantine note | Agent code path unclear | Phase 5 audit |
| `docs/archive/COLD_STORAGE_AND_JUNK_QUARANTINE_PLAN.md` | Plan only | No runtime effect | Reference for Phase 4 |

---

## 7. Security evidence register

| Evidence | Location | Value-free? | Status |
|---|---|---|---|
| Incident report | `security/SECURITY_INCIDENT_2026-12-01.md` | Yes (redacted prefixes) | Committed in `e283389` |
| Rotation checklist | `security/ROTATION_CHECKLIST.md` | Yes | Committed in `e283389` |
| Secret scan policy | `.gitleaks.toml` | Yes | Committed in `e283389` |
| Tree scan script | `scripts/security/scan_secrets.sh` | Yes | Extended in this commit |
| Full-history summary | `security/FULL_HISTORY_SCAN_2026-12-01.md` | Yes (counts only) | This commit |
| Consumer inventory | `security/CREDENTIAL_CONSUMER_INVENTORY.md` | Yes | This commit |
| RLS review | `security/RLS_REVIEW_2026-12-01.md` | Yes | This commit |
| Owner handover | `security/OWNER_HANDOVER_SECURITY.md` | Yes | This commit |
| Raw scan reports | **not in repo** | Must never be committed | Deleted from sandbox after sanitization |

**Hard rule:** raw gitleaks JSON can contain unredacted `Match` values for the Racing API rule. Never commit it, attach it, paste it, or print it. Only sanitized counts leave the scanner.

---

## 8. Dependency-ordered next actions

1. **Owner:** rotate the live Supabase `service_role` key and Racing API pair; redeploy Railway; verify old credentials return 401. Until this happens Phase 1 is not complete.
2. **Owner:** run `scripts/security/verify_supabase_anon_access.py` with the anon key; attach the sanitized JSON result (no row data) to the issue.
3. **GitHub:** merge the trust branch after review; then close #213 as superseded and reconcile #219 with PHX-014.
4. **GitHub:** Phase 2 — pipeline status endpoint, zero-runner EOD cannot PASS, commit SHA in every record.
5. **Owner:** Railway handover for #174 and #172; #76 is GitHub-reproducible.
6. **GitHub:** Phase 4 — formal quarantine manifest; reduce 70 failures only by fixing or documented quarantine, never by deleting tests.
7. **GitHub:** Phase 5 — model registry and stacker reproduction; no Prime weight change.
8. **GitHub:** Phase 7 — #240/#242 first; shadow-only.
9. **Owner:** Phase 9 locked-box run after Phases 2–8 are stable.

---

## 9. Change log

| Date | Change | Commit |
|---|---|---|
| 2026-12-02 | Full suite dirtied 30+ tracked report/log files (PHX-036); all restored, none committed | this commit |
| 2026-12-02 | Phase 2 status object: scoring + Sigma run truth, empty-run/zero-runner/commit-mismatch/stall flags, exit codes; 9 tests; gate 244/8; full suite 2,897 collected / 2,786 passed / 67 failed / 44 skipped / 0 errors (3 VFU threshold tests passed vs baseline, no new failures) | this commit |
| 2026-12-02 | #76 fixed code-side: GX workflow blocking, GX 1.25.0 pinned, exit-5/continue-on-error removed, contract test added; GX suite 7/7 locally; gate 235/8 | this commit |
| 2026-12-02 | Phase 2 empty-run guard: `rp_cloud_eod._verify_pipeline_run` rejects PASS with 0 races/results; PHX-020 commit SHA marked code-complete; gate 232/8 | this commit |
| 2026-12-01 | Phase 1 security tests and retired Racing API call-site removal; full suite 2,765 passed / 70 failed / 44 skipped; gate 227/8 | this commit |
| 2026-12-01 | EOD `--source api` fallback removed; non-cache source fails closed with `RETIRED_RESULTS_SOURCE`; live-path seal test added; PHX-034 opened for remaining direct consumers | this commit |
| 2026-12-01 | Register created; Phase 0 audit captured; Phase 1 pre-commit/regression/history/RLS/consumer/handover added | this commit |
| 2026-12-01 | Recovered trust work: scrub, lock, gate, EOD labels | `e283389` |
