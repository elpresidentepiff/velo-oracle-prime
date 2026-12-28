"""Tests for scripts/audit/gitnexus_reachability_audit.py.

Each test pins one rule of the audit, and each rule exists because getting it wrong gave a wrong
answer on 2026-12-23.  Read these alongside the module docstring: they are the shortest
explanation of what the audit counts as "live", "a launch" and "unplugged".

None of these tests need GitNexus: the graph is faked, so the suite runs anywhere.
"""
import csv
import datetime
import json
import subprocess

import pytest

from scripts.audit import gitnexus_reachability_audit as audit

PYSET = {
    "app/main.py",
    "scripts/ops/worker_job.py",
    "scripts/ops/unique_helper_name.py",
    "src/a/shared_utilities.py",
    "src/b/shared_utilities.py",
}
BY_BASE = {
    "main.py": ["app/main.py"],
    "worker_job.py": ["scripts/ops/worker_job.py"],
    "unique_helper_name.py": ["scripts/ops/unique_helper_name.py"],
    "shared_utilities.py": ["src/a/shared_utilities.py", "src/b/shared_utilities.py"],
}


# ---- Step 1: reading the graph ----------------------------------------------------------------

def test_parse_cypher_output_strips_colour_codes_and_returns_data_rows():
    table = "| af | bf |\n| --- | --- |\n| a.py | b.py |\n| c.py | d.py |"
    raw = "\x1b[32mloaded\x1b[0m\n" + json.dumps({"markdown": table, "row_count": 2}, indent=2)
    assert audit.parse_cypher_output(raw) == [["a.py", "b.py"], ["c.py", "d.py"]]


def test_parse_cypher_output_reports_a_cli_error():
    raw = json.dumps({"error": "no such table"}, indent=2)
    with pytest.raises(RuntimeError, match="no such table"):
        audit.parse_cypher_output(raw)


def test_parse_cypher_output_with_no_json_explains_the_likely_cause():
    # a CLI/index version mismatch or a missing index prints nothing usable, with no error code
    with pytest.raises(RuntimeError, match=r"gitnexus --version"):
        audit.parse_cypher_output("UNKNOWN")


# ---- Step 2: text launches the graph cannot see -----------------------------------------------

def test_python_string_literals_keep_launch_strings_but_drop_docstrings_and_comments():
    src = (
        '"""Module doc mentions scripts/ops/worker_job.py."""\n'
        "# comment mentions scripts/ops/unique_helper_name.py\n"
        "def f():\n"
        '    """Function doc mentions app/main.py."""\n'
        '    return subprocess.run(["python", "scripts/ops/real_launch.py"])\n'
    )
    text = audit.python_string_literals(src)
    assert "real_launch.py" in text
    assert "worker_job.py" not in text
    assert "unique_helper_name.py" not in text
    assert "app/main.py" not in text


def test_python_string_literals_fall_back_to_raw_text_when_the_file_does_not_parse():
    broken = 'subprocess.run(["python", "scripts/ops/worker_job.py"]\n'   # unclosed bracket
    assert audit.python_string_literals(broken) == broken


def test_launch_targets_finds_a_path_literal():
    src = 'subprocess.run(["python", "scripts/ops/worker_job.py"])\n'
    assert audit.launch_targets("app/main.py", src, PYSET, BY_BASE) == {"scripts/ops/worker_job.py"}


def test_launch_targets_finds_a_dash_m_module_in_a_shell_script():
    src = "#!/bin/sh\npython -m scripts.ops.worker_job --execute\n"
    assert audit.launch_targets("run.sh", src, PYSET, BY_BASE) == {"scripts/ops/worker_job.py"}


def test_launch_targets_finds_a_file_name_that_is_unique_in_the_repo():
    src = 'cmd = "unique_helper_name.py --flag"\n'
    assert audit.launch_targets("app/main.py", src, PYSET, BY_BASE) == {"scripts/ops/unique_helper_name.py"}


