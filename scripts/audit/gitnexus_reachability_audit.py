#!/usr/bin/env python3
"""GitNexus-backed audit of velo-oracle-prime: what is live, unplugged, left behind, or unsafe.

Run from the repo root after `gitnexus analyze` (index must be current; see CLAUDE.md):
    python3 scripts/audit/gitnexus_reachability_audit.py reports/gitnexus_audit_YYYY-MM-DD.md [ledger.csv]
NOTE: the Node CLI truncates stdout at 64 KB when piped, so graph queries are redirected to a file.
Read-only. Combines graph edges (IMPORTS, CALLS) with the subprocess/path-literal launches the graph cannot see.
"""
import collections
import datetime
import json
import os
import re
import subprocess
import sys
import tempfile

REPO = subprocess.run(["git", "rev-parse", "--show-toplevel"], capture_output=True, text=True).stdout.strip() or os.getcwd()
os.chdir(REPO)
OUT = sys.argv[1] if len(sys.argv) > 1 else os.path.join(tempfile.gettempdir(), "gitnexus_audit.md")


def sh(cmd):
    return subprocess.run(cmd, shell=True, capture_output=True, text=True).stdout


def cy(q):
    # The Node CLI truncates stdout at 64 KB when it is a pipe (exits before the pipe drains);
    # a regular file receives the whole result.
    tmp = os.path.join(tempfile.gettempdir(), "_gitnexus_cypher_out.txt")
    with open(tmp, "w", encoding="utf-8") as fh:
        subprocess.run(["gitnexus", "cypher", q, "--repo", "."], stdout=fh, stderr=subprocess.DEVNULL, timeout=400)
    out = re.sub(r"\x1b\[[0-9;]*[A-Za-z]", "", open(tmp, encoding="utf-8").read())
    i = out.find('{\n  "')
    d = json.loads(out[i:])
    if "error" in d:
        raise RuntimeError(d["error"])
    lines = [l for l in d["markdown"].split("\n") if l.strip()]
    return [[c.strip() for c in l.strip().strip("|").split(" | ")] for l in lines[2:]]


tracked = sh("git ls-files").split("\n")
tracked = [t for t in tracked if t]
PY = [t for t in tracked if t.endswith(".py")]
PYSET = set(PY)
by_base = collections.defaultdict(list)
for p in PY:
    by_base[os.path.basename(p)].append(p)

# ---- graph edges (file level) -------------------------------------------------------------
imports = cy("MATCH (a)-[r]->(b) WHERE r.type = 'IMPORTS' RETURN DISTINCT a.filePath AS af, b.filePath AS bf")
calls = cy("MATCH (a)-[r]->(b) WHERE r.type = 'CALLS' RETURN DISTINCT a.filePath AS af, b.filePath AS bf")
graph_edges = collections.defaultdict(set)
for a, b in imports + calls:
    if a != b and a in PYSET and b in PYSET:
        graph_edges[a].add(b)

# ---- text edges the graph cannot see (subprocess, path literals, -m modules, shell/toml/Docker) ----
TEXT_EXT = (".py", ".sh", ".toml", ".yml", ".yaml", ".json", ".ps1", ".bat", ".cmd", ".cfg", ".ini")
text_files = [t for t in tracked if (t.endswith(TEXT_EXT) or os.path.basename(t).startswith("Dockerfile"))
              and not t.startswith(("data/", "node_modules/")) and os.path.exists(t) and os.path.getsize(t) < 1_500_000]
path_re = re.compile(r"((?:scripts|src|app|workers|new_build_velo|research|tools|alembic)/[\w./-]+\.py)")
mod_re = re.compile(r"(?:-m\s+|import_module\(\s*[\"'])([A-Za-z_][\w.]+)")
base_re = re.compile(r"\b([A-Za-z_][A-Za-z0-9_]{7,}\.py)\b")
text_edges = collections.defaultdict(set)
src_cache = {}
for f in text_files:
    try:
        s = open(f, encoding="utf-8", errors="replace").read()
    except Exception:
        continue
    src_cache[f] = s
    # Scan only real string literals in Python (not comments/docstrings) and non-comment lines elsewhere,
    # so a filename mentioned in a comment is not counted as a launch.
    if f.endswith(".py"):
        try:
            import ast
            tree = ast.parse(s)
            doc_ids = set()
            for node in ast.walk(tree):
                if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)) and node.body:
                    first = node.body[0]
                    if isinstance(first, ast.Expr) and isinstance(getattr(first, "value", None), ast.Constant):
                        doc_ids.add(id(first.value))
            s = "\n".join(n.value for n in ast.walk(tree)
                          if isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in doc_ids)
        except Exception:
            pass  # unparsable file: fall back to raw text
    else:
        s = "\n".join(l for l in s.split("\n") if not l.lstrip().startswith("#"))
    for m in path_re.findall(s):
        if m in PYSET and m != f:
            text_edges[f].add(m)
    for m in mod_re.findall(s):
        c = m.replace(".", "/")
        for cand in (c + ".py", c + "/__init__.py"):
            if cand in PYSET and cand != f:
                text_edges[f].add(cand)
    for m in base_re.findall(s):
        if len(by_base.get(m, [])) == 1 and by_base[m][0] != f:
            text_edges[f].add(by_base[m][0])

