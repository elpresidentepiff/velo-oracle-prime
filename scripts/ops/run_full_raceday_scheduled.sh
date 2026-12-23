#!/usr/bin/env bash
# Windows Task Scheduler entrypoint for the 07:00 morning raceday run.
# Replaces the WSL crontab, which fired ZERO times on 2026-07-28/29 because
# WSL was not awake at 07:00 — cron never catches up a missed firing, while
# the registered task (VELO_Raceday_0700, StartWhenAvailable) runs as soon
# as the machine is next available, before racing starts.
set -u
cd /mnt/c/Users/puror/velo-oracle-prime || exit 1
DATE=$(date +%Y-%m-%d)
LOG=data/reports/run_full_raceday_cron.log
{
  echo ""
  echo "===== VELO_Raceday_0700 fired $(date -Is) for ${DATE} ====="
} >> "${LOG}"

# Scheduled runs must surface the canonical gate failure, not bypass it.
# Do NOT add --allow-partial-formfav here: it makes Step 0 non-critical AND passes
# --min-coverage 0 to Step 5.6, so a UK day would be scored with NO FormFav
# enrichment at all (FORMFAV_MIN_COVERAGE in .env is not consulted on that path).
# Operator rule 2026-12-23: a UK racing day is never scored before FormFav is stored.
PYTHONPATH=. venv/bin/python scripts/ops/run_full_raceday.py \
  --date "${DATE}" --execute >> "${LOG}" 2>&1
exit $?
