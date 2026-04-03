import os
from pathlib import Path


def test_config_loads_from_yaml():
    from src.config import load_config

    config = load_config(Path("config.yaml"))
    assert config.llm.api_base  # не пустой
    assert "extraction_primary" in config.models


def test_config_resolves_env_vars():
    from src.config import load_config

    os.environ["LLM_API_KEY"] = "test-key-123"
    try:
        config = load_config(Path("config.yaml"))
        assert config.llm.api_key == "test-key-123"
    finally:
        os.environ.pop("LLM_API_KEY", None)


def test_config_models_all_stages_present():
    from src.config import load_config

    config = load_config(Path("config.yaml"))
    required_stages = [
        "extraction_primary",
        "extraction_fallback",
        "verification",
        "judge_numeric",
        "judge_semantic",
    ]
    for stage in required_stages:
        assert stage in config.models, f"Missing: {stage}"
