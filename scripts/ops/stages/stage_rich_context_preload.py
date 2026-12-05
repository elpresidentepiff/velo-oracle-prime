import logging
import re

log = logging.getLogger(__name__)


def run_rich_context_preload(normalized: list, db) -> dict:
    """Pre-load FormFav manifests and horse passports from Supabase for today's card."""
    from app.services.rich_context_history_provider import (
        CanonicalHistoryProvider,
        SupabaseHistoricalRunRepository,
    )

    formfav_manifest_by_key: dict[tuple[str, str], dict] = {}
    passport_by_horse_id: dict[str, dict] = {}
    history_provider = CanonicalHistoryProvider(SupabaseHistoricalRunRepository(db)) if db else None

    if db:
        try:
            race_ids = [str(r.get("race_id") or "") for r in normalized if r.get("race_id")]
            if race_ids:
                manifest_rows = (
                    db.table("formfav_rich_context_manifests")
                    .select("*")
                    .in_("canonical_race_id", race_ids)
                    .eq("training_eligible", True)
                    .order("created_at", desc=True)
                    .execute()
                    .data
                    or []
                )
                for row in manifest_rows:
                    key = (
                        str(row.get("canonical_race_id") or ""),
                        str(row.get("canonical_runner_id") or ""),
                    )
                    if not all(key) or key in formfav_manifest_by_key:
                        continue
                    formfav_manifest_by_key[key] = {
                        "training_eligible": bool(row.get("training_eligible")),
                        "derived_vector_hash": row.get("derived_vector_sha256"),
                        "families": row.get("feature_families") or {},
                    }
        except Exception as exc:
            log.warning("Rich Context FormFav manifest preload failed closed: %s", exc)
            formfav_manifest_by_key = {}

        try:
            passport_candidate_ids = sorted({
                str(runner.get("horse_id"))
                for race in normalized
                for runner in (race.get("runners") or [])
                if str(runner.get("horse_id") or "")
            })
            passport_horse_ids = [
                hid for hid in passport_candidate_ids if re.fullmatch(r"[0-9]+", hid)
            ]
            unsupported = len(passport_candidate_ids) - len(passport_horse_ids)
            if unsupported:
                log.info(
                    "Rich Context passport source supports RP numeric UIDs only; "
                    "%d non-RP identifiers remain uncovered",
                    unsupported,
                )
            if passport_horse_ids:
                passport_rows = (
                    db.table("new_build_horse_passports")
                    .select(
                        "horse_rp_uid,career_runs,wins,win_rate,last_run_date,"
                        "source_sha256,persisted_at"
                    )
                    .in_("horse_rp_uid", passport_horse_ids)
                    .order("persisted_at", desc=True)
                    .execute()
                    .data
                    or []
                )
                for row in passport_rows:
                    horse_key = str(row.get("horse_rp_uid") or "")
                    if horse_key and horse_key not in passport_by_horse_id:
                        passport_by_horse_id[horse_key] = row
        except Exception as exc:
            log.warning("Rich Context passport preload failed closed: %s", exc)
            passport_by_horse_id = {}

    return {
        "formfav_manifest_by_key": formfav_manifest_by_key,
        "passport_by_horse_id": passport_by_horse_id,
        "history_provider": history_provider,
    }
