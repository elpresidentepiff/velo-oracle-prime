#!/usr/bin/env python3
"""Reachability audit of a repository, built on the GitNexus code graph.

THE QUESTION IT ANSWERS
    Of every tracked Python file, which ones does production actually run, which does
    nothing reach ("unplugged"), and which are experiments left behind?  It exists because
    the repo grew to ~1,600 .py files and nobody could say what was live.  "Unplugged" does
    NOT mean "worthless": it means no automatic caller exists.  Deciding whether a file is
    gold, a manual tool, or rubbish needs a human to read it (see the playbook, phase P3).

HOW IT WORKS (read this once, then the code is short)
    1. Graph edges.   GitNexus indexes the repo; we ask it for file->file IMPORTS and CALLS.
    2. Text edges.    A code graph cannot see `subprocess.run(["python", "scripts/x.py"])`, a
                      `python -m pkg.mod` in a shell script, or a path in a TOML/Dockerfile.
                      So we also scan string literals (never comments or docstrings) for
                      repo paths, `-m` modules and unique file names.  On 2026-12-23 these
                      invisible launches were 49% of everything live.
    3. Roots.         ROOTS below are the files Railway starts.  They are NOT discoverable from
                      the repo; re-read them from Railway (get-service-config) every time.
    4. Walk.          Breadth-first from the roots over graph + text edges.  Reached = LIVE.
    5. Classify.      Every other file gets a class (see CLASSES) from who refers to it.
    6. Evidence.      Per file: lines, last edit, commits this year, last commit message, whether
                      a test or an operator runbook mentions it, and how many FOCUSED commits (not bulk edits) touched
      it.  That is the CSV "ledger".

CLASSES (first match wins; see classify())
    LIVE                   reachable from a production root (the ledger's live_via says how: graph, launch/path-literal,
                           or name-match-only = weakest evidence, verify by reading)
    DOC_REFERENCED_MANUAL  not live, no test names it, but an operator doc does: a manual tool
    LAPTOP_ONLY            reachable only from the laptop orchestrators (LAPTOP_ROOTS)
    TEST                   lives under tests/
    ARCHIVE_DOCS_RESEARCH  lives under archive/, docs/ or research/
    TEST_ONLY              only tests refer to it
    UNPLUGGED              nothing refers to it

USAGE  (read-only; run from inside the repo, after `gitnexus analyze` has built a current index)
    python3 scripts/audit/gitnexus_reachability_audit.py REPORT.md [LEDGER.csv] [--since YYYY-MM-DD]
    The only files written are REPORT.md, LEDGER.csv and a temp file for the CLI output.

TRAPS ALREADY HIT (each one produced a wrong answer before it was found)
    * The Node CLI cuts stdout at 64 KB when it is a pipe.  We redirect it to a file.
    * A `gitnexus` CLI whose version differs from the one that built the index returns empty
      or UNKNOWN results with no error.  We compare it with the pin in .mcp.json and warn.
    * A file name inside a comment, docstring or error message is not a launch.  We read
      string literals through `ast`, and skip comment lines in non-Python files.
    * Racing API field names contain the words "racing_api" but are not credential use.  The
      hard-law patterns look for credential reads or the host name, not the words.
    * An index built with too small a buffer pool silently drops most files.  The sanity
      checks in build_audit() abort when the graph is empty or covers too few files.

WHAT A STATIC AUDIT CANNOT SEE
    Imports built from variables, commands chosen by an env var, cron lines kept only on a
    laptop or in Railway's dashboard, and anything a person types by hand.  Treat the output
    as a map to read the code with, never as a verdict to act on.
"""
import argparse
import ast
import collections
import csv
import datetime
import functools
import json
import os
import re
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field

# --------------------------------------------------------------------------------------------
# Configuration.  Everything that is a fact about the deployment lives here, with its date.
# --------------------------------------------------------------------------------------------

# Files Railway starts.  As of 2026-12-23, read from Railway (get-service-config).  UPDATE WHEN
# SERVICES CHANGE: a stale root makes live code look unplugged, or dead code look live.
ROOTS = {
    "scripts/ops/rp_cloud_raceday.py": "velo-rp-capture cron 07:00 (+ velo-prime-scoring, no cron)",
    "scripts/ops/rp_cloud_eod.py": "velo-results-sigma cron 21:00",
    "scripts/ops/formfav_live_worker.py": "velo-formfav-live (always on)",
    "scripts/ops/run_formfav_uk_enhanced_shadow.py": "velo-formfav-uk-shadow cron 08:30",
    "app/main.py": "velo-oracle + velo-oracle-prime web (dashboard/API)",
    "workers/daily_pipeline.py": "velo-daily-ingestion (no schedule)",
}
# Orchestrators the operator runs by hand on the laptop; reachable from them is "laptop only".
LAPTOP_ROOTS = {"scripts/ops/run_full_raceday.py", "scripts/ops/run_full_raceday_eod.py"}

