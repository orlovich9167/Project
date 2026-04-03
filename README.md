# Мульти-доменная система сравнения предложений поставщиков

Автоматически сравнивает PDF-паспорта поставщиков с JSON-требованиями заказчика и генерирует XLSX-отчёты с цветовым кодированием соответствия. Включает веб-интерфейс для загрузки документов, запуска анализа и просмотра результатов.

Система **домен-агностична** — работает с любыми категориями продукции (промышленное оборудование, медицина, электроника и т.д.) без хардкода. LLM определяет домен автоматически из названия позиции и атрибутов.

## Как это работает

Pipeline из 5 этапов:

0. **ТУ-парсинг** (опционально) — PDF с техническими условиями → JSON требований. Map-Reduce: OCR → chunked draft extraction → merge + dedup → review → self-verification.
1. **PDF Parsing** — постраничная классификация: PyMuPDF для born-digital страниц, Vision LLM для сканов и смешанных страниц. Перед extraction — LLM-сегментация документа на смысловые секции, чанки строятся по секциям с преамбулой (суммаризация + описание секции).
2. **Attribute Extraction** — извлечение характеристик через динамическую Pydantic-модель. Каскад: primary → retry (merge) → fallback (заполняет null/uncertain поля). Верификация по полному тексту документа. Source evidence: каждый атрибут содержит `quote` (дословная цитата), которая сверяется с текстом страниц.
3. **Two-Level Matching** — Level 1: детерминированные правила по типу атрибута (`match_select`, `match_range`, `match_multi_select`, `match_text_contains`, `match_number`); Level 2: LLM-judge при `None` или `mismatch`. Source evidence прокидывается в результаты матчинга.
4. **Report Generation** — XLSX-отчёт с цветовым кодированием (зелёный/жёлтый/красный).

### Type-based matching

| Тип | Extraction-поля | Matcher | Применение |
|-----|----------------|---------|-----------|
| `select` | `{slug}` | `match_select` | Выбор из списка (тип прибора, резьба) |
| `range` | `{slug}_min/_max/_unit` | `match_range` | Диапазоны (давление, температура) |
| `multiSelect` | `{slug}_list` | `match_multi_select` | Множественный выбор (среды, материалы) |
| `text` | `{slug}` | `match_text_contains` | Текстовые значения (производитель, ТУ) |
| `number` | `{slug}_values` + `_unit` | `match_number` | Числа с единицами (диаметр, масса) |

### Формула итогового балла

```
total = среднее по атрибутам со статусом ≠ not_found × 100%
```

Атрибуты без извлечённого значения (`not_found`) исключаются из расчёта. Рекомендация: ≥85% → «РЕКОМЕНДОВАН», ≥65% → «Допустим с оговорками», <65% → «Не соответствует».

## Требования