def test_launch_targets_ignores_a_file_name_shared_by_two_files():
    # two files called shared_utilities.py: guessing which one is meant would invent an edge
    assert audit.launch_targets("app/main.py", 'x = "shared_utilities.py"\n', PYSET, BY_BASE) == set()


def test_launch_targets_ignores_short_file_names_such_as_main_py():
    # the file-name rule needs 8+ characters, so "main.py" in a string is never treated as a launch
    assert audit.launch_targets("scripts/ops/worker_job.py", 'x = "main.py"\n', PYSET, BY_BASE) == set()


def test_launch_targets_ignores_a_file_mentioning_itself():
    src = 'p = "scripts/ops/worker_job.py"\n'
    assert audit.launch_targets("scripts/ops/worker_job.py", src, PYSET, BY_BASE) == set()


def test_a_name_in_a_python_comment_is_not_a_launch():
    src = "# TODO: wire in scripts/ops/worker_job.py later\nx = 1\n"
    assert audit.launch_targets("app/main.py", src, PYSET, BY_BASE) == set()


def test_a_name_in_a_shell_comment_is_not_a_launch_but_the_real_line_is():
    src = "# python scripts/ops/worker_job.py   (old way)\npython scripts/ops/unique_helper_name.py\n"
    assert audit.launch_targets("run.sh", src, PYSET, BY_BASE) == {"scripts/ops/unique_helper_name.py"}


# ---- Steps 3-5: walking and classifying --------------------------------------------------------

def test_reachable_follows_graph_and_text_edges_and_use_text_false_ignores_the_text_ones():
    graph = {"app/main.py": {"src/a/shared_utilities.py"}}
    text = {"app/main.py": {"scripts/ops/worker_job.py"}, "scripts/ops/worker_job.py": {"scripts/ops/unique_helper_name.py"}}
    assert audit.reachable({"app/main.py"}, graph, text, PYSET) == {
        "app/main.py", "src/a/shared_utilities.py", "scripts/ops/worker_job.py", "scripts/ops/unique_helper_name.py"}
    assert audit.reachable({"app/main.py"}, graph, text, PYSET, use_text=False) == {"app/main.py", "src/a/shared_utilities.py"}


def test_reachable_never_walks_into_tests_so_a_test_import_does_not_make_code_live():
    pyset = PYSET | {"tests/test_worker.py"}
    graph = {"app/main.py": {"tests/test_worker.py"}, "tests/test_worker.py": {"scripts/ops/worker_job.py"}}
    assert audit.reachable({"app/main.py"}, graph, {}, pyset) == {"app/main.py"}


def test_reachable_drops_a_root_that_is_not_a_tracked_file():
    # a stale root (service renamed, file deleted) must not crash or invent a live file
    assert audit.reachable({"gone/deleted.py"}, {}, {}, PYSET) == set()


@pytest.mark.parametrize("path, live, laptop, tests, docs, expected", [
    ("a.py", {"a.py"}, set(), {"a.py"}, {"a.py"}, "LIVE"),                       # live beats everything
    ("scripts/m.py", set(), set(), set(), {"scripts/m.py"}, "DOC_REFERENCED_MANUAL"),
    ("scripts/m.py", set(), set(), {"scripts/m.py"}, {"scripts/m.py"}, "TEST_ONLY"),   # a test claims it first
    ("scripts/l.py", set(), {"scripts/l.py"}, set(), set(), "LAPTOP_ONLY"),
    ("tests/test_x.py", set(), set(), set(), set(), "TEST"),
    ("archive/old.py", set(), set(), set(), set(), "ARCHIVE_DOCS_RESEARCH"),
    ("research/exp.py", set(), set(), {"research/exp.py"}, set(), "ARCHIVE_DOCS_RESEARCH"),
    ("scripts/t.py", set(), set(), {"scripts/t.py"}, set(), "TEST_ONLY"),
    ("scripts/o.py", set(), set(), set(), set(), "UNPLUGGED"),
])
def test_classify_first_matching_rule_wins(path, live, laptop, tests, docs, expected):
    assert audit.classify(path, live, live | laptop, tests, docs) == expected
    assert expected in audit.CLASSES


