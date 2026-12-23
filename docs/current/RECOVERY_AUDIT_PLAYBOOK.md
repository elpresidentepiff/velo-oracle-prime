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
- 1,577 tracked Python files. LIVE (reachable from the 6 production entry points) **227** (first count said 248: 21 were false, see lessons 12 and 14); DOC_REFERENCED_MANUAL 95; TEST_ONLY 200; ARCHIVE/QUARANTINE/DOCS/RESEARCH 206; TESTS 261; **UNPLUGGED 588 (111724 lines)**.
- Of the 588: 125 have ANY commit in the last 45 days, but that is mostly bulk-edit noise (one commit added logging in 270 places). Counting only focused commits (at most 20 files): 235 have at least one, **18 have three or more**, 353 have none this year.
- 45% of the live set is reachable only through `subprocess`/path-literal launches that a plain code graph cannot see.
- Production picks, graded on 2,727 races Sep-Dec 2026: ~25% winners, ~59% top-3, flat-stake ROI about -6.6% **at the price stored when the pick was frozen (NOT starting price)**, and about -19% at official SP (Bible section 6); the market favourite wins 34% against VELO's 23-25%. No betting edge shown.
- Safety net: 44% of live files (101 of 227) have no test mentioning them; the suite is red on pristine `main` (67 failing, 1 collection error); 98 branches hold work not on `origin/main`.
- Railway: 2 services run stale branches (`velo-shadow-lab`, `ingestion-spine`); `velo-daily-ingestion` cannot start (its script is not on `main`); 6 services still hold unused Racing API credentials.

## 2. Tools, and the traps already found
- **Index:** `GITNEXUS_LBUG_BUFFER_POOL_SIZE=2147483648 npx -y gitnexus@1.6.11 analyze --force`. Pinned in `.mcp.json` and the reindex hook. Why: 1.6.12 pins engine 0.18.3 whose full-text/vector extensions the vendor no longer hosts (HTTP 404); the default 458 MiB buffer pool ran out during load and silently dropped ~85% of the Python files from the graph.
- **Ledger:** `python3 scripts/audit/gitnexus_reachability_audit.py reports/gitnexus_audit_<date>.md reports/recovery_audit/file_ledger_<date>.csv` (run from the repo root, index current). Production roots are hard-coded at the top of the script: re-read them from Railway (`get-service-config`) each time. How to run, read and change the script: section 7.
- **Trap:** the Node CLI cuts stdout at 64 KB when piped. Redirect to a file; never parse a pipe.
- **Trap:** never `git stash` here. The repo has 17 old stashes of the operator's, shared by every worktree; a no-op stash followed by `pop` applies one of theirs.
- **Trap:** filenames inside comments, docstrings and error strings are not launches. The harness reads string literals via `ast` and ignores comments.
- **Trap:** the global `gitnexus` CLI must match the index version, or queries return empty/UNKNOWN with no error.

## 3. Phases (each ends with a DIARY entry and a decision list)
**P0 Baseline (done 2026-12-23).** Index rebuilt, harness and ledger committed, production map read from Railway.
**P1 Production truth (done 2026-12-23; the table and the security findings are held in the git-ignored `.claude/private/` because this repo is PUBLIC: see DIARY E-26/E-27).** For every Railway service: branch, start command, schedule, env-var names, last deploy, whether the code exists on `main`. Output: keep / repoint to `main` / retire. (Needs approval to change anything.)
**P2 Live path review (248 files).** Per file: tests that reach it, gates it enforces, flags that bypass a gate, Telegram/Supabase writes, Racing API reads. Fix or record each. Start from the entry points, not the folders.
**P3 Gold hunt (584 unplugged + 199 test-only).** Order: the queue in `reports/recovery_audit/p3_queue_<date>.csv` (73 files: not live, >=120 lines, at least 2 FOCUSED commits; it replaces the earlier "58", which counted bulk commits and by construction excluded unplugged files), then the other unplugged files with any focused commit (235 in all), then the rest by area. Fill the `verdict`, `evidence`, `owner`, `next_action` columns in the CSV as you go. Per file give one verdict with its evidence:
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
9. A tool others must trust has to explain itself and prove itself. The audit script was refactored into documented functions only after a byte-for-byte comparison of old and new output (the ledgers were identical), and its tests were mutation-checked: one test passed for the wrong reason (the file name it used was too short for the rule to see) until a deliberate break exposed it. **Prove a refactor changes nothing; try to break your own tests.**
10. Postgres row estimates lied: `pg_stat_user_tables.n_live_tup` said the `intelligence` schema was empty (it holds ~1.2M rows) and that 197 public tables were empty (124 hold data; 73 are truly empty). **Never decide "unused" from an estimate: `count(*)` each table, in batches (one big query times out).**
11. A "which code writes this table" analysis that only recognised `.table("x").insert()` reported "no writer" for tables live code plainly writes, because much of the code writes through REST helpers. **Test every analysis against known positives before believing its negatives; here, mentions of the table name in string literals matched every known live table.**
12. A safety blocklist made 13 dead files look live. `app/core/safety_guards.py` lists quarantined betting agents by path; the audit read the list as a launch, and everything those agents import (Betfair client, playbook orchestrators, `app/vetp`, `execution_risk`) became "live". Error messages naming a script did the same for 6 more. **A mention is not a use. When a result is surprising, trace the chain from a root (BFS with parents) and read the edge that carries it.** The fix counts a bare file name only in a launch-shaped string literal; 19 files were demoted and each was checked by hand.
13. Security detail does not belong in a public repo. The first push of the P1 findings was blocked, correctly: the repository is public. Check visibility before writing findings down, keep exploitable detail in git-ignored files (`.claude/private/`), and put only a neutral pointer in the DIARY.
14. A graph edge is not proof an import works. GitNexus resolves imports by NAME, so live `from app.services.model_manager import ...` was linked to a copy under `quarantine/` and the module became the biggest "live" hub, while on the deployed commit the real path does not exist. **Check that a path exists, not just that the graph has an edge.** The audit now never counts `quarantine/` as live and lists unresolvable imports in live code (report section H).
15. I rated a security finding "verified link by link" without checking its last link: that the entry point could actually reach the flawed code. It could not (the flawed file is imported by nothing), and the severity had to be revised down in private. **Before rating severity, prove reachability from the entry point to the flaw; the audit's own import graph answers it in one query. A chain is only as verified as its least-checked link.**
16. Three records of the same picks gave ROI of -7.8%, -18.5% and -19.1%, and I had published the first as "at SP". It was the price stored when the pick was frozen. **Reconcile two independent records of any headline number before publishing it, and always name the price basis.** The reconciliation took three queries and moved the headline by 11 points.