- Python 3.12+
- [uv](https://docs.astral.sh/uv/) — менеджер пакетов
- Node.js 18+ — для фронтенда (Vue 3)
- Docker и Docker Compose — для Langfuse
- API-ключ [polza.ai](https://polza.ai) (OpenAI-совместимый LLM-агрегатор)

## Установка

```bash
# Установить зависимости (все: dev + web)
uv sync --extra dev --extra web

# Собрать фронтенд
cd frontend && npm install && npm run build && cd ..

# Настроить окружение
cp .env.example .env

# Заполнить .env — см. раздел "Переменные окружения"
```

## Переменные окружения

| Переменная | Обязательная | Описание |
|------------|:---:|----------|
| `LLM_API_KEY` | да | Ключ API для LLM-вызовов (polza.ai) |
| `LLM_API_BASE` | нет | API endpoint (по умолчанию https://polza.ai/api/v1) |
| `LANGFUSE_PUBLIC_KEY` | нет | Публичный ключ Langfuse (получить в http://localhost:3000) |
| `LANGFUSE_SECRET_KEY` | нет | Секретный ключ Langfuse |
| `LANGFUSE_HOST` | нет | Хост Langfuse (по умолчанию http://localhost:3000) |

Langfuse-ключи нужны только для observability. Без них pipeline работает, но трейсинг отключается.

## Использование

### CLI

```bash
# Одна позиция (имя без .json)
uv run rn --position manometer_rosma_km22r

# Все позиции
uv run rn --all

# Парсинг PDF с техническими условиями → JSON в requirements/
uv run rn --parse-tu path/to/tu.pdf

# Парсинг ТУ + запуск pipeline
uv run rn --tu path/to/tu.pdf
```

### Подготовка данных

1. Положить JSON-требования заказчика в `requirements/` (например, `manometer.json`)
2. Положить PDF-паспорта поставщиков в `passports/`

Формат JSON-требований — произвольный, гарантированы только поля:
- `positionName` — название позиции
- `attributeRequirements[].name` — название атрибута
- `attributeRequirements[].type` — тип атрибута (`select`, `range`, `multiSelect`, `text`, `number`)

### Веб-интерфейс

```bash
# Запустить FastAPI-сервер
uv run uvicorn server.app:app

# Фронтенд (dev-режим, если не собран)
cd frontend && npm run dev
```

Веб-интерфейс: загрузка PDF и JSON, запуск анализа, отслеживание прогресса через SSE, просмотр отчётов в браузере, скачивание XLSX.

### Langfuse (мониторинг)

```bash
# Запустить Langfuse (Postgres + Redis + ClickHouse)
docker-compose up -d

# Открыть UI
open http://localhost:3000
```

Создайте проект в Langfuse UI, скопируйте ключи в `.env`.

## Конфигурация

Файл `config.yaml` — единый источник конфигурации:

- **Модели по этапам** — 10 стейджей: extraction primary/fallback, verification, judge numeric/semantic, OCR, TU segmentation/draft/dedup/review/verification
- **chunk_max_chars** — размер чанка для постраничной обработки

## Структура проекта

```
src/
├── run.py                    # CLI entry point
├── config.py                 # Конфигурация: YAML + env → dataclass-ы
├── llm_service.py            # Единая точка LLM-вызовов + Langfuse трейсинг
├── parsing/                  # PDF-парсинг (пакет)
│   ├── text.py               #   PyMuPDF: классификация страниц, текст + таблицы
│   └── ocr.py                #   Vision LLM OCR + кеширование
├── tu/                       # Парсинг ТУ → JSON (пакет)
│   ├── models.py             #   Pydantic-модели (DraftAttribute, ReviewResult и др.)
│   ├── dedup.py              #   Алгоритмическая дедупликация (TF-IDF, Union-Find)
│   ├── llm_dedup.py          #   LLM-дедупликация семантических дублей
│   ├── extraction.py         #   Сегментация документа + draft extraction
│   ├── merge.py              #   Merge draft results (AND-семантика)
│   ├── review.py             #   Review + corrections
│   ├── verification.py       #   Self-verification полноты JSON
│   ├── cache.py              #   Кеширование результатов
│   └── orchestrator.py       #   Оркестрация: parse_tu_requirements
├── extraction/               # Извлечение атрибутов из паспортов (пакет)
│   ├── models.py             #   Динамическая Pydantic-модель, slugify
│   ├── extract.py            #   Chunked extraction + merge
│   └── verify.py             #   Верификация + валидация source evidence
├── chunking.py               # LLM-сегментация на секции + чанки с преамбулой
├── confidence.py             # ConfidenceLevel(IntEnum): high/medium/low
├── matching/                 # Сопоставление (пакет)
│   ├── rules.py              #   Type-based правила (select/range/multi_select/text/number)
│   ├── judge.py              #   LLM-judge при неоднозначных случаях
│   └── scoring.py            #   calculate_total_score + рекомендация
├── report_generator.py       # XLSX-отчёт с цветовым кодированием
└── pipeline.py               # Оркестрация pipeline
server/
├── app.py                    # FastAPI: lifespan, CORS, роутеры, статика Vue
├── db.py                     # SQLite CRUD (WAL, aiosqlite)
├── tasks.py                  # Async runner + SSEBroker (pub/sub)
└── routes/
    ├── upload.py             # Загрузка PDF + JSON
    ├── process.py            # Запуск/статус задач
    ├── progress.py           # SSE-стрим прогресса
    └── report.py             # XLSX-отчёты + JSON + просмотр PDF
frontend/                     # Vue 3 + Vite: дашборд задач, просмотр отчётов
requirements/                 # JSON-требования заказчика
passports/                    # PDF-паспорта поставщиков
tu_cache/                     # Кеш ТУ-парсинга (по SHA-256 хешу PDF)
ocr_cache/                    # Кеш постраничного OCR (по SHA-256 хешу PDF)
output/                       # XLSX-отчёты + report_data.json
data/                         # Runtime: tasks.db + uploads/ (создаётся сервером)
config.yaml                   # Конфигурация моделей и pipeline
docker-compose.yaml           # Langfuse (dev)
docker/                       # Dockerfile + docker-compose.prod.yml
```

## Тестирование

```bash
# Unit-тесты (не требуют API-ключей)
uv run pytest -m "not smoke and not e2e"

# Smoke-тесты (проверка подключения к API)
uv run pytest -m smoke

# E2E тест (полный pipeline, требует API-ключи + данные в passports/)
uv run pytest -m e2e

# Линтер
uv run ruff check src/ tests/

# Проверка типов
uv run mypy src/ --ignore-missing-imports
```

## Технологии

- **Python 3.12+** / **uv** — управление зависимостями
- **LiteLLM** — унифицированный SDK для LLM-вызовов
- **instructor** — structured output через Pydantic (Mode.JSON)
- **Pydantic 2** — валидация и динамические модели
- **PyMuPDF** — парсинг PDF
- **openpyxl** — генерация XLSX
- **FastAPI** / **aiosqlite** — веб-сервер + SQLite (WAL)
- **Vue 3** / **Vite** — фронтенд
- **Langfuse** — observability и трейсинг LLM-вызовов
- **pytest** / **ruff** / **mypy** — тестирование и линтинг