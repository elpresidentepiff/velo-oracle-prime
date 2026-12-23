#!/usr/bin/env python3
"""Move manifest: everything the LIVE code needs, read from the code itself.

THE QUESTION IT ANSWERS
    If VELO had to be stood up somewhere else (a new host, a new account, an investor's data room), what exactly
    does the running system depend on?  The answer is derived from the live files named in the audit ledger, so it
    cannot drift away from the code the way a hand-written list does.

WHAT IT EXTRACTS (static: it parses source with `ast`; it never imports or runs any VELO code)
    * env var NAMES the live files read (os.getenv, os.environ.get, os.environ[...]); never values
    * database tables the live files mention (a string literal that equals a known table name)
    * outside hosts named in URL literals
    * model / artifact files named in string literals, with whether they exist and their size
    * each file's role (first sentence of its module docstring)

INPUTS    the audit ledger CSV (scripts/audit/gitnexus_reachability_audit.py writes it) and a text file of table names
OUTPUTS   a markdown manifest and a CSV (one row per live file); read-only otherwise

WHAT IT CANNOT SEE: names built at run time (an env var named by a variable, a table chosen by a parameter), and
anything configured only in a dashboard (Railway schedules, secrets).  Those are listed by hand in the truth file.
"""
import argparse
import ast
import collections
import csv
import os
import re
import sys

URL_RE = re.compile(r"https?://([A-Za-z0-9._-]+)")
MODEL_RE = re.compile(r"(?:^|/)(models/[A-Za-z0-9_./-]+\.(?:pkl|joblib|json|csv|txt))")
MODEL_SUFFIXES = (".pkl", ".joblib")
IGNORED_HOSTS = {"localhost", "127.0.0.1", "0.0.0.0", "example.com", "www.w3.org"}


def first_sentence(doc):
    """First sentence of a docstring, whitespace collapsed, capped for a table cell."""
    text = " ".join((doc or "").split())
    cut = re.search(r"(?<=[.!?])\s", text)
    return (text[: cut.start()] if cut else text)[:140]


def env_names(tree):
    """Names passed as a literal first argument to os.getenv / os.environ.get / os.environ[...]."""
    names = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and node.args and isinstance(node.args[0], ast.Constant) \
                and isinstance(node.args[0].value, str):
            f = node.func
            target = ""
            if isinstance(f, ast.Attribute):
                owner = f.value
                if f.attr == "getenv" and isinstance(owner, ast.Name) and owner.id in ("os", "_os"):
                    target = node.args[0].value
                if f.attr == "get" and isinstance(owner, ast.Attribute) and owner.attr == "environ":
                    target = node.args[0].value
            elif isinstance(f, ast.Name) and f.id == "getenv":
                target = node.args[0].value
            if target:
                names.add(target)
        elif isinstance(node, ast.Subscript) and isinstance(node.value, ast.Attribute) \
                and node.value.attr == "environ" and isinstance(node.slice, ast.Constant) \
                and isinstance(node.slice.value, str):
            names.add(node.slice.value)
    return names


def string_literals(tree):
    """All string constants except docstrings."""
    docs = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)) and node.body:
            first = node.body[0]
            if isinstance(first, ast.Expr) and isinstance(getattr(first, "value", None), ast.Constant):
                docs.add(id(first.value))
    return [n.value for n in ast.walk(tree)
            if isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in docs]


def model_index(root="."):
    """{name: [paths]}: every directory name and model-file name under models/, so a literal such as
    "sqpe_v17" or "sqpe_v17.pkl" (live code builds paths in pieces) can be tied to the real file."""
    index = collections.defaultdict(list)
    base = os.path.join(root, "models")
    for folder, dirs, files in os.walk(base):
        rel = os.path.relpath(folder, root).replace(os.sep, "/")
        for d in dirs:
            index[d].append(f"{rel}/{d}")
        for f in files:
            if f.endswith(MODEL_SUFFIXES):
                index[f].append(f"{rel}/{f}")
    return index


def analyse_file(source, table_names, models_index=None):
    """Everything this manifest records about one file's source text."""
    tree = ast.parse(source)
    literals = string_literals(tree)
    tables = {lit.split(".", 1)[-1] if lit.startswith(("public.", "intelligence.")) else lit
              for lit in literals} & set(table_names)
    hosts = set()
    models = set()
    for lit in literals:
        for host in URL_RE.findall(lit):
            if host not in IGNORED_HOSTS:
                hosts.add(host.lower())
        models.update(MODEL_RE.findall(lit))
        if models_index and lit in models_index and len(lit) >= 6:
            models.update(p for p in models_index[lit] if p.endswith(MODEL_SUFFIXES))
            if not lit.endswith(MODEL_SUFFIXES):          # a model folder name: take the model files inside it
                for folder in models_index[lit]:
                    models.update(f for f_name, paths in models_index.items() if f_name.endswith(MODEL_SUFFIXES)
                                  for f in paths if f.startswith(folder + "/"))
    return {"role": first_sentence(ast.get_docstring(tree)), "env": sorted(env_names(tree)),
            "tables": sorted(tables), "hosts": sorted(hosts), "models": sorted(models)}


def build(ledger_rows, table_names, root="."):
    """One record per LIVE file, plus the roll-ups."""
    records = []
    models_index = model_index(root)
    for row in ledger_rows:
        if row["class"] != "LIVE":
            continue
        path = os.path.join(root, row["path"])
        try:
            with open(path, encoding="utf-8", errors="replace") as fh:
                info = analyse_file(fh.read(), table_names, models_index)
        except (OSError, SyntaxError, ValueError):
            info = {"role": "(unreadable or unparsable)", "env": [], "tables": [], "hosts": [], "models": []}
        info.update({"path": row["path"], "area": row["area"], "lines": int(row["lines"] or 0),
                     "live_via": row.get("live_via", ""), "production_root": row.get("production_root", "0")})
        records.append(info)
    return records