# Deployed services known (2026-12-23) to run something other than main: (service, branch,
# start command, a path that must exist on main for the service to start).
DEPLOYED_OFF_MAIN = [
    ("velo-shadow-lab", "shadow-lab", "scripts/shadow_lab.py", "scripts/shadow_lab.py"),
    ("ingestion-spine (public HTTP)", "feature/v10-launch", "workers/ingestion_spine (uvicorn)",
     "workers/ingestion_spine/main.py"),
    ("velo-daily-ingestion", "(none set)", "workers/daily_pipeline.py", "workers/daily_pipeline.py"),
]

DEFAULT_SINCE = "2026-01-01"       # "commits this year" window for the ledger
RECENT_DAYS = 45                   # "recently edited" threshold used in the report
BULK_COMMIT_FILES = 20             # a commit touching more files than this is a bulk edit (formatting, logging, moves), not work on a file
MIN_INDEX_COVERAGE = 0.9           # abort if fewer than this share of tracked .py files are in the index
NO_EDIT = 999                      # age reported for a file with no commit in the window

TEXT_EXT = (".py", ".sh", ".toml", ".yml", ".yaml", ".json", ".ps1", ".bat", ".cmd", ".cfg", ".ini")
MAX_TEXT_BYTES = 1_500_000
NEVER_LIVE_PREFIXES = ("tests/", "quarantine/")
ARCHIVE_PREFIXES = ("archive/", "docs/", "research/", "quarantine/")
IMPORT_ROOTS = ("app", "src", "scripts", "workers", "new_build_velo", "research", "tools", "alembic")
PATH_RE = re.compile(r"((?:scripts|src|app|workers|new_build_velo|research|tools|alembic)/[\w./-]+\.py)")
MODULE_RE = re.compile(r"(?:-m\s+|import_module\(\s*[\"'])([A-Za-z_][\w.]+)")
BASENAME_RE = re.compile(r"\b([A-Za-z_][A-Za-z0-9_]{7,}\.py)\b")   # 8+ chars: skips utils.py, main.py

# Section D: hard-law checks, applied to LIVE files only.
HARD_LAW_PATTERNS = {
    # credential reads, the API host or the client module: real use, not field names
    "Racing API (decommissioned): reads credentials or calls the host":
        r"RACING_API_(USERNAME|PASSWORD|BASE_URL)|api\.theracingapi\.com|racing_api_client",
    "Telegram send": r"api\.telegram\.org|sendMessage|send_telegram",
    "gate bypass / override flag": r"--min-coverage[\"',\s]+0|allow[-_]partial|--skip-gate|min_coverage\s*=\s*0",
}
NOTIFY_SWITCH_RE = r"no[-_]?notify|no[-_]?telegram|notify_enabled|notifications_enabled|NOTIFY"

CLASSES = ("LIVE", "DOC_REFERENCED_MANUAL", "LAPTOP_ONLY", "TEST", "ARCHIVE_DOCS_RESEARCH",
           "TEST_ONLY", "UNPLUGGED")
LEDGER_COLUMNS = ["path", "area", "class", "lines", "last_edit", "days_since_edit", "commits_2026",
                  "last_commit_subject", "live_via", "touched_by_tests", "named_in_runbook",
                  "production_root", "focused_commits_2026", "last_focused_edit"]


# --------------------------------------------------------------------------------------------
# Small helpers
# --------------------------------------------------------------------------------------------

def run(args, timeout=120):
    """Run a command WITHOUT a shell (no quoting bugs, no injection) and return its stdout."""
    return subprocess.run(args, capture_output=True, text=True, timeout=timeout).stdout


def repo_root():
    return run(["git", "rev-parse", "--show-toplevel"]).strip() or os.getcwd()


def repo_name():
    """Name of the repository (from the origin URL, so a scratch worktree folder name does not leak in)."""
    url = run(["git", "remote", "get-url", "origin"]).strip()
    return re.sub(r"\.git$", "", url.rstrip("/").split("/")[-1]) if url else os.path.basename(os.getcwd())


def area_of(path):
    """First two path segments, e.g. scripts/ops: the unit the report groups by."""
    return "/".join(path.split("/")[:2]) if path.count("/") >= 1 else path


@functools.cache
def read_text(path):
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            return fh.read()
    except OSError:
        return ""


@functools.cache
def count_lines(path):
    return read_text(path).count("\n") + (1 if read_text(path) and not read_text(path).endswith("\n") else 0)


# --------------------------------------------------------------------------------------------
# Step 1: graph edges from GitNexus
# --------------------------------------------------------------------------------------------