def test_an_archive_file_named_in_a_runbook_is_not_called_a_manual_tool():
    assert audit.classify("archive/old.py", set(), set(), set(), {"archive/old.py"}) == "ARCHIVE_DOCS_RESEARCH"


def test_age_bucket_edges():
    assert audit.age_bucket(0) == "edited <=45d"
    assert audit.age_bucket(45) == "edited <=45d"
    assert audit.age_bucket(46) == "46-180d"
    assert audit.age_bucket(180) == "46-180d"
    assert audit.age_bucket(181) == "181d+"
    assert audit.age_bucket(audit.NO_EDIT) == "no 2026 edit"


# ---- Whole run on a tiny real git repo (graph faked) -------------------------------------------

def _git(cwd, *args):
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", *args],
                   cwd=cwd, check=True, capture_output=True)


@pytest.fixture
def mini_repo(tmp_path, monkeypatch):
    files = {
        "app/main.py": 'import subprocess\nsubprocess.run(["python", "scripts/ops/worker_job.py"])\n',
        "src/lib/shared_helper.py": "VALUE = 1\n",
        "scripts/ops/worker_job.py": "print('job')\n",
        "scripts/ops/manual_tool_script.py": "print('manual')\n",
        "scripts/ops/orphan_experiment.py": "print('nobody calls me')\n",
        "scripts/ops/tested_only_thing.py": "print('tests only')\n",
        "archive/old_run_script.py": "print('old')\n",
        "tests/test_things.py": "from scripts.ops.tested_only_thing import x\n",
        "docs/current/RUNBOOK.md": "Run `scripts/ops/manual_tool_script.py` by hand on Mondays.\n",
    }
    for rel, body in files.items():
        f = tmp_path / rel
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(body, encoding="utf-8")
    _git(tmp_path, "init", "-q")
    _git(tmp_path, "add", "-A")
    _git(tmp_path, "commit", "-q", "-m", "first commit")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(audit, "ROOTS", {"app/main.py": "web"})
    monkeypatch.setattr(audit, "LAPTOP_ROOTS", set())
    monkeypatch.setattr(audit, "check_cli_version", lambda: "test")

    def fake_graph(query):
        if "count(f)" in query:
            return [["8"]]                                        # 8 of 8 tracked .py files indexed
        if "'IMPORTS'" in query:
            return [["app/main.py", "src/lib/shared_helper.py"]]  # the one edge a code graph can see
        return []
    monkeypatch.setattr(audit, "graph_rows", fake_graph)
    return tmp_path


def test_build_audit_classifies_a_small_repo_end_to_end(mini_repo):
    a = audit.build_audit(since="2000-01-01", today=datetime.date.today())
    assert a.cls["app/main.py"] == "LIVE"
    assert a.cls["src/lib/shared_helper.py"] == "LIVE"                 # via the graph
    assert a.cls["scripts/ops/worker_job.py"] == "LIVE"                # via a path literal only
    assert "scripts/ops/worker_job.py" not in a.live_graph_only        # ...which the graph alone misses
    assert a.cls["scripts/ops/manual_tool_script.py"] == "DOC_REFERENCED_MANUAL"
    assert a.cls["scripts/ops/tested_only_thing.py"] == "TEST_ONLY"
    assert a.cls["scripts/ops/orphan_experiment.py"] == "UNPLUGGED"
    assert a.cls["archive/old_run_script.py"] == "ARCHIVE_DOCS_RESEARCH"
    assert a.cls["tests/test_things.py"] == "TEST"


