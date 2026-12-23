# RECOVERY AND AUDIT PLAYBOOK — how to find out what VELO has, and what to do about it

Status: living procedure, started 2026-12-23. **`docs/current/ONE_TRUTH.md` stays the only living truth file;** this is a method, not a second truth. Result of each step goes into `docs/current/DIARY.md`.

Mission (operator, 2026-12-23): find what is real, working and valuable in VELO ("the gold"), find what is dead or unsafe, and put the result in a form others can follow. Slow and complete beats fast. Nothing is deleted without evidence and an explicit decision. One pass, done properly.

## 0. Ground rules (they override speed)
1. Hard laws in `CLAUDE.md` apply: no live staking, frozen live weights, Racing API decommissioned, sigma format locked, one truth file.
2. Never move a bar to make a number look better (Learning Integrity: meet the bar, never move it).
3. No Supabase write, Telegram send, Railway change, deploy or model promotion without a named, explicit approval for that exact action.
4. **Archive, never delete.** A file leaves the tree only by moving to `archive/` in a reviewed PR; history keeps everything.
5. A claim needs evidence you can re-run: a query, a command and its output, a file path and line. "I checked" is not evidence.
6. Before any branch work: `git fetch`, compare `main` with `origin/main` both ways, and say so in the first report.

## 1. State at the start (2026-12-23, all re-runnable)
- 1,577 tracked Python files. LIVE (reachable from the 6 production entry points) 248; DOC_REFERENCED_MANUAL 85; TEST_ONLY 199; ARCHIVE/DOCS/RESEARCH 200; TESTS 261; **UNPLUGGED 584 (111,240 lines)**.
- Of the 584: 124 edited in the last 45 days, 23 in 46-180 days, 343 older, 94 untouched in 2026. Caution: bulk edits (e.g. one commit added logging in 270 places) inflate "recent".
- 49% of the live set is reachable only through `subprocess`/path-literal launches that a plain code graph cannot see.
- Production picks, graded on 2,727 races Sep-Dec 2026: ~25% winners, ~59% top-3, flat-stake ROI at SP about -6.6% (Sep -7.1, Oct +5.7, Nov -13.3, Dec -10.2). No proven betting edge at SP.
- Safety net: 48% of live files have no test; the suite is red on pristine `main` (67 failing, 1 collection error); 98 branches hold work not on `origin/main`.
- Railway: 2 services run stale branches (`velo-shadow-lab`, `ingestion-spine`); `velo-daily-ingestion` cannot start (its script is not on `main`); 6 services still hold unused Racing API credentials.

## 2. Tools, and the traps already found
- **Index:** `GITNEXUS_LBUG_BUFFER_POOL_SIZE=2147483648 npx -y gitnexus@1.6.11 analyze --force`. Pinned in `.mcp.json` and the reindex hook. Why: 1.6.12 pins engine 0.18.3 whose full-text/vector extensions the vendor no longer hosts (HTTP 404); the default 458 MiB buffer pool ran out during load and silently dropped ~85% of the Python files from the graph.
- **Ledger:** `python3 scripts/audit/gitnexus_reachability_audit.py reports/gitnexus_audit_<date>.md reports/recovery_audit/file_ledger_<date>.csv` (run from the repo root, index current). Production roots are hard-coded at the top of the script: re-read them from Railway (`get-service-config`) each time.
- **Trap:** the Node CLI cuts stdout at 64 KB when piped. Redirect to a file; never parse a pipe.
- **Trap:** never `git stash` here. The repo has 17 old stashes of the operator's, shared by every worktree; a no-op stash followed by `pop` applies one of theirs.
- **Trap:** filenames inside comments, docstrings and error strings are not launches. The harness reads string literals via `ast` and ignores comments.
- **Trap:** the global `gitnexus` CLI must match the index version, or queries return empty/UNKNOWN with no error.

