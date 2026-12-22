import runpy
from pathlib import Path


def test_documented_first_use_example_runs_without_provider_access(capsys):
    example = Path(__file__).parents[1] / "examples" / "first_use.py"
    namespace = runpy.run_path(str(example), run_name="quotaweave_first_use_test")
    namespace["main"]()

    output = capsys.readouterr().out
    assert "Mocked admin check: success" in output
    assert "Configured limit only: unknown" in output
    assert "Recent response headers: available" in output
    assert "Old response headers: stale" in output
