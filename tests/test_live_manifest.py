"""Tests for scripts/audit/live_manifest.py (the move manifest). Pure parsing: no VELO code is imported or run."""
import ast
import csv

from scripts.audit import live_manifest as lm

TABLES = ["velo_verdicts", "sigma_audits", "races"]


def test_env_names_finds_every_literal_read_form_and_never_values():
    src = (
        "import os\n"
        "from os import getenv\n"
        "a = os.getenv('ALPHA_ONE')\n"
        "b = os.environ.get('BETA_TWO', 'default-value-not-captured')\n"
        "c = os.environ['GAMMA_THREE']\n"
        "d = getenv('DELTA_FOUR')\n"
        "e = os.getenv(name_from_variable)\n"          # built at run time: invisible, by design
        "f = other.get('NOT_AN_ENV')\n"
    )
    assert lm.env_names(ast.parse(src)) == {"ALPHA_ONE", "BETA_TWO", "GAMMA_THREE", "DELTA_FOUR"}


def test_analyse_file_finds_tables_hosts_models_and_role():
    src = (
        '"""Builds the daily card. Second sentence is ignored."""\n'
        "T = 'velo_verdicts'\n"
        "U = 'public.sigma_audits'\n"
        "V = 'not_a_table'\n"
        "H = 'https://api.formfav.com/v1/x'\n"
        "L = 'http://localhost:8080/health'\n"
        "M = 'models/sqpe_v17/sqpe_v17.pkl'\n"
    )
    info = lm.analyse_file(src, TABLES)
    assert info["role"] == "Builds the daily card."
    assert info["tables"] == ["sigma_audits", "velo_verdicts"]
    assert info["hosts"] == ["api.formfav.com"]            # localhost is ignored
    assert info["models"] == ["models/sqpe_v17/sqpe_v17.pkl"]


def test_a_model_folder_name_in_code_resolves_to_the_files_inside_it(tmp_path):
    (tmp_path / "models" / "sqpe_v17").mkdir(parents=True)
    (tmp_path / "models" / "sqpe_v17" / "sqpe_v17.pkl").write_bytes(b"x" * 10)
    (tmp_path / "models" / "sqpe_v17" / "metadata.json").write_text("{}")
    index = lm.model_index(str(tmp_path))
    # live code builds the path in pieces: MODELS / "sqpe_v17" / "sqpe_v17.pkl"
    info = lm.analyse_file("a = 'sqpe_v17'\nb = 'sqpe_v17.pkl'\n", TABLES, index)
    assert info["models"] == ["models/sqpe_v17/sqpe_v17.pkl"]
    assert lm.model_status(info["models"], str(tmp_path)) == [("models/sqpe_v17/sqpe_v17.pkl", True, 10)]


def test_build_keeps_only_live_files_and_the_report_lists_their_needs(tmp_path):
    (tmp_path / "app").mkdir()
    (tmp_path / "app" / "main.py").write_text("'''Web app.'''\nimport os\nK = os.getenv('SUPABASE_URL')\nT = 'races'\n")
    (tmp_path / "app" / "dead.py").write_text("import os\nK = os.getenv('SHOULD_NOT_APPEAR')\n")
    rows = [
        {"path": "app/main.py", "area": "app/main.py", "class": "LIVE", "lines": "4", "live_via": "graph", "production_root": "1"},
        {"path": "app/dead.py", "area": "app/dead.py", "class": "UNPLUGGED", "lines": "2", "live_via": "", "production_root": "0"},
    ]
    records = lm.build(rows, TABLES, root=str(tmp_path))
    assert [r["path"] for r in records] == ["app/main.py"]
    md = lm.render(records, TABLES, root=str(tmp_path))
    assert "`SUPABASE_URL`" in md and "SHOULD_NOT_APPEAR" not in md
    assert "`races`" in md and "[production root]" in md
    out = tmp_path / "m.csv"
    lm.write_csv(records, str(out))
    row = next(csv.DictReader(out.open(encoding="utf-8")))
    assert row["env_vars"] == "SUPABASE_URL" and row["tables"] == "races"


def test_an_unparsable_live_file_is_recorded_not_fatal(tmp_path):
    (tmp_path / "broken.py").write_text("def (:\n")
    rows = [{"path": "broken.py", "area": "broken.py", "class": "LIVE", "lines": "1", "live_via": "graph", "production_root": "0"}]
    assert lm.build(rows, TABLES, root=str(tmp_path))[0]["role"] == "(unreadable or unparsable)"
