import logging
from pathlib import Path

log = logging.getLogger(__name__)


def run_rich_context_shadow_store(
    rich_context_packets: list,
    rich_context_comment_eligible_total: int,
    date_tag: str,
    commit_sha: str,
    root: Path,
    persistence_enabled: bool,
    db,
) -> None:
    if not persistence_enabled:
        return
    print(
        "  Rich Context comment shadow: "
        f"{rich_context_comment_eligible_total} runners eligible "
        "(pre-off + exact identity + allowlisted facts; Prime unchanged)"
    )
    store_result = {"attempted": 0, "inserted": 0, "existing": 0}
    try:
        from src.velo.rich_context_shadow_store import (
            persist_supabase_rows as _persist_rows,
            write_local_jsonl as _write_jsonl,
        )

        output_path = root / "data" / "rich_context" / f"rich_context_shadow_{date_tag}_{commit_sha[:8]}.jsonl"
        local_count = _write_jsonl(rich_context_packets, output_path=output_path, code_sha=commit_sha)

        if persistence_enabled and db:
            store_result = _persist_rows(rich_context_packets, client=db, code_sha=commit_sha)
        else:
            store_result["attempted"] = len(rich_context_packets)

        print(
            "  Rich Context shadow packets: "
            f"local={local_count} db={store_result} "
            "model=AWAITING_FROZEN_MODEL_FIT"
        )
    except Exception as exc:
        log.warning("Rich Context shadow persistence failed without affecting Prime: %s", exc)
        print(f"  Rich Context shadow persistence: FAIL_CLOSED ({exc})")