## 6. Resume protocol for any session
1. Start Claude in the repo root (the GitNexus approval is per project). `/mcp` must list `gitnexus`.
2. `git fetch`; compare with `origin/main`; read the top DIARY entry and this file.
3. Refresh the index and ledger (section 2). Diff the ledger against the previous one.
4. Work the next phase; record every verdict in `reports/recovery_audit/` and the DIARY.

## 7. The audit script: how to run it, read it, and change it
`scripts/audit/gitnexus_reachability_audit.py` answers one question: of every tracked Python file, which does production reach, and which does nothing reach. It is read-only (it writes only the report, the ledger and one temp file). Learn it in this order: the module docstring (method, classes, traps, limits), then `build_audit()` (the whole method in one function), then `reachable()` and `classify()` (the two rules that decide everything), then `launch_targets()` (what a code graph cannot see), then the tests in `tests/test_gitnexus_reachability_audit.py` (33 tests, no GitNexus needed; each pins a rule that was once wrong).

**Run** (about 4 minutes; the graph queries dominate), from the repo root, with the index current and `gitnexus --version` equal to the pin in `.mcp.json`:
`python3 scripts/audit/gitnexus_reachability_audit.py reports/gitnexus_audit_<date>.md reports/recovery_audit/file_ledger_<date>.csv`
Optional `--since YYYY-MM-DD` changes the history window (default 2026-01-01; a non-default window renames the `commits_2026` column).

**Read how a file is live** in the ledger's `live_via`: `graph` (an import or call), `launch/path-literal` (a path or `-m` module in a string), `name-match-only` (a bare file name in a launch-shaped string: the weakest evidence, verify by reading; 2 files today). Also read `focused_commits_2026` rather than `commits_2026`: a commit touching more than 20 files is a bulk edit and says nothing about the file.

**Read the classes** (first match wins): LIVE (reached from a Railway root, by import/call or by a launch the graph cannot see), DOC_REFERENCED_MANUAL (not live, but an operator doc names it: a manual tool), LAPTOP_ONLY, TEST, ARCHIVE_DOCS_RESEARCH, TEST_ONLY, UNPLUGGED. **UNPLUGGED means no automatic caller, not worthless.** Only reading the file gives a verdict (phase P3).

**It stops on its own** when the index holds under 90% of the tracked `.py` files (`ABORT: the index holds N of M ...`) or the graph returns no edges. Both mean a bad index: rebuild it (section 2) and rerun, never trust the numbers. A printed `WARNING: gitnexus CLI is X but .mcp.json pins Y` means queries may silently return nothing.

**Change it safely.**
1. When Railway services change, edit `ROOTS`, `LAPTOP_ROOTS` and `DEPLOYED_OFF_MAIN` at the top (each is dated; re-read from Railway, never from memory).
2. Before changing any rule, run the old and new script on the same checkout and `cmp` the two ledgers. A refactor must give identical files.
3. Add a test for the new rule, then break the rule on purpose and confirm the test fails.
4. The report is deterministic (ties are ordered by path), so two runs on one commit diff cleanly. Diff each new ledger against the last one in `reports/recovery_audit/`.

**What it cannot see:** imports built from variables, commands chosen by an environment variable, cron lines that live only on a laptop or in Railway, and anything a person types by hand.