def rollup(records, key):
    """name -> sorted list of files that mention it."""
    out = collections.defaultdict(list)
    for rec in records:
        for name in rec[key]:
            out[name].append(rec["path"])
    return {k: sorted(v) for k, v in sorted(out.items())}


def model_status(models, root="."):
    """(path, exists, size in bytes) for each model file named in live code."""
    rows = []
    for m in models:
        p = os.path.join(root, m)
        rows.append((m, os.path.exists(p), os.path.getsize(p) if os.path.isfile(p) else 0))
    return rows


def render(records, tables_known, root="."):
    env, tabs, hosts = rollup(records, "env"), rollup(records, "tables"), rollup(records, "hosts")
    models = model_status(sorted(rollup(records, "models")), root)
    lines = []
    w = lines.append
    w("# Move manifest: what the LIVE code depends on (generated; do not edit by hand)\n")
    w(f"Derived from {len(records)} live files ({sum(r['lines'] for r in records)} lines). Static parse only: "
      "run-time-built names and dashboard-only settings are not visible here.\n")
    w("## 1. Environment variable names read by live code (values are never read)\n")
    w("| name | read by (count) | example files |\n|---|---|---|")
    for name, files in env.items():
        w(f"| `{name}` | {len(files)} | {', '.join('`' + f.split('/')[-1] + '`' for f in files[:3])} |")
    w(f"\n## 2. Database tables mentioned by live code ({len(tabs)} of {len(tables_known)} tables in the project)\n")
    w("| table | files | example files |\n|---|---|---|")
    for name, files in sorted(tabs.items(), key=lambda kv: (-len(kv[1]), kv[0])):
        w(f"| `{name}` | {len(files)} | {', '.join('`' + f.split('/')[-1] + '`' for f in files[:3])} |")
    w("\n## 3. Outside hosts named in live code\n")
    w("| host | files |\n|---|---|")
    for name, files in hosts.items():
        w(f"| `{name}` | {len(files)} |")
    w("\n## 4. Model and artifact files reachable from live code, by folder\n")
    w("A folder name in a live file's string literal counts as a reference to the model files inside it. "
      "The per-file list is in the CSV.\n")
    w("| folder | model files | size | all present |\n|---|---|---|---|")
    groups = collections.defaultdict(lambda: [0, 0, True])
    for m, ok, size in models:
        g = groups[m.rsplit("/", 1)[0]]
        g[0] += 1
        g[1] += size
        g[2] = g[2] and ok
    for folder, (n, size, ok) in sorted(groups.items()):
        w(f"| `{folder}` | {n} | {size / 1048576:.1f} MB | {'yes' if ok else '**NO**'} |")
    w(f"\nTotal: {sum(g[0] for g in groups.values())} files, {sum(g[1] for g in groups.values()) / 1048576:.1f} MB.")
    w("\n## 5. Live files by area and role\n")
    by_area = collections.defaultdict(list)
    for rec in records:
        by_area[rec["area"]].append(rec)
    for area, recs in sorted(by_area.items(), key=lambda kv: -sum(r["lines"] for r in kv[1])):
        w(f"\n### {area} ({len(recs)} files, {sum(r['lines'] for r in recs)} lines)\n")
        for rec in sorted(recs, key=lambda r: r["path"]):
            root_flag = " **[production root]**" if rec["production_root"] == "1" else ""
            w(f"- `{rec['path']}`{root_flag}: {rec['role'] or '(no docstring)'}")
    return "\n".join(lines) + "\n"


def write_csv(records, path):
    with open(path, "w", newline="", encoding="utf-8") as fh:
        wr = csv.writer(fh)
        wr.writerow(["path", "area", "lines", "live_via", "production_root", "role", "env_vars", "tables", "hosts", "models"])
        for r in sorted(records, key=lambda r: r["path"]):
            wr.writerow([r["path"], r["area"], r["lines"], r["live_via"], r["production_root"], r["role"],
                         ";".join(r["env"]), ";".join(r["tables"]), ";".join(r["hosts"]), ";".join(r["models"])])


def main(argv=None):
    ap = argparse.ArgumentParser(description="Move manifest from the live files in an audit ledger (read-only).")
    ap.add_argument("ledger", help="file ledger CSV from gitnexus_reachability_audit.py")
    ap.add_argument("tables", help="text file of table names, whitespace separated (optionally schema.table)")
    ap.add_argument("out_md")
    ap.add_argument("out_csv")
    args = ap.parse_args(argv)
    with open(args.ledger, encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    with open(args.tables, encoding="utf-8") as fh:
        raw = fh.read().split()
    tables = sorted({t.split(".", 1)[-1] for t in raw})
    records = build(rows, tables)
    with open(args.out_md, "w", encoding="utf-8") as fh:
        fh.write(render(records, tables))
    write_csv(records, args.out_csv)
    print(f"manifest: {len(records)} live files, {len(rollup(records, 'env'))} env names, "
          f"{len(rollup(records, 'tables'))} tables, {len(rollup(records, 'hosts'))} hosts, "
          f"{len(rollup(records, 'models'))} model files")
    return 0


if __name__ == "__main__":
    sys.exit(main())
