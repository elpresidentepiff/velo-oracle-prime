def run_governed_card_summary(scored: list) -> int:
    from collections import Counter

    product_counts = Counter()
    for _race, preds, _t, _ in scored:
        top_pick = preds[0] if preds else {}
        product_counts[top_pick.get("assigned_product", "UNKNOWN")] += 1
    exec_total = sum(v for k, v in product_counts.items() if k in ("WIN_ONLY", "FRAME_ONLY", "EW_CANDIDATE"))
    print("\n  ── GOVERNED CARD SUMMARY ──────────────────────────────")
    print(f"  Scored:        {len(scored)}")
    for prod in ["WIN_ONLY", "FRAME_ONLY", "EW_CANDIDATE", "VISION_ONLY", "PASS", "UNKNOWN"]:
        n = product_counts.get(prod, 0)
        if n:
            exec_flag = " ← EXECUTION AUTHORIZED" if prod in ("WIN_ONLY", "FRAME_ONLY", "EW_CANDIDATE") else ""
            print(f"  {prod:<20s} {n:3d}{exec_flag}")
    print(f"  EXECUTION AUTHORIZED: {exec_total}")
    print("  ──────────────────────────────────────────────────────")
    return exec_total
