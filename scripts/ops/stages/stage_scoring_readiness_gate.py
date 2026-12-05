import sys


def run_scoring_readiness_gate(date_str: str, allow_missing_pdfs: bool) -> tuple[bool, bool]:
    from scripts.ops.check_scoring_readiness_gate import (
        check_passport,
        check_passport_coverage,
        check_pdf_ingestion,
        format_coverage_line,
    )

    print("\nSCORING READINESS GATE")
    print("-" * 40)

    passport_ok, passport_msg = check_passport(date_str)
    print(f"  Passport:       {'OK   ' if passport_ok else 'FAIL '} {passport_msg}")

    _cov_ok, _cov_stats = check_passport_coverage(date_str)
    for _i, _line in enumerate(format_coverage_line(_cov_stats)):
        print(f"  Passport cover: {_line}" if _i == 0 else f"  {_line}")

    if allow_missing_pdfs:
        pdf_ok = True
        print("  PDF ingestion:  SKIP  --allow-missing-pdfs set")
    else:
        pdf_ok, ok_venues, missing_venues = check_pdf_ingestion(date_str)
        print(f"  PDF ingestion:  {'OK   ' if pdf_ok else 'WARN '} ingested={ok_venues or []} missing={missing_venues or []}")
        if not pdf_ok:
            print("  [WARN] Scoring proceeds without PDF enrichment for the venues above.\n"
                  "         Old VELO/No-RPR lose postdata_score + or_compression_score;\n"
                  "         New Build / Champion Intent / RPDC are unaffected.")

    print("-" * 40)

    if not passport_ok:
        print("\nSCORING BLOCKED — passport feed missing or empty. This check is not "
              "overridable; run Step 6 (new_build_current_card_feed.py) first.\n")
        sys.exit(1)

    return passport_ok, pdf_ok