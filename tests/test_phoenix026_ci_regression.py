"""PHOENIX-026 regression test: CI workflow must fetch full history so origin/main is available."""

from pathlib import Path

ROOT = Path(__file__).parents[1]


def test_simulation_ci_workflow_fetches_full_history_for_origin_main():
    workflow = (ROOT / ".github/workflows/simulation-tests.yml").read_text(encoding="utf-8")
    assert "fetch-depth: 0" in workflow, (
        "simulation-tests.yml must set fetch-depth: 0 so git diff HEAD..origin/main "
        "in test_phoenix021_preservation.py has access to origin/main on GitHub Actions."
    )
