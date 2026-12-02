"""Issue #76: the GX workflow must fail when GX validation does not actually run.

The workflow previously had `continue-on-error: true` and treated pytest exit 5
("no tests collected") as success. With GX absent, that produced a green check
while nothing was validated. These assertions keep the loopholes closed.
"""

from pathlib import Path

WORKFLOW = Path(__file__).parents[1] / ".github" / "workflows" / "gx-validate.yml"


def _text() -> str:
    return WORKFLOW.read_text(encoding="utf-8")


def _active_text() -> str:
    """Workflow content with comment lines removed; comments may name the old loopholes."""
    return "\n".join(line for line in _text().splitlines() if not line.lstrip().startswith("#"))


def test_gx_workflow_cannot_swallow_a_failed_or_empty_run() -> None:
    text = _active_text()
    assert "continue-on-error" not in text
    assert "-eq 5" not in text
    assert "set +e" not in text


def test_gx_workflow_installs_a_pinned_gx_on_the_locked_python() -> None:
    text = _text()
    assert "great_expectations==1.25.0" in text
    assert 'python-version: "3.12"' in text


def test_gx_workflow_runs_the_gx_test_file_and_keeps_evidence() -> None:
    text = _text()
    assert "tests/test_gx_validation.py" in text
    assert "--junitxml=gx-validation.xml" in text
    assert "if-no-files-found: warn" in text
