# src/tu/cache.py
"""Кеширование результатов парсинга ТУ."""

import hashlib
import json
from pathlib import Path
from typing import Any

PARSER_VERSION = "1"


def _cache_key(pdf_path: Path, config_models: dict[str, Any]) -> str:
    """SHA-256 от (содержимое PDF + PARSER_VERSION + имена моделей)."""
    pdf_bytes = pdf_path.read_bytes()
    model_names = sorted(
        f"{k}={v}" for k, v in config_models.items() if k.startswith("tu_")
    )
    key_material = pdf_bytes + f"|v{PARSER_VERSION}|{'|'.join(model_names)}".encode()
    return hashlib.sha256(key_material).hexdigest()[:16]


def _load_cache(cache_dir: Path, cache_hash: str) -> dict[str, Any] | None:
    cache_file = cache_dir / f"{cache_hash}_parsed.json"
    if cache_file.exists():
        with open(cache_file, encoding="utf-8") as f:
            return json.load(f)
    return None


def _save_cache(
    cache_dir: Path, cache_hash: str, data: Any, suffix: str = "parsed"
) -> None:
    cache_dir.mkdir(exist_ok=True)
    cache_file = cache_dir / f"{cache_hash}_{suffix}.json"
    with open(cache_file, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