def test_the_report_and_ledger_are_complete_and_repeatable(mini_repo, tmp_path):
    a = audit.build_audit(since="2000-01-01", today=datetime.date.today())
    report = audit.render_report(a)
    for heading in ("## A.", "## B.", "## C.", "## D.", "## E.", "## F.", "## G."):
        assert heading in report
    assert "`scripts/ops/orphan_experiment.py`" in report                    # the unplugged file is listed
    assert audit.render_report(a) == report                                  # same input, same text

    ledger = tmp_path / "ledger.csv"
    audit.write_ledger(a, str(ledger))
    rows = list(csv.DictReader(ledger.open(encoding="utf-8")))
    window_col = "commits_since_2000-01-01"          # a non-default --since renames both commit columns
    assert list(rows[0].keys()) == [c.replace("2026", "since_2000-01-01") for c in audit.LEDGER_COLUMNS]
    assert len(rows) == 8                                                    # one row per tracked .py file
    by_path = {r["path"]: r for r in rows}
    assert by_path["scripts/ops/worker_job.py"]["live_via"] == "launch/path-literal"
    assert by_path["src/lib/shared_helper.py"]["live_via"] == "graph"
    assert by_path["app/main.py"]["production_root"] == "1"
    assert by_path["scripts/ops/manual_tool_script.py"]["named_in_runbook"] == "1"
    assert by_path["scripts/ops/orphan_experiment.py"]["touched_by_tests"] == "0"
    assert by_path["scripts/ops/orphan_experiment.py"][window_col] == "1"
    assert by_path["scripts/ops/orphan_experiment.py"]["last_commit_subject"] == "first commit"


def test_build_audit_aborts_when_the_index_holds_too_few_files(mini_repo, monkeypatch):
    # the 2026-12-23 failure: a too-small buffer pool dropped ~85% of the files and nothing complained
    monkeypatch.setattr(audit, "graph_rows", lambda q: [["1"]] if "count(f)" in q else [])
    with pytest.raises(SystemExit, match="ABORT: the index holds 1 of 8"):
        audit.build_audit(since="2000-01-01")


def test_build_audit_aborts_when_the_graph_has_no_edges(mini_repo, monkeypatch):
    monkeypatch.setattr(audit, "graph_rows", lambda q: [["8"]] if "count(f)" in q else [])
    with pytest.raises(SystemExit, match="no IMPORTS/CALLS edges"):
        audit.build_audit(since="2000-01-01")


def test_the_default_window_keeps_the_documented_ledger_header(mini_repo, tmp_path):
    a = audit.build_audit(since=audit.DEFAULT_SINCE, today=datetime.date.today())
    ledger = tmp_path / "ledger.csv"
    audit.write_ledger(a, str(ledger))
    assert ledger.read_text(encoding="utf-8").splitlines()[0].split(",") == audit.LEDGER_COLUMNS


def test_a_custom_history_window_is_named_in_the_ledger_header(mini_repo, tmp_path):
    a = audit.build_audit(since="2000-01-01", today=datetime.date.today())
    ledger = tmp_path / "ledger.csv"
    audit.write_ledger(a, str(ledger))
    header = ledger.read_text(encoding="utf-8").splitlines()[0].split(",")
    assert "commits_since_2000-01-01" in header and "focused_commits_since_2000-01-01" in header
    assert "commits_2026" not in header and "focused_commits_2026" not in header


def test_bulk_commits_do_not_count_as_focused_work(tmp_path, monkeypatch):
    # one commit that touches 25 files (a logging sweep), then one commit that edits a single file
    for i in range(25):
        f = tmp_path / f"scripts/ops/job_{i:02d}_long_name.py"
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text("x = 1\n", encoding="utf-8")
    _git(tmp_path, "init", "-q")
    _git(tmp_path, "add", "-A")
    _git(tmp_path, "commit", "-q", "-m", "chore: sweep all files")
    (tmp_path / "scripts/ops/job_03_long_name.py").write_text("x = 2\n", encoding="utf-8")
    _git(tmp_path, "add", "-A")
    _git(tmp_path, "commit", "-q", "-m", "fix: real change to job 03")
    monkeypatch.chdir(tmp_path)
    last, subject, ncommits, focused, last_focused = audit.git_history("2000-01-01")
    assert ncommits["scripts/ops/job_03_long_name.py"] == 2          # both commits touched it
    assert focused["scripts/ops/job_03_long_name.py"] == 1           # only the single-file one is work
    assert subject["scripts/ops/job_03_long_name.py"] == "fix: real change to job 03"
    assert ncommits["scripts/ops/job_07_long_name.py"] == 1
    assert focused["scripts/ops/job_07_long_name.py"] == 0           # swept, never worked on
    assert "scripts/ops/job_07_long_name.py" not in last_focused


