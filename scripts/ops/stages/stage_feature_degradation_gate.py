def run_feature_degradation_gate(scored: list, display_date: str) -> tuple[list, str]:
    _LIVE_GATE_WEIGHTS = {"sqpe_v17": 0.45, "improvement_score": 0.12, "market_deception_score": 0.10}
    _EXPECTED_DENOM = sum(_LIVE_GATE_WEIGHTS.values())
    _degraded_components: list[str] = []
    _feature_degraded_banner: str = ""

    if scored:
        _all_gate_tops = [preds[0] for _, preds, _, _ in scored if preds]
        _gate_tracked = [t for t in _all_gate_tops if t.get("active_components") is not None]
        if _gate_tracked:
            for _comp in ("improvement_score", "market_deception_score"):
                _excl = sum(1 for t in _gate_tracked if _comp not in (t.get("active_components") or []))
                if _excl / len(_gate_tracked) > 0.80:
                    _degraded_components.append(_comp)
        if _degraded_components:
            _sample_active = _all_gate_tops[0].get("active_components") or []
            _denom_used = round(sum(_LIVE_GATE_WEIGHTS.get(k, 0) for k in _sample_active), 2)
            _feature_degraded_banner = (
                f"⚠ VÉLØ FEATURE_DEGRADED — {display_date}\n"
                f"{'─' * 34}\n"
                + "\n".join(f"  EXCLUDED: {c}" for c in _degraded_components) + "\n"
                + f"  Formula: {' + '.join(_sample_active)} only\n"
                + f"  Denominator used: {_denom_used} (expected: {_EXPECTED_DENOM})\n"
                + f"  VP confidence inflated. Rankings within each race unchanged.\n"
                + f"  B-tier: treat with reduced conviction.\n"
                + f"  Learning from today BLOCKED until reconciliation closes."
            )
            print(f"  FEATURE_DEGRADED detected: {_degraded_components}")

    return _degraded_components, _feature_degraded_banner
