import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml
from dotenv import load_dotenv


@dataclass
class LLMConfig:
    api_base: str
    api_key: str
    default_max_retries: int = 2
    default_timeout: int = 120


@dataclass
class LangfuseConfig:
    host: str
    public_key: str
    secret_key: str


@dataclass
class PipelineConfig:
    # Максимальный размер чанка (символов) при постраничной обработке документа.
    # Страницы группируются в чанки в пределах этого лимита, каждый чанк —
    # отдельный LLM-вызов.
    chunk_max_chars: int = 15000


@dataclass
class ModelStageConfig:
    model: str
    temperature: float | None = None


@dataclass
class Config:
    llm: LLMConfig
    models: dict[str, ModelStageConfig]
    langfuse: LangfuseConfig
    pipeline: PipelineConfig


def _resolve_env_vars(text: str) -> str:
    def replacer(match: re.Match[str]) -> str:
        var_name = match.group(1)
        default = match.group(3)
        return os.environ.get(var_name, default or "")

    return re.sub(r"\$\{(\w+)(:-(.+?))?\}", replacer, text)


def _resolve_dict(raw_section: dict[str, Any]) -> dict[str, Any]:
    resolved: dict[str, Any] = {}
    for key, value in raw_section.items():
        if isinstance(value, str):
            resolved[key] = _resolve_env_vars(value)
        elif isinstance(value, dict):
            resolved[key] = _resolve_dict(value)
        else:
            resolved[key] = value
    return resolved


def load_config(config_path: Path) -> Config:
    load_dotenv()
    with open(config_path) as config_file:
        raw_config = yaml.safe_load(config_file)
    resolved_config = _resolve_dict(raw_config)

    models: dict[str, ModelStageConfig] = {}
    for stage, value in resolved_config["models"].items():
        if isinstance(value, str):
            models[stage] = ModelStageConfig(model=value)
        else:
            models[stage] = ModelStageConfig(**value)

    return Config(
        llm=LLMConfig(**resolved_config["llm"]),
        models=models,
        langfuse=LangfuseConfig(**resolved_config["langfuse"]),
        pipeline=PipelineConfig(**resolved_config["pipeline"]),
    )