def test_the_ledger_carries_the_focused_columns(mini_repo, tmp_path):
    a = audit.build_audit(since="2000-01-01", today=datetime.date.today())
    ledger = tmp_path / "ledger.csv"
    audit.write_ledger(a, str(ledger))
    row = next(r for r in csv.DictReader(ledger.open(encoding="utf-8"))
               if r["path"] == "scripts/ops/orphan_experiment.py")
    assert row["focused_commits_since_2000-01-01"] == "1"            # the mini repo's only commit is small
    assert row["last_focused_edit"] == a.last_focused["scripts/ops/orphan_experiment.py"] != ""


def test_launch_edges_say_how_strong_each_signal_is():
    src = ('a = "scripts/ops/worker_job.py"\n'          # a path: strong
           'b = "python -m scripts.ops.unique_helper_name"\n'   # a module: strong
           'p = "main_other_tool.py"\n')                         # exactly a bare name (a path-join segment): weak
    pyset = PYSET | {"tools/main_other_tool.py"}
    by_base = {**BY_BASE, "main_other_tool.py": ["tools/main_other_tool.py"]}
    assert audit.launch_edges("app/main.py", src, pyset, by_base) == {
        "scripts/ops/worker_job.py": "path",
        "scripts/ops/unique_helper_name.py": "module",
        "tools/main_other_tool.py": "name",
    }


def test_a_path_beats_a_bare_name_for_the_same_target():
    src = 'x = "scripts/ops/worker_job.py"\ny = "worker_job.py"\n'
    assert audit.launch_edges("app/main.py", src, PYSET, BY_BASE) == {"scripts/ops/worker_job.py": "path"}


def test_a_file_reachable_only_by_a_name_match_is_marked_in_the_ledger(tmp_path, monkeypatch):
    files = {
        "app/main.py": 'MESSAGE = "script archived_tool_script.py is disabled"\nSEGMENT = "exact_name_script.py"\n',
        "archive/old_stuff/archived_tool_script.py": "print('old')\n",
        "archive/old_stuff/exact_name_script.py": "print('old')\n",
        "scripts/ops/real_launch_script.py": "print('x')\n",
    }
    files["app/main.py"] += 'import subprocess\nsubprocess.run(["python", "scripts/ops/real_launch_script.py"])\n'
    for rel, body in files.items():
        f = tmp_path / rel
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(body, encoding="utf-8")
    _git(tmp_path, "init", "-q")
    _git(tmp_path, "add", "-A")
    _git(tmp_path, "commit", "-q", "-m", "init")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(audit, "ROOTS", {"app/main.py": "web"})
    monkeypatch.setattr(audit, "LAPTOP_ROOTS", set())
    monkeypatch.setattr(audit, "check_cli_version", lambda: "test")
    monkeypatch.setattr(audit, "graph_rows", lambda q: [["4"]] if "count(f)" in q else [["app/main.py", "scripts/ops/real_launch_script.py"]])
    a = audit.build_audit(since="2000-01-01", today=datetime.date.today())
    ledger = tmp_path / "ledger.csv"
    audit.write_ledger(a, str(ledger))
    via = {r["path"]: r["live_via"] for r in csv.DictReader(ledger.open(encoding="utf-8"))}
    assert via["scripts/ops/real_launch_script.py"] == "graph"
    assert via["archive/old_stuff/exact_name_script.py"] == "name-match-only"   # the literal is exactly the name
    assert via["archive/old_stuff/archived_tool_script.py"] == ""               # a sentence mentioning it is not a launch
    report = audit.render_report(a)
    assert "file-name match only" in report                       # section C flags the archive edge as probably a message
    assert "ONLY through a bare file-name match" in report


