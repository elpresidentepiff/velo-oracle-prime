"""Read-only metrics for a one-selection-per-race evaluation export."""
import csv
import io
from datetime import date

REQUIRED = {"date", "race_id", "model", "won", "in_frame"}


def parse_export(text):
    reader = csv.DictReader(io.StringIO(text.lstrip("\ufeff")))
    if not reader.fieldnames or not REQUIRED.issubset(reader.fieldnames):
        raise ValueError("CSV requires date,race_id,model,won,in_frame columns")
    rows, seen = [], set()
    for line, row in enumerate(reader, start=2):
        try:
            day = date.fromisoformat(row["date"].strip()).isoformat()
            race, model = row["race_id"].strip(), row["model"].strip()
            if not race or not model:
                raise ValueError("empty race or model")
            key = (day, race, model)
            if key in seen:
                raise ValueError("duplicate date/race/model")
            def outcome(value):
                value = (value or "").strip()
                if value not in ("", "0", "1"):
                    raise ValueError("outcomes must be 0, 1 or blank")
                return None if value == "" else int(value)
            won, frame = outcome(row["won"]), outcome(row["in_frame"])
            if won == 1 and frame == 0:
                raise ValueError("winner cannot be outside frame")
            seen.add(key)
            rows.append(dict(date=day, race_id=race, model=model, won=won, in_frame=frame))
        except (ValueError, AttributeError, TypeError) as exc:
            raise ValueError(f"Invalid row {line}: {exc}") from exc
    return rows


def summarize(rows):
    groups = {}
    for row in rows:
        g = groups.setdefault(row["model"], dict(model=row["model"], races=0,
            settled=0, wins=0, frame_settled=0, frames=0))
        g["races"] += 1
        if row["won"] is not None:
            g["settled"] += 1
            g["wins"] += row["won"]
        if row["in_frame"] is not None:
            g["frame_settled"] += 1
            g["frames"] += row["in_frame"]
    for g in groups.values():
        g["win_pct"] = round(100 * g["wins"] / g["settled"], 2) if g["settled"] else None
        g["frame_pct"] = round(100 * g["frames"] / g["frame_settled"], 2) if g["frame_settled"] else None
    return sorted(groups.values(), key=lambda g: g["model"])