## 3. Phases (each ends with a DIARY entry and a decision list)
**P0 Baseline (done 2026-12-23).** Index rebuilt, harness and ledger committed, production map read from Railway.
**P1 Production truth.** For every Railway service: branch, start command, schedule, env-var names, last deploy, whether the code exists on `main`. Output: keep / repoint to `main` / retire. (Needs approval to change anything.)
**P2 Live path review (248 files).** Per file: tests that reach it, gates it enforces, flags that bypass a gate, Telegram/Supabase writes, Racing API reads. Fix or record each. Start from the entry points, not the folders.
**P3 Gold hunt (584 unplugged + 199 test-only).** Order: the 58 "gold candidates" (not live, >=120 lines, >=3 commits in 2026, tests or runbook mention), then the 124 recently edited, then the rest by area. Per file give one verdict with its evidence:
- **WIRE-IN**: valuable, working, not connected. Evidence: runs clean, tests pass or can be written, produces a documented output. Needs an owner entry point.
- **MANUAL-TOOL**: valid operator tool. Action: add to the runbook.
- **ARCHIVE**: superseded or experiment finished. Evidence: newer replacement named, or no output ever consumed.
- **DELETE-CANDIDATE**: corrupt or empty (e.g. NUL-padded or truncated files), with no reference anywhere.
**P4 Signal ledger.** Every "edge" claimed in notes and memory (MDS signal, ensemble surgery ROI, shadow Model C top-decile ROI, place/EW economics, soft-label challenger, rich-context challenger, RPDC tags) gets one row: claim, the file(s) that compute it, the data it needs, a re-run command, the measured result today, and whether it is wired. Unverified claims are marked unverified. This is where real gold is separated from stories.
**P5 Branch triage (98).** Per branch: commits ahead, files touched, overlap with `main`, verdict (merge / cherry-pick / archive tag / delete).
**P6 Learning-data integrity.** The 6,420 events eligible only through a deleted check (DIARY E-19): rebuild under the strict checks, with an approved write.
**P7 Standing procedure.** What runs on a schedule so this never drifts: index freshness (hook), weekly ledger run, racing-day preflight, PR-the-same-day rule, registry of entry points.
**P8 Quarantine PR.** One reviewed PR that moves ARCHIVE verdicts to `archive/` and updates the runbooks.

## 4. Evidence format (copy into the DIARY)
`path | class | verdict | evidence (command + result) | owner | next action`

## 5. Lessons from 2026-12-23 (so they are not repeated)
1. Local `main` had diverged from `origin/main` (11 local-only commits, 6 upstream). Work was branched off the stale tip without comparing. **Compare first, say it first.**
2. A search snippet was taken for fact ("UK racing is on today"). **Verify against the live source, with more than one source.**
3. A no-racing day looked like an outage. **Design for the empty day; fail closed only on proof.**
4. A scheduled run carried a gate bypass whose own message claimed an 80% floor while the code gave zero. **Read what a flag does, not what its comment says.**
5. A deleted completeness check made 6,420 learning events look eligible. **Count what depends on a check before touching it.**
6. Tooling failed silently (piped output cut at 64 KB; a memory pool dropping data; a version mismatch returning empty). **Treat an empty result as "unknown", and prove the tool on a known case first.**
7. Auto-generated "reachability" first overstated problems (comment text counted as launches). **Spot-check every alarming number against the source lines.**
8. Tools existed but were never switched on (GitNexus unapproved; the reindex hook documented but absent). **A documented procedure must have a test that proves it runs.**

## 6. Resume protocol for any session
1. Start Claude in the repo root (the GitNexus approval is per project). `/mcp` must list `gitnexus`.
2. `git fetch`; compare with `origin/main`; read the top DIARY entry and this file.
3. Refresh the index and ledger (section 2). Diff the ledger against the previous one.
4. Work the next phase; record every verdict in `reports/recovery_audit/` and the DIARY.