def parse_cypher_output(raw):
    """Turn `gitnexus cypher` output into rows of cells.

    The CLI prints ANSI colour codes, then a JSON object whose "markdown" field is a table
    (header row, separator row, data rows).  Raises RuntimeError if the CLI reported an error
    or printed no JSON at all (usually: no index, or a CLI/index version mismatch).
    """
    clean = re.sub(r"\x1b\[[0-9;]*[A-Za-z]", "", raw)
    start = clean.find('{\n  "')
    if start < 0:
        raise RuntimeError("gitnexus printed no JSON. Is the repo indexed (`gitnexus analyze`), and does "
                           "`gitnexus --version` match the pin in .mcp.json?")
    payload = json.loads(clean[start:])
    if "error" in payload:
        raise RuntimeError(payload["error"])
    lines = [line for line in payload["markdown"].split("\n") if line.strip()]
    return [[cell.strip() for cell in line.strip().strip("|").split(" | ")] for line in lines[2:]]


def graph_rows(query):
    """Run one Cypher query against the repo's index and return its rows.

    TRAP: the Node CLI truncates stdout at 64 KB when it is a pipe, so we hand it a real file.
    The file is unique per call so two audits running at once cannot overwrite each other.
    """
    with tempfile.NamedTemporaryFile("w+", encoding="utf-8", suffix=".txt", delete=False) as fh:
        tmp = fh.name
    try:
        with open(tmp, "w", encoding="utf-8") as out:
            subprocess.run(["gitnexus", "cypher", query, "--repo", "."], stdout=out,
                           stderr=subprocess.DEVNULL, timeout=400)
        with open(tmp, encoding="utf-8") as fh:
            return parse_cypher_output(fh.read())
    finally:
        os.unlink(tmp)


def check_cli_version():
    """Warn if the installed CLI differs from the version pinned in .mcp.json (silent-empty trap)."""
    installed = run(["gitnexus", "--version"]).strip()
    pinned = re.search(r"gitnexus@([0-9][\w.]*)", read_text(".mcp.json"))
    if pinned and installed and pinned.group(1) != installed:
        print(f"WARNING: gitnexus CLI is {installed} but .mcp.json pins {pinned.group(1)}; "
              "queries may return empty results.", file=sys.stderr)
    return installed or "unknown"


def graph_file_edges(pyset):
    """file -> set of files it IMPORTS or CALLS, from the GitNexus graph."""
    edges = collections.defaultdict(set)
    for rel in ("IMPORTS", "CALLS"):
        rows = graph_rows(f"MATCH (a)-[r]->(b) WHERE r.type = '{rel}' "
                          "RETURN DISTINCT a.filePath AS af, b.filePath AS bf")
        for a, b in rows:
            if a != b and a in pyset and b in pyset:
                edges[a].add(b)
    return edges


# --------------------------------------------------------------------------------------------
# Step 2: text edges the graph cannot see
# --------------------------------------------------------------------------------------------

def python_string_list(source):
    """The string literals of a Python file as a list, EXCLUDING docstrings (and so all comments).

    A file name in a docstring or comment is documentation, not a launch.  Returns None when the file does not
    parse, so the caller can fall back to the raw text: a syntax error must not hide a real launch.
    """
    try:
        tree = ast.parse(source)
    except (SyntaxError, ValueError, RecursionError, MemoryError):
        return None
    docstring_ids = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)) and node.body:
            first = node.body[0]
            if isinstance(first, ast.Expr) and isinstance(getattr(first, "value", None), ast.Constant):
                docstring_ids.add(id(first.value))
    return [n.value for n in ast.walk(tree)
            if isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in docstring_ids]


def python_string_literals(source):
    """All non-docstring string literals joined by newlines (raw source if the file does not parse)."""
    literals = python_string_list(source)
    return source if literals is None else "\n".join(literals)


def drop_comment_lines(source):
    """Non-Python files (sh, toml, yml...): drop whole-line comments."""
    return "\n".join(line for line in source.split("\n") if not line.lstrip().startswith("#"))


def _names_a_launch(literal, name):
    """True if this string literal is the bare file name, or a command line that starts with it.

    "unique_tool.py", "unique_tool.py --flag" and "python unique_tool.py" are launches.  "run unique_tool.py first",
    "see unique_tool.py for details" and a path into a folder that does not hold the file are prose or lists,
    not launches.  (2026-12-23: a safety blocklist of quarantined paths and a few error messages made 21 files look live.)
    """
    return bool(re.match(r"^(?:(?:python3?|py)\s+(?:-\S+\s+)*)?(?:\./)?" + re.escape(name) + r"(?:\s|$)", literal.strip()))