# ---- production roots: what Railway starts. READ FROM RAILWAY (get-service-config) AND UPDATE when services change.
#      Values below are as of 2026-12-23. -----------------------------------------
ROOTS = {
    "scripts/ops/rp_cloud_raceday.py": "velo-rp-capture cron 07:00 (+ velo-prime-scoring, no cron)",
    "scripts/ops/rp_cloud_eod.py": "velo-results-sigma cron 21:00",
    "scripts/ops/formfav_live_worker.py": "velo-formfav-live (always on)",
    "scripts/ops/run_formfav_uk_enhanced_shadow.py": "velo-formfav-uk-shadow cron 08:30",
    "app/main.py": "velo-oracle + velo-oracle-prime web (dashboard/API)",
    "workers/daily_pipeline.py": "velo-daily-ingestion (no schedule)",
}
laptop_roots = {"scripts/ops/run_full_raceday.py", "scripts/ops/run_full_raceday_eod.py"}


def bfs(roots, use_text=True, skip_prefixes=("tests/",)):
    seen = set(r for r in roots if r in PYSET)
    q = list(seen)
    while q:
        x = q.pop()
        nxt = set(graph_edges.get(x, ()))
        if use_text:
            nxt |= text_edges.get(x, set())
        for y in nxt:
            if y not in seen and not y.startswith(skip_prefixes):
                seen.add(y)
                q.append(y)
    return seen


live_graph_only = bfs(ROOTS, use_text=False)
live = bfs(ROOTS, use_text=True)
live_plus_laptop = bfs(set(ROOTS) | laptop_roots, use_text=True)

# test references
tests_text = "\n".join(src_cache.get(f, "") for f in text_files if f.startswith("tests/"))
test_refs = set()
for p in PY:
    if p.startswith("tests/"):
        continue
    base = os.path.basename(p)
    mod = p[:-3].replace("/", ".")
    if base in tests_text or mod in tests_text:
        test_refs.add(p)

# last-touch dates in one pass
last = {}
subject = {}
ncommits = collections.Counter()
cur = None
cur_subj = ""
for line in sh("git log --name-only --format='@@%cs|%s' --since='2026-01-01'").split("\n"):
    if line.startswith("@@"):
        cur, _, cur_subj = line[2:].partition("|")
    elif line:
        ncommits[line] += 1
        if line not in last:
            last[line] = cur
            subject[line] = cur_subj
today = datetime.date.today()


def age(p):
    d = last.get(p)
    return (today - datetime.date.fromisoformat(d)).days if d else 999


def loc(p):
    try:
        return sum(1 for _ in open(p, encoding="utf-8", errors="replace"))
    except Exception:
        return 0


# Scripts the operator runbooks name are manual tools, not dead code.
doc_files = [t for t in tracked if t.endswith(".md") and (t in ("THE_ONE_TRUTH.md", "CLAUDE.md", "README.md")
             or t.startswith("docs/current/")) and "DIARY" not in t]
doc_text = "\n".join(open(t, encoding="utf-8", errors="replace").read() for t in doc_files if os.path.exists(t))
doc_refs = {p for p in PY if (p in doc_text) or (len(os.path.basename(p)) >= 9 and os.path.basename(p) in doc_text)}


def klass(p):
    if p in live:
        return "LIVE"
    if p not in test_refs and p in doc_refs and not p.startswith(("tests/", "archive/", "docs/", "research/")):
        return "DOC_REFERENCED_MANUAL"
    if p in live_plus_laptop:
        return "LAPTOP_ONLY"
    if p.startswith("tests/"):
        return "TEST"
    if p.startswith(("archive/", "docs/", "research/")):
        return "ARCHIVE_DOCS_RESEARCH"
    if p in test_refs:
        return "TEST_ONLY"
    return "UNPLUGGED"


cls = {p: klass(p) for p in PY}
cnt = collections.Counter(cls.values())
top = collections.defaultdict(collections.Counter)
for p, c in cls.items():
    top[p.split("/")[0]][c] += 1

