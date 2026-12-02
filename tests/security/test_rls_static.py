"""Static RLS ratchet.

The migration tree is the source of truth for table definitions. This test
does not prove the live grant state; it prevents a new public table from being
added without RLS and without an explicit debt entry.
"""

from __future__ import annotations

import re
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
SUPABASE_DIR = REPO_ROOT / "supabase"
BASELINE = REPO_ROOT / "security" / "RLS_BASELINE.txt"

_TABLE_RE = re.compile(
    r"create\s+table\s+(?:if\s+not\s+exists\s+)?"
    r"(?:(?P<schema>[a-zA-Z_][a-zA-Z0-9_]*)\.)?"
    r'(?P<table>"[^"]+"|[a-zA-Z_][a-zA-Z0-9_]*)',
    re.IGNORECASE,
)
_RLS_RE = re.compile(
    r"alter\s+table\s+(?:if\s+exists\s+)?(?:only\s+)?"
    r"(?:(?P<schema>[a-zA-Z_][a-zA-Z0-9_]*)\.)?"
    r'(?P<table>"[^"]+"|[a-zA-Z_][a-zA-Z0-9_]*)\s+'
    r"enable\s+row\s+level\s+security",
    re.IGNORECASE,
)


def _strip_line_comments(text: str) -> str:
    return "\n".join(line.split("--", 1)[0] for line in text.splitlines())


def _scan() -> tuple[set[str], set[str]]:
    """Return (all public tables, public tables with RLS)."""
    all_tables: set[str] = set()
    rls_tables: set[str] = set()

    for path in sorted(SUPABASE_DIR.rglob("*.sql")):
        text = _strip_line_comments(path.read_text(encoding="utf-8", errors="ignore"))
        for match in _TABLE_RE.finditer(text):
            schema = (match.group("schema") or "public").lower()
            table = match.group("table").strip('"').lower()
            if schema == "public":
                all_tables.add(table)
        for match in _RLS_RE.finditer(text):
            schema = (match.group("schema") or "public").lower()
            table = match.group("table").strip('"').lower()
            if schema == "public":
                rls_tables.add(table)

    return all_tables, rls_tables


def _baseline() -> set[str]:
    entries: set[str] = set()
    for line in BASELINE.read_text(encoding="utf-8").splitlines():
        value = line.strip()
        if value and not value.startswith("#"):
            entries.add(value.lower())
    return entries


def test_no_new_public_table_without_rls() -> None:
    all_tables, rls_tables = _scan()
    current = all_tables - rls_tables
    new = current - _baseline()
    assert not new, (
        "New public table(s) without RLS: "
        f"{sorted(new)}. Enable RLS in the migration, or add a documented "
        "debt entry to security/RLS_BASELINE.txt with an issue reference."
    )


def test_baseline_has_no_stale_entries() -> None:
    all_tables, rls_tables = _scan()
    current = all_tables - rls_tables
    stale = _baseline() - current
    assert not stale, (
        "RLS baseline entries no longer unprotected (remove them from "
        f"security/RLS_BASELINE.txt): {sorted(stale)}"
    )


def test_baseline_tables_exist() -> None:
    all_tables, _ = _scan()
    missing = _baseline() - all_tables
    assert not missing, f"RLS baseline names not found in migrations: {sorted(missing)}"