def launch_edges(filename, source, pyset, by_base):
    """Python files that `filename` launches or references, found by text, with the STRENGTH of each signal.

    Returns {target: kind}.  kind is "path" (a repo-relative path such as scripts/ops/x.py) or "module"
    (`-m pkg.mod`, import_module("pkg.mod")): strong evidence.  Or "name": a bare file name that is unique in the
    repo, found in a string literal that is the name itself or a command starting with it (see _names_a_launch).
    Strongest kind wins per target.
    """
    literals = python_string_list(source) if filename.endswith(".py") else None
    text = drop_comment_lines(source) if literals is None and not filename.endswith(".py") else (
        "\n".join(literals) if literals is not None else source)
    found = {}
    for m in PATH_RE.findall(text):
        if m in pyset and m != filename:
            found[m] = "path"
    for m in MODULE_RE.findall(text):
        base = m.replace(".", "/")
        for cand in (base + ".py", base + "/__init__.py"):
            if cand in pyset and cand != filename and cand not in found:
                found[cand] = "module"
    # bare file names: strict per-literal rule in Python files; any token in shell/toml/yaml (no literals there)
    chunks = literals if literals is not None else [text]
    for chunk in chunks:
        for m in BASENAME_RE.findall(chunk):
            target = by_base.get(m, [])
            if len(target) != 1 or target[0] == filename or target[0] in found:
                continue
            if literals is not None and not _names_a_launch(chunk, m):
                continue                  # a parsed Python file: only launch-shaped literals count
            found[target[0]] = "name"
    return found


def launch_targets(filename, source, pyset, by_base):
    """Just the set of targets (see launch_edges for the strength of each)."""
    return set(launch_edges(filename, source, pyset, by_base))


# --------------------------------------------------------------------------------------------
# Steps 3-5: walk and classify
# --------------------------------------------------------------------------------------------

def reachable(roots, graph_edges, text_edges, pyset, use_text=True, skip_prefixes=NEVER_LIVE_PREFIXES):
    """Every Python file reachable from `roots`.  Test files are never traversed INTO (a test that imports a
    script does not make it live), and neither is quarantine/: the graph resolves an import by NAME, so a live
    `from app.services.model_manager import ...` whose module was moved into quarantine/ still got an edge there
    (2026-12-23), which hid a broken import behind a "live" label.  See dangling_imports()."""
    seen = {r for r in roots if r in pyset}
    queue = list(seen)
    while queue:
        node = queue.pop()
        nxt = set(graph_edges.get(node, ()))
        if use_text:
            nxt |= text_edges.get(node, set())
        for target in nxt:
            if target not in seen and not target.startswith(skip_prefixes):
                seen.add(target)
                queue.append(target)
    return seen


def classify(path, live, live_plus_laptop, test_refs, doc_refs):
    """One class per file.  ORDER MATTERS: the first matching rule wins."""
    if path in live:
        return "LIVE"
    if path not in test_refs and path in doc_refs and not path.startswith(("tests/",) + ARCHIVE_PREFIXES):
        return "DOC_REFERENCED_MANUAL"
    if path in live_plus_laptop:
        return "LAPTOP_ONLY"
    if path.startswith("tests/"):
        return "TEST"
    if path.startswith(ARCHIVE_PREFIXES):
        return "ARCHIVE_DOCS_RESEARCH"
    if path in test_refs:
        return "TEST_ONLY"
    return "UNPLUGGED"


def git_history(since):
    """Per file, since `since`: last commit date and subject, commit count, and the FOCUSED subset.

    A bulk commit (more than BULK_COMMIT_FILES files: a logging sweep, a reformat, a folder move) says
    nothing about work on any one file.  On 2026-12-23 such commits made 124 unplugged files look
    "recently edited"; only 18 had three or more focused commits.  Returns
    (last, subject, ncommits, focused_count, last_focused).
    """
    last, subject, ncommits = {}, {}, collections.Counter()
    focused, last_focused = collections.Counter(), {}
    commits, cur = [], None
    log = run(["git", "log", "--name-only", "--format=@@%cs|%s", f"--since={since}"], timeout=300)
    for line in log.split("\n"):
        if line.startswith("@@"):
            date, _, subj = line[2:].partition("|")
            cur = (date, subj, [])
            commits.append(cur)
        elif line and cur:
            cur[2].append(line)
    for date, subj, files in commits:           # git log is newest-first
        is_focused = len(files) <= BULK_COMMIT_FILES
        for f in files:
            ncommits[f] += 1
            if f not in last:                    # first sighting = last edit
                last[f] = date
                subject[f] = subj
            if is_focused:
                focused[f] += 1
                last_focused.setdefault(f, date)
    return last, subject, ncommits, focused, last_focused