L = []
w = L.append
w("# GitNexus audit of velo-oracle-prime — 2026-12-23\n")
w(f"Index: 1.6.11 / engine 0.19.1, commit {sh('git rev-parse --short HEAD').strip()}. Python files: {len(PY)}. Graph file-edges: {sum(len(v) for v in graph_edges.values())} (IMPORTS+CALLS). "
  f"Text-launch edges the graph cannot see: {sum(len(v) for v in text_edges.values())}.\n")
w("## A. What is live (reachable from the production entry points)\n")
w("| entry point (Railway) | what runs it |\n|---|---|")
for k, v in ROOTS.items():
    w(f"| `{k}` | {v} |")
w(f"\n- Reachable using graph edges only: **{len(live_graph_only)}** files.")
w(f"- Reachable once subprocess/path-literal launches are added: **{len(live)}** files "
  f"({len(live) - len(live_graph_only)} files, {100*(len(live)-len(live_graph_only))//max(len(live),1)}% of the live set, are invisible to a plain code graph).")
w(f"- Plus laptop-only orchestrators (run_full_raceday*.py): +{len(live_plus_laptop) - len(live)} files.\n")
w("| class | files | share |\n|---|---|---|")
for c, n in cnt.most_common():
    w(f"| {c} | {n} | {100*n//len(PY)}% |")
w("\nPer folder:\n\n| folder | LIVE | LAPTOP_ONLY | TEST_ONLY | UNPLUGGED | ARCHIVE/DOCS/RESEARCH | TEST |\n|---|---|---|---|---|---|---|")
for k, v in sorted(top.items(), key=lambda kv: -sum(kv[1].values()))[:10]:
    w(f"| {k} | {v['LIVE']} | {v['LAPTOP_ONLY']} | {v['TEST_ONLY']} | {v['UNPLUGGED']} | {v['ARCHIVE_DOCS_RESEARCH']} | {v['TEST']} |")

unp = [p for p, c in cls.items() if c == "UNPLUGGED"]
w(f"\n## B. Unplugged: nothing launches, imports or calls these ({len(unp)} files, {sum(loc(p) for p in unp)} lines)\n")
w("Largest, with days since last edit:\n\n| lines | days | file |\n|---|---|---|")
for p in sorted(unp, key=lambda p: -loc(p))[:25]:
    w(f"| {loc(p)} | {age(p)} | `{p}` |")
w("\nBuilt or edited in the last 45 days but still unplugged (new features nobody wired in):\n\n| days | lines | file |\n|---|---|---|")
for p in sorted([p for p in unp if age(p) <= 45], key=age)[:25]:
    w(f"| {age(p)} | {loc(p)} | `{p}` |")

w("\n### B2. The unplugged files by area and by age\n")
def bucket(p):
    a = age(p)
    return "edited <=45d" if a <= 45 else ("46-180d" if a <= 180 else ("181d+" if a < 999 else "no 2026 edit"))
areas = collections.defaultdict(lambda: collections.Counter())
arealoc = collections.Counter()
for p in unp:
    area = "/".join(p.split("/")[:2]) if p.count("/") >= 1 else p
    areas[area][bucket(p)] += 1
    areas[area]["files"] += 1
    arealoc[area] += loc(p)
w("| area | files | lines | edited <=45d | 46-180d | 181d+ | no 2026 edit |\n|---|---|---|---|---|---|---|")
for area, c in sorted(areas.items(), key=lambda kv: -arealoc[kv[0]])[:16]:
    w(f"| {area} | {c['files']} | {arealoc[area]} | {c['edited <=45d']} | {c['46-180d']} | {c['181d+']} | {c['no 2026 edit']} |")
tot = collections.Counter(bucket(p) for p in unp)
w(f"\nAll unplugged: {tot['edited <=45d']} edited in the last 45 days, {tot['46-180d']} in 46-180 days, {tot['181d+']} older, {tot['no 2026 edit']} untouched all year.")

w("\n## C. Left-behind experiments\n")
arch = [p for p, c in cls.items() if c == "ARCHIVE_DOCS_RESEARCH"]
w(f"- archive/docs/research Python: {len(arch)} files. Live files that import or launch something in them (should be none):")
bad = [(a, b) for a in live for b in (graph_edges.get(a, set()) | text_edges.get(a, set())) if b.startswith(("archive/", "docs/", "research/"))]
for a, b in bad[:15]:
    w(f"  - `{a}` -> `{b}`")
if not bad:
    w("  - none")
dup = {b: v for b, v in by_base.items() if len(v) > 1 and not b.startswith("__")}
w(f"- Same file name in more than one place: {len(dup)} names, e.g. " + ", ".join(f"`{k}` x{len(v)}" for k, v in sorted(dup.items(), key=lambda kv: -len(kv[1]))[:8]))

