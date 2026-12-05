def run_preflight_gate(tg, notify_enabled: bool, _gate, _timer):
    from src.preflight import preflight_or_die

    print("\nPREFLIGHT")
    print("-" * 40)
    pf_result = preflight_or_die(
        tg_fn=tg,
        require_telegram=notify_enabled,
    )  # exits with sys.exit(1) on FAIL
    print(f"  Status: {pf_result.status}")
    print("-" * 40)
    _timer.mark("preflight")
    _gate("preflight", "COMPLETED")
    return pf_result