def dangling_imports(live_files, tracked):
    """Imports in LIVE files that point at a repo module that does not exist at that path.

    Returns sorted (file, module, line, at_module_level).  A module-level one crashes the file on import; a
    lazy one (inside a function or try) leaves a feature that silently cannot work.  The graph cannot see this
    because it resolves imports by name and will happily link to a moved or quarantined copy.
    """
    tracked = set(tracked)
    folders = set()
    for t in tracked:
        parts = t.split("/")
        folders.update("/".join(parts[:i]) for i in range(1, len(parts)))

    def exists(module):
        path = module.replace(".", "/")
        return path + ".py" in tracked or path + "/__init__.py" in tracked or path in folders

    found = set()
    for path in live_files:
        try:
            tree = ast.parse(read_text(path))
        except (SyntaxError, ValueError, RecursionError, MemoryError):
            continue
        top = {id(n) for n in tree.body}
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                modules = [node.module]
            elif isinstance(node, ast.Import):
                modules = [a.name for a in node.names]
            else:
                continue
            for module in modules:
                if module.split(".")[0] in IMPORT_ROOTS and not exists(module):
                    found.add((path, module, node.lineno, id(node) in top))
    return sorted(found)


# --------------------------------------------------------------------------------------------
# The inventory: everything computed once, then rendered
# --------------------------------------------------------------------------------------------

@dataclass
class Audit:
    py: list
    graph_edges: dict
    text_edges: dict
    strong_edges: dict
    src_cache: dict
    by_base: dict
    live_graph_only: set
    live_strong: set
    live: set
    live_plus_laptop: set
    test_refs: set
    doc_refs: set
    last: dict
    subject: dict
    ncommits: dict
    focused: dict
    last_focused: dict
    today: datetime.date
    since: str
    cli_version: str
    head: str
    dangling: list = field(default_factory=list)
    cls: dict = field(default_factory=dict)

    def age(self, path):
        d = self.last.get(path)
        return (self.today - datetime.date.fromisoformat(d)).days if d else NO_EDIT


def clear_caches():
    """The file readers cache by relative path; call this before auditing a different checkout in one process."""
    read_text.cache_clear()
    count_lines.cache_clear()


def build_audit(since=DEFAULT_SINCE, today=None):
    """Compute the whole inventory.  Aborts early on an index that cannot be trusted."""
    clear_caches()
    cli_version = check_cli_version()
    tracked = [t for t in run(["git", "ls-files"], timeout=300).split("\n") if t]
    py = [t for t in tracked if t.endswith(".py")]
    pyset = set(py)
    by_base = collections.defaultdict(list)
    for p in py:
        by_base[os.path.basename(p)].append(p)

    # Index health: how many .py files did GitNexus actually load?  A too-small buffer pool once
    # dropped ~85% of them silently (190 of 1,577) and every later number was wrong.
    indexed = int(graph_rows("MATCH (f:File) WHERE f.filePath ENDS WITH '.py' RETURN count(f) AS n")[0][0])
    if indexed < MIN_INDEX_COVERAGE * len(py):
        raise SystemExit(f"ABORT: the index holds {indexed} of {len(py)} tracked Python files. It is missing, stale, or "
                         "was built with too small a buffer pool. Rebuild it (see CLAUDE.md) and rerun.")
    graph_edges = graph_file_edges(pyset)
    if not graph_edges:
        raise SystemExit("ABORT: the graph returned no IMPORTS/CALLS edges. Check `gitnexus --version` against .mcp.json.")

    text_files = [t for t in tracked
                  if (t.endswith(TEXT_EXT) or os.path.basename(t).startswith("Dockerfile"))
                  and not t.startswith(("data/", "node_modules/"))
                  and os.path.exists(t) and os.path.getsize(t) < MAX_TEXT_BYTES]
    text_edges, src_cache = collections.defaultdict(set), {}
    strong_edges = collections.defaultdict(set)         # the same edges minus the weak bare-file-name ones
    for f in text_files:
        src_cache[f] = read_text(f)
        edges = launch_edges(f, src_cache[f], pyset, by_base)
        if edges:
            text_edges[f] |= set(edges)
            strong_edges[f] |= {t for t, kind in edges.items() if kind != "name"}

    live_graph_only = reachable(ROOTS, graph_edges, text_edges, pyset, use_text=False)
    live = reachable(ROOTS, graph_edges, text_edges, pyset)
    live_strong = reachable(ROOTS, graph_edges, strong_edges, pyset)     # without bare-file-name edges
    live_plus_laptop = reachable(set(ROOTS) | LAPTOP_ROOTS, graph_edges, text_edges, pyset)

    # "touched by tests": a non-test file whose name or dotted module appears in any test source
    tests_text = "\n".join(src_cache.get(f, "") for f in text_files if f.startswith("tests/"))
    test_refs = {p for p in py if not p.startswith("tests/")
                 and (os.path.basename(p) in tests_text or p[:-3].replace("/", ".") in tests_text)}

    # "named in runbook": an operator doc names the file, so a human is expected to run it
    doc_files = [t for t in tracked if t.endswith(".md")
                 and (t in ("THE_ONE_TRUTH.md", "CLAUDE.md", "README.md") or t.startswith("docs/current/"))
                 and "DIARY" not in t]
    doc_text = "\n".join(read_text(t) for t in doc_files if os.path.exists(t))
    doc_refs = {p for p in py if p in doc_text or (len(os.path.basename(p)) >= 9 and os.path.basename(p) in doc_text)}

    last, subject, ncommits, focused, last_focused = git_history(since)
    audit = Audit(py=py, graph_edges=graph_edges, text_edges=text_edges, strong_edges=strong_edges, src_cache=src_cache, by_base=by_base,
                  live_graph_only=live_graph_only, live_strong=live_strong, live=live, live_plus_laptop=live_plus_laptop,
                  test_refs=test_refs, doc_refs=doc_refs, last=last, subject=subject, ncommits=ncommits,
                  focused=focused, last_focused=last_focused,
                  today=today or datetime.date.today(), since=since, cli_version=cli_version,
                  head=run(["git", "rev-parse", "--short", "HEAD"]).strip())
    audit.cls = {p: classify(p, live, live_plus_laptop, test_refs, doc_refs) for p in py}
    audit.dangling = dangling_imports(sorted(live), tracked)
    return audit


