def run_rich_context_overlay(rich_context_scores: list, rich_context_artifact: dict, commit_sha: str, persistence_enabled: bool, db) -> None:
    if not rich_context_scores:
        return
    try:
        from src.velo.rich_context_challenger_scorer import persist_scores as _persist_scores
        from src.velo.rich_context_challenger_scorer import score_row as _score_row
        import logging
        log = logging.getLogger(__name__)

        _score_rows = [_score_row(_pkt, _res, code_sha=commit_sha) for _pkt, _res in rich_context_scores]
        _result = (
            _persist_scores(_score_rows, client=db, code_sha=commit_sha)
            if persistence_enabled and db
            else {"attempted": len(_score_rows), "inserted": 0, "existing": 0}
        )
        print(f"  Rich Context challenger scores: {_result} version={rich_context_artifact['metadata'].get('model_version')}")
    except Exception as _err:
        import logging
        logging.getLogger(__name__).warning("Rich Context challenger score persistence failed without affecting Prime: %s", _err)
        print(f"  Rich Context challenger score persistence: FAIL_CLOSED ({_err})")
