"""Meta-tests for the trust gate manifest.

The gate is only meaningful if every file in the manifest still exists and the
manifest itself cannot be emptied silently. These checks run as part of the
gate (and therefore in CI) without importing the production modules.
"""

from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MANIFEST = ROOT / "tests" / "gate" / "GATE_TESTS.txt"


def _manifest_entries() -> list[str]:
    entries = []
    for line in MANIFEST.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#"):
            entries.append(line)
    return entries


def test_manifest_covers_the_trust_spine() -> None:
    entries = _manifest_entries()
    assert len(entries) >= 10, f"gate manifest shrank to {len(entries)} files"
    required = {
        "tests/test_world_sigma.py",
        "tests/test_verdict_loader.py",
        "tests/test_race_identity.py",
        "tests/test_no_live_order_path.py",
    }
    assert required.issubset(set(entries)), required - set(entries)


def test_every_manifest_file_exists() -> None:
    missing = [path for path in _manifest_entries() if not (ROOT / path).is_file()]
    assert not missing, f"manifest points at missing files: {missing}"