# --------------------------------------------------------------------------------------------
# Rendering: one small function per report section
# --------------------------------------------------------------------------------------------

def age_bucket(age):
    if age <= RECENT_DAYS:
        return f"edited <={RECENT_DAYS}d"
    return "46-180d" if age <= 180 else ("181d+" if age < NO_EDIT else "no 2026 edit")


def section_a(a, w):
    """A. What is live: the roots, and how much of it only a text scan can see."""
    w("## A. What is live (reachable from the production entry points)\n")
    w("| entry point (Railway) | what runs it |\n|---|---|")
    for k, v in ROOTS.items():
        w(f"| `{k}` | {v} |")
    invisible = len(a.live) - len(a.live_graph_only)
    w(f"\n- Reachable using graph edges only: **{len(a.live_graph_only)}** files.")
    w(f"- Reachable once subprocess/path-literal launches are added: **{len(a.live)}** files "
      f"({invisible} files, {100 * invisible // max(len(a.live), 1)}% of the live set, are invisible to a plain code graph).")
    weak = sorted(a.live - a.live_strong)
    w(f"- Of the live set, **{len(weak)}** are reachable ONLY through a bare file-name match (weakest signal: a name in "
      "an error message or help string matches too). Verify these by reading before relying on them.")
    for p in weak[:12]:
        w(f"  - `{p}`")
    w(f"- Plus laptop-only orchestrators (run_full_raceday*.py): +{len(a.live_plus_laptop) - len(a.live)} files.\n")
    counts = collections.Counter(a.cls.values())
    w("| class | files | share |\n|---|---|---|")
    for c, n in counts.most_common():
        w(f"| {c} | {n} | {100 * n // len(a.py)}% |")
    per_folder = collections.defaultdict(collections.Counter)
    for p, c in a.cls.items():
        per_folder[p.split("/")[0]][c] += 1
    w("\nPer folder:\n\n| folder | LIVE | LAPTOP_ONLY | TEST_ONLY | UNPLUGGED | ARCHIVE/DOCS/RESEARCH | TEST |\n|---|---|---|---|---|---|---|")
    for k, v in sorted(per_folder.items(), key=lambda kv: (-sum(kv[1].values()), kv[0]))[:10]:
        w(f"| {k} | {v['LIVE']} | {v['LAPTOP_ONLY']} | {v['TEST_ONLY']} | {v['UNPLUGGED']} | {v['ARCHIVE_DOCS_RESEARCH']} | {v['TEST']} |")


