# VELORIUM KINGMAKER — MASTER TASK LIST

**Created:** 2026-12-09 22:25 UTC
**Last Updated:** 2026-12-09 23:20 UTC
**Purpose:** Persistent reference for most important tasks

---

## 🔴 CRITICAL — IMMEDIATE

### 1. ✅ DONE: Fix confidence_level propagation to sigma_audits
- **Bug:** _build_sigma_row never wrote confidence_level to sigma_audits
- **Evidence:** 38 verdicts have confidence data, 36 sigma_audits have NULL confidence
- **Fix:** Added _extract_confidence_level_from_prediction() and wired into _build_sigma_row()
- **Commit:** 226f7fdd (pushed to origin/main)
- **Status:** COMPLETED 2026-12-09 23:10 UTC
- **Next:** Wait for Railway deployment and 2026-12-10 EOD to verify fix

### 2. 🚨 URGENT: Rotate exposed OpenRouter API key
- **What:** OpenRouter API key pasted into chat at 22:42 UTC
- **Action:** Operator must rotate at OpenRouter dashboard immediately
- **Status:** BLOCKED (operator-only)

### 3. Verify confidence_level fix in next EOD
- **What:** After Railway deploys commit 226f7fdd, the 2026-12-10 EOD should populate confidence_level in sigma_audits
- **Action:** Check sigma_audits for 2026-12-10 after EOD completes
- **Status:** PENDING (waiting for Railway deployment + next EOD)

---

## 🟡 HIGH PRIORITY — SHORT-TERM

### 4. New LLM keys
- **What:** Rotate/refresh LLM API keys
- **Status:** BLOCKED (operator-only)

### 5. RP session re-auth
- **What:** Racing Post session is DEAD (BrowserType error)
- **Action:** Operator must run: `racing_post_account_collector.py init-login` (interactive)
- **Status:** BLOCKED (operator-only, interactive)

### 6. Monitor 2026-11-30 catch-up expiration
- **What:** 2026-11-30 has blocked every EOD since Dec 1 (SIGMA_RESULTS_INCOMPLETE_BLOCKED)
- **Root Cause:** 2026-11-30 is a PHANTOM DAY — zero verdicts, zero sigma_audits, zero races
- **Days remaining:** 6 days (as of 2026-12-09, expires 2026-12-15)
- **Status:** MONITORING (date-triggered, no action needed)

---

## 🟢 MEDIUM PRIORITY — ONGOING

### 7. ✅ DONE: Verify EOD 21:00 UTC tier-X fix
- **Result:** PASS at 21:09 UTC — 38 races, 36 results (2 tier-X correctly excluded)
- **Status:** COMPLETED 2026-12-09 22:30 UTC

### 8. ✅ DONE: ALTER TABLE horse_history_shadow ADD COLUMN detail text
- **Result:** Column already existed, idempotent migration confirmed
- **Status:** COMPLETED 2026-12-09 22:28 UTC

### 9. Verify horse_history_shadow lane in healthy window
- **What:** Full-OK e2e test of the new robust fetch logic
- **Action:** Wait for 2026-12-10 morning run (~07:00 UTC) or 10:00 UTC self-retry watcher
- **Status:** PENDING (natural recovery — pandas dependency requires full raceday context)

### 10. ✅ DONE: Document tool workarounds
- **Location:** `docs/current/TOOL_WORKAROUNDS.md`
- **Status:** COMPLETED 2026-12-09 22:35 UTC

### 11. ✅ DONE: Full model performance audit
- **Location:** `reports/velorium_model_performance_audit_2026-12-09.md`
- **Key findings:** 22.0% SR, 53.8% PR, all tiers negative win ROI
- **Status:** COMPLETED 2026-12-09 22:55 UTC

---

## 🔵 LOW PRIORITY — BACKLOG

### 12. Optional: Revoke retired 14:15 Railway project token
- **Status:** OPTIONAL (operator-only)

### 13. Worktree cleanup
- **What:** 200 modified/untracked files (all data/, logs/, dashboard JSON — ephemeral artifacts)
- **Risk:** LOW — no source code modifications
- **Status:** PENDING (low priority, no action needed)

---

## 📊 SYSTEM STATE SNAPSHOT (2026-12-09 23:20 UTC)

- **Branch:** main @ ec30ed70 (latest commit includes confidence_level fix)
- **Supabase:** HEALTHY
- **Verdicts 2026-12-09:** 38 rows with confidence data (26 low, 10 normal, 2 high)
- **Sigma audits 2026-12-09:** 36 rows with NULL confidence (bug confirmed)
- **Race ID overlap:** 36/38 verdicts match sigma_audits (2 excluded are tier-X, correct)
- **Fix committed:** 226f7fdd (confidence_level extraction)
- **Next EOD:** 2026-12-10 21:00 UTC will populate confidence_level

---

## 🎯 NEXT ACTIONS (Priority Order)

1. **🚨 ROTATE exposed OpenRouter key** (operator — URGENT)
2. **Wait for Railway deployment** of commit 226f7fdd
3. **Wait for 2026-12-10 EOD** to verify confidence_level fix
4. **Wait for operator:** New LLM keys
5. **Monitor:** 2026-11-30 phantom day (self-expires 2026-12-15)
6. **Optional:** RP session re-auth (operator, interactive)

---

## 📝 CORRECTIONS FROM EARLIER SESSION

**What I got wrong:**
- Claimed "verdict persistence failure" — FALSE. Verdicts ARE in Supabase (38 rows).
- Claimed "race ID mismatch with rac_ prefix" — FALSE. Those were old records from March-April 2026. Current records use numeric format and match correctly (36/38 overlap).

**What is true:**
- Confidence level propagation failure — TRUE. 38 verdicts have confidence data, 36 sigma_audits have NULL confidence. Fix committed.

---

**END OF MASTER TASK LIST**