@pytest.mark.parametrize("literal, is_launch", [
    ("unique_helper_name.py", True),                              # a path-join segment or argv element
    ("unique_helper_name.py --execute", True),                   # a command line starting with the name
    ("python unique_helper_name.py --date 2026-12-23", True),
    ("python3 -u unique_helper_name.py", True),
    ("run unique_helper_name.py first", False),                  # advice in a message
    ("see unique_helper_name.py for details", False),
    ("sigma-daily script (unique_helper_name.py) is archived/disabled.", False),
    ("PDF saved but unique_helper_name.py not found", False),
    ("app/agents/unique_helper_name.py", False),                 # a path into a folder that does not hold the file
])
def test_a_bare_file_name_counts_only_in_launch_shaped_literals(literal, is_launch):
    src = f"x = {literal!r}\n"
    edges = audit.launch_edges("app/main.py", src, PYSET, BY_BASE)
    assert (edges == {"scripts/ops/unique_helper_name.py": "name"}) is is_launch
    if not is_launch:
        assert edges == {}


def test_a_blocklist_of_quarantined_paths_does_not_make_them_live():
    # app/core/safety_guards.py style: a list of forbidden module paths. The files live under quarantine/.
    src = 'FORBIDDEN = ["app/agents/betfair_execution_agent.py", "app/agents/betfair_trading_agents.py"]\n'
    pyset = {"app/core/safety_guards.py", "quarantine/app/agents/betfair_execution_agent.py",
             "quarantine/app/agents/betfair_trading_agents.py"}
    by_base = {"betfair_execution_agent.py": ["quarantine/app/agents/betfair_execution_agent.py"],
               "betfair_trading_agents.py": ["quarantine/app/agents/betfair_trading_agents.py"]}
    assert audit.launch_edges("app/core/safety_guards.py", src, pyset, by_base) == {}


def test_an_unparsable_python_file_keeps_the_lenient_name_rule():
    broken = 'run unique_helper_name.py now (\n'                  # does not parse: do not hide a possible launch
    assert audit.launch_edges("app/main.py", broken, PYSET, BY_BASE) == {"scripts/ops/unique_helper_name.py": "name"}


def test_quarantine_is_never_traversed_into_and_never_live():
    # the graph links `from app.services.model_manager import x` to quarantine/app/services/model_manager.py by name
    pyset = {"app/main.py", "quarantine/app/services/model_manager.py", "src/helper_module.py"}
    graph = {"app/main.py": {"quarantine/app/services/model_manager.py", "src/helper_module.py"},
             "quarantine/app/services/model_manager.py": {"src/helper_module.py"}}
    assert audit.reachable({"app/main.py"}, graph, {}, pyset) == {"app/main.py", "src/helper_module.py"}
    assert audit.classify("quarantine/app/old.py", set(), set(), set(), {"quarantine/app/old.py"}) == "ARCHIVE_DOCS_RESEARCH"


def test_dangling_imports_finds_moved_modules_and_separates_lazy_from_module_level(tmp_path, monkeypatch):
    files = {
        "app/main.py": ("import os\nimport json\nfrom app.core import settings\n"
                        "from app.gone_module import crash_on_import\n"
                        "def handler():\n"
                        "    from app.services.model_manager import get_model_manager\n"
                        "    import app.core.settings\n"
                        "    return get_model_manager\n"),
        "app/core/__init__.py": "",
        "app/core/settings.py": "X = 1\n",
        "quarantine/app/services/model_manager.py": "def get_model_manager(): pass\n",
    }
    for rel, body in files.items():
        f = tmp_path / rel
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(body, encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    audit.clear_caches()
    found = audit.dangling_imports(["app/main.py"], list(files))
    assert found == [
        ("app/main.py", "app.gone_module", 4, True),                 # module level: crashes on import
        ("app/main.py", "app.services.model_manager", 6, False),     # lazy: only the quarantine copy exists
    ]


def test_the_report_has_a_dangling_imports_section(mini_repo):
    a = audit.build_audit(since="2000-01-01", today=datetime.date.today())
    report = audit.render_report(a)
    assert "## H. Imports in LIVE code that do not resolve to a file" in report
    assert "None." in report.split("## H.")[1]                       # the mini repo has none