def section_b(a, w):
    """B. Unplugged files: the largest, the recently edited, and a breakdown by area and age."""
    unp = [p for p, c in a.cls.items() if c == "UNPLUGGED"]
    w(f"\n## B. Unplugged: nothing launches, imports or calls these ({len(unp)} files, {sum(count_lines(p) for p in unp)} lines)\n")
    w("Largest, with days since last edit:\n\n| lines | days | file |\n|---|---|---|")
    for p in sorted(unp, key=lambda p: (-count_lines(p), p))[:25]:
        w(f"| {count_lines(p)} | {a.age(p)} | `{p}` |")
    w(f"\nBuilt or edited in the last {RECENT_DAYS} days but still unplugged (new features nobody wired in):\n\n| days | lines | file |\n|---|---|---|")
    for p in sorted((p for p in unp if a.age(p) <= RECENT_DAYS), key=lambda p: (a.age(p), p))[:25]:
        w(f"| {a.age(p)} | {count_lines(p)} | `{p}` |")

    w("\n### B2. The unplugged files by area and by age\n")
    areas, arealoc = collections.defaultdict(collections.Counter), collections.Counter()
    for p in unp:
        area = area_of(p)
        areas[area][age_bucket(a.age(p))] += 1
        areas[area]["files"] += 1
        arealoc[area] += count_lines(p)
    recent = f"edited <={RECENT_DAYS}d"
    w("| area | files | lines | edited <=45d | 46-180d | 181d+ | no 2026 edit |\n|---|---|---|---|---|---|---|")
    for area, c in sorted(areas.items(), key=lambda kv: (-arealoc[kv[0]], kv[0]))[:16]:
        w(f"| {area} | {c['files']} | {arealoc[area]} | {c[recent]} | {c['46-180d']} | {c['181d+']} | {c['no 2026 edit']} |")
    tot = collections.Counter(age_bucket(a.age(p)) for p in unp)
    w(f"\nAll unplugged: {tot[recent]} edited in the last {RECENT_DAYS} days, {tot['46-180d']} in 46-180 days, "
      f"{tot['181d+']} older, {tot['no 2026 edit']} untouched all year.")
    f1 = sum(1 for p in unp if a.focused.get(p, 0) >= 1)
    f3 = sum(1 for p in unp if a.focused.get(p, 0) >= 3)
    w(f"\n**Bulk edits inflate those ages.** Counting only focused commits (at most {BULK_COMMIT_FILES} files each): "
      f"{f1} unplugged files have at least one, {f3} have three or more, {len(unp) - f1} have none in the window.")


def section_c(a, w):
    """C. Left-behind experiments: live code must never reach archive/docs/research."""
    w("\n## C. Left-behind experiments\n")
    arch = [p for p, c in a.cls.items() if c == "ARCHIVE_DOCS_RESEARCH"]
    w(f"- archive/docs/research Python: {len(arch)} files. Live files that import or launch something in them (should be none):")
    bad = [(x, y) for x in sorted(a.live) for y in sorted(a.graph_edges.get(x, set()) | a.text_edges.get(x, set()))
           if y.startswith(ARCHIVE_PREFIXES)]
    for x, y in bad[:15]:
        weak = y not in a.graph_edges.get(x, set()) and y not in a.strong_edges.get(x, set())
        w(f"  - `{x}` -> `{y}`" + ("  (file-name match only: probably a message, not a launch)" if weak else ""))
    if not bad:
        w("  - none")
    dup = {b: v for b, v in a.by_base.items() if len(v) > 1 and not b.startswith("__")}
    w(f"- Same file name in more than one place: {len(dup)} names, e.g. "
      + ", ".join(f"`{k}` x{len(v)}" for k, v in sorted(dup.items(), key=lambda kv: (-len(kv[1]), kv[0]))[:8]))


def section_d(a, w):
    """D. Hard-law checks on LIVE files: decommissioned API, unguarded Telegram, gate bypasses."""
    w("\n## D. Hard-law checks, restricted to LIVE files\n")
    for name, rx in HARD_LAW_PATTERNS.items():
        hits = []
        for p in sorted(a.live):
            raw = read_text(p) if os.path.exists(p) else ""
            code = drop_comment_lines(raw)
            n = len(re.findall(rx, code))
            if n:
                has_switch = bool(re.search(NOTIFY_SWITCH_RE, code))
                sample = next((line.strip()[:110] for line in code.split("\n") if re.search(rx, line)), "")
                hits.append((p, n, has_switch, sample))
        w(f"\n**{name}**: {len(hits)} live files\n")
        for p, n, has_switch, sample in sorted(hits, key=lambda x: (-x[1], x[0]))[:14]:
            extra = f", has a no-notify/no-telegram switch: {'yes' if has_switch else 'NO'}" if "Telegram" in name else ""
            w(f"- `{p}` ({n}{extra}): `{sample}`")


def section_e(a, w):
    """E. Deployed services that do not run main (from DEPLOYED_OFF_MAIN: re-read from Railway)."""
    pyset = set(a.py)
    w("\n## E. Deployed services that do not run `main`\n")
    w("| service | branch | start | exists on main? |\n|---|---|---|---|")
    for svc, branch, start, path in DEPLOYED_OFF_MAIN:
        w(f"| {svc} | {branch} | `{start}` | {'yes' if path in pyset or os.path.exists(path) else 'NO'} |")