w("\n## D. Hard-law checks, restricted to LIVE files\n")
patterns = {
    # credential reads / the API host / the client module: real use, not field names that merely contain the words
    "Racing API (decommissioned): reads credentials or calls the host": r"RACING_API_(USERNAME|PASSWORD|BASE_URL)|api\.theracingapi\.com|racing_api_client",
    "Telegram send": r"api\.telegram\.org|sendMessage|send_telegram",
    "gate bypass / override flag": r"--min-coverage[\"',\s]+0|allow[-_]partial|--skip-gate|min_coverage\s*=\s*0",
}
for name, rx in patterns.items():
    hits = []
    for p in sorted(live):
        raw = open(p, encoding="utf-8", errors="replace").read() if os.path.exists(p) else ""
        code = "\n".join(l for l in raw.split("\n") if not l.lstrip().startswith("#"))
        n = len(re.findall(rx, code))
        if n:
            flag = bool(re.search(r"no[-_]?notify|no[-_]?telegram|notify_enabled|notifications_enabled|NOTIFY", code))
            sample = next((l.strip()[:110] for l in code.split("\n") if re.search(rx, l)), "")
            hits.append((p, n, flag, sample))
    w(f"\n**{name}**: {len(hits)} live files\n")
    for p, n, has_flag, sample in sorted(hits, key=lambda x: -x[1])[:14]:
        extra = f", has a no-notify/no-telegram switch: {'yes' if has_flag else 'NO'}" if "Telegram" in name else ""
        w(f"- `{p}` ({n}{extra}): `{sample}`")

w("\n## E. Deployed services that do not run `main`\n")
w("| service | branch | start | exists on main? |\n|---|---|---|---|")
for svc, br, start, path in [
    ("velo-shadow-lab", "shadow-lab", "scripts/shadow_lab.py", "scripts/shadow_lab.py"),
    ("ingestion-spine (public HTTP)", "feature/v10-launch", "workers/ingestion_spine (uvicorn)", "workers/ingestion_spine/main.py"),
    ("velo-daily-ingestion", "(none set)", "workers/daily_pipeline.py", "workers/daily_pipeline.py"),
]:
    w(f"| {svc} | {br} | `{start}` | {'yes' if path in PYSET or os.path.exists(path) else 'NO'} |")

w("\n## F. Branches carrying work that is not on origin/main\n")
refs = sh("git for-each-ref --format='%(refname:short)|%(committerdate:short)' refs/heads refs/remotes/origin").split("\n")
rows = []
for r in refs:
    if "|" not in r:
        continue
    name, d = r.split("|")
    if name in ("origin/main", "main", "origin/HEAD", "origin"):
        continue
    n = sh(f"git rev-list --count origin/main..{name!r}".replace("'", "")).strip()
    if n.isdigit() and int(n) > 0:
        rows.append((int(n), d, name))
rows.sort(reverse=True)
w(f"{len(rows)} branches have commits not on origin/main. Top 20 by size:\n\n| commits ahead | last commit | branch |\n|---|---|---|")
for n, d, name in rows[:20]:
    w(f"| {n} | {d} | `{name}` |")

w("\n## G. Live code with no test mentioning it\n")
live_nt = [p for p in live if p not in test_refs and not p.startswith(("tests/",))]
w(f"{len(live_nt)} of {len(live)} live files are not mentioned by any test ({100*len(live_nt)//max(len(live),1)}%). Largest 20:\n\n| lines | file |\n|---|---|")
for p in sorted(live_nt, key=lambda p: -loc(p))[:20]:
    w(f"| {loc(p)} | `{p}` |")

open(OUT, "w", encoding="utf-8").write("\n".join(L) + "\n")
# ---- per-file ledger (one row per tracked .py): the evidence a reviewer needs to give a verdict ----
import csv
if len(sys.argv) > 2:
    with open(sys.argv[2], "w", newline="", encoding="utf-8") as fh:
        wr = csv.writer(fh)
        wr.writerow(["path", "area", "class", "lines", "last_edit", "days_since_edit", "commits_2026",
                     "last_commit_subject", "live_via", "touched_by_tests", "named_in_runbook", "production_root"])
        for p in sorted(PY):
            via = "graph" if p in live_graph_only else ("launch/path-literal" if p in live else "")
            wr.writerow([p, "/".join(p.split("/")[:2]) if p.count("/") else p, cls[p], loc(p), last.get(p, ""),
                         age(p) if p in last else "", ncommits.get(p, 0), (subject.get(p, "") or "")[:90], via,
                         int(p in test_refs), int(p in doc_refs), int(p in ROOTS)])
    print("ledger written:", sys.argv[2])
print("report written:", OUT)
print("PY files:", len(PY), "| live(graph only):", len(live_graph_only), "| live(+launches):", len(live), "| +laptop:", len(live_plus_laptop))
print(dict(cnt))
