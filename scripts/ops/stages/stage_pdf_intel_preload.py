import json
from pathlib import Path


def run_pdf_intel_preload(normalized: list, date_str: str, root: Path, _timer) -> dict:
    """Pre-load RP-merged intelligence files for all tracks in today's card."""
    pdf_intel_cache: dict = {}
    for race in normalized:
        course_name = (race.get("course") or "").upper().replace(" ", "_")
        course_code = (race.get("course_id") or race.get("course", "")).upper()

        cc = course_code[:3]
        found_path = None

        pdf_path = root / "data" / "racecard_merged" / f"racecard_{cc}_{date_str}.json"
        if pdf_path.exists():
            found_path = pdf_path
        else:
            candidates = list((root / "data" / "racecard_merged").glob(
                f"racecard_*{course_name}*{date_str}.json"
            ))
            if candidates:
                found_path = candidates[0]
                parts = found_path.name.split("_")
                if len(parts) >= 3:
                    cc = "_".join(parts[1:-1])

        if found_path and cc not in pdf_intel_cache:
            with open(found_path) as f:
                pdf_intel_cache[cc] = json.load(f)
        elif cc not in pdf_intel_cache:
            pdf_intel_cache[cc] = None

    pdf_courses_loaded = sum(1 for v in pdf_intel_cache.values() if v is not None)
    _timer.mark(
        "pdf_intel_preload",
        races=pdf_courses_loaded,
        notes=f"{pdf_courses_loaded}/{len(pdf_intel_cache)} courses with RP-merged data",
    )
    return pdf_intel_cache
