# tests/test_e2e.py
"""E2E: uv run pytest tests/test_e2e.py -v -m e2e"""

import pytest
import tempfile
from pathlib import Path

pytestmark = pytest.mark.e2e


def test_e2e_pipeline():
    from src.config import load_config
    from src.pipeline import run_pipeline

    config = load_config(Path("config.yaml"))
    reqs = list(Path("requirements").glob("*.json"))
    pdfs = list(Path("passports").glob("*.pdf"))
    if not reqs or not pdfs:
        pytest.skip("No data")
    with tempfile.TemporaryDirectory() as d:
        run_pipeline(
            config, Path("requirements"), Path("passports"), Path(d), reqs[0].stem
        )
        xlsx_files = list(Path(d).glob("*.xlsx"))
        assert xlsx_files, "Pipeline не сгенерировал ни одного XLSX отчёта"
        for f in xlsx_files:
            assert f.stat().st_size > 0