def section_f(a, w):
    """F. Branches carrying commits that are not on origin/main (work that exists only there)."""
    w("\n## F. Branches carrying work that is not on origin/main\n")
    refs = run(["git", "for-each-ref", "--format=%(refname:short)|%(committerdate:short)",
                "refs/heads", "refs/remotes/origin"]).split("\n")
    rows = []
    for ref in refs:
        if "|" not in ref:
            continue
        name, date = ref.split("|")
        if name in ("origin/main", "main", "origin/HEAD", "origin"):
            continue
        n = run(["git", "rev-list", "--count", f"origin/main..{name}"]).strip()
        if n.isdigit() and int(n) > 0:
            rows.append((int(n), date, name))
    rows.sort(reverse=True)
    w(f"{len(rows)} branches have commits not on origin/main. Top 20 by size:\n\n| commits ahead | last commit | branch |\n|---|---|---|")
    for n, date, name in rows[:20]:
        w(f"| {n} | {date} | `{name}` |")


def section_g(a, w):
    """G. Live code that no test mentions: the part of production with no safety net."""
    w("\n## G. Live code with no test mentioning it\n")
    untested = [p for p in a.live if p not in a.test_refs and not p.startswith("tests/")]
    w(f"{len(untested)} of {len(a.live)} live files are not mentioned by any test ({100 * len(untested) // max(len(a.live), 1)}%). Largest 20:\n\n| lines | file |\n|---|---|")
    for p in sorted(untested, key=lambda p: (-count_lines(p), p))[:20]:
        w(f"| {count_lines(p)} | `{p}` |")


def section_h(a, w):
    """H. Imports in live code that point at modules that are not there."""
    w("\n## H. Imports in LIVE code that do not resolve to a file\n")
    if not a.dangling:
        w("None.")
        return
    w("| file | line | imports | at module level? |\n|---|---|---|---|")
    for path, module, line, top in a.dangling:
        w(f"| `{path}` | {line} | `{module}` | {'YES: crashes on import' if top else 'no (lazy: the feature cannot work)'} |")
    w("\nRead each site: some have a deliberate fallback (an `except ImportError` branch), others silently fail.")


def render_report(a):
    lines = []
    w = lines.append
    w(f"# GitNexus audit of {repo_name()} — {a.today.isoformat()}\n")
    w(f"GitNexus CLI {a.cli_version}, commit {a.head}. Python files: {len(a.py)}. "
      f"Graph file-edges: {sum(len(v) for v in a.graph_edges.values())} (IMPORTS+CALLS). "
      f"Text-launch edges the graph cannot see: {sum(len(v) for v in a.text_edges.values())}. "
      f"History window: since {a.since}.\n")
    for section in (section_a, section_b, section_c, section_d, section_e, section_f, section_g, section_h):
        section(a, w)
    return "\n".join(lines) + "\n"


def write_ledger(a, path):
    """One row per tracked .py: the evidence a reviewer needs before giving a verdict."""
    header = list(LEDGER_COLUMNS)
    if a.since != DEFAULT_SINCE:
        for col in ("commits_2026", "focused_commits_2026"):
            header[header.index(col)] = col.replace("2026", f"since_{a.since}")
    with open(path, "w", newline="", encoding="utf-8") as fh:
        wr = csv.writer(fh)
        wr.writerow(header)
        for p in sorted(a.py):
            if p in a.live_graph_only:
                via = "graph"
            elif p in a.live_strong:
                via = "launch/path-literal"
            elif p in a.live:
                via = "name-match-only"              # weakest evidence: verify by reading
            else:
                via = ""
            wr.writerow([p, area_of(p), a.cls[p], count_lines(p), a.last.get(p, ""),
                         a.age(p) if p in a.last else "", a.ncommits.get(p, 0), (a.subject.get(p, "") or "")[:90],
                         via, int(p in a.test_refs), int(p in a.doc_refs), int(p in ROOTS),
                         a.focused.get(p, 0), a.last_focused.get(p, "")])


def main(argv=None):
    ap = argparse.ArgumentParser(description="GitNexus-backed reachability audit (read-only). See the module docstring.")
    ap.add_argument("report", nargs="?", default=os.path.join(tempfile.gettempdir(), "gitnexus_audit.md"),
                    help="markdown report to write")
    ap.add_argument("ledger", nargs="?", help="optional per-file CSV ledger to write")
    ap.add_argument("--since", default=DEFAULT_SINCE, help=f"history window start (default {DEFAULT_SINCE})")
    args = ap.parse_args(argv)

    os.chdir(repo_root())
    audit = build_audit(since=args.since)
    with open(args.report, "w", encoding="utf-8") as fh:
        fh.write(render_report(audit))
    if args.ledger:
        write_ledger(audit, args.ledger)
        print("ledger written:", args.ledger)
    print("report written:", args.report)
    print("PY files:", len(audit.py), "| live(graph only):", len(audit.live_graph_only),
          "| live(+launches):", len(audit.live), "| +laptop:", len(audit.live_plus_laptop))
    print(dict(collections.Counter(audit.cls.values())))
    return 0


if __name__ == "__main__":
    sys.exit(main())
