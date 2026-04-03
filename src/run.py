# src/run.py
import argparse
import logging
from pathlib import Path
from src.config import load_config

logging.basicConfig(
    level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s"
)
logger = logging.getLogger(__name__)


def main():
    parser = argparse.ArgumentParser(
        description="Сравнение технических предложений поставщиков"
    )
    parser.add_argument("--position", type=str, help="Имя позиции (без .json)")
    parser.add_argument("--all", action="store_true", help="Все позиции")
    parser.add_argument(
        "--parse-tu", type=Path, help="Парсинг PDF с ТУ → JSON (без запуска pipeline)"
    )
    parser.add_argument("--tu", type=Path, help="Парсинг PDF с ТУ + запуск pipeline")
    parser.add_argument("--config", type=Path, default=Path("config.yaml"))
    parser.add_argument("--requirements-dir", type=Path, default=Path("requirements"))
    parser.add_argument("--passports-dir", type=Path, default=Path("passports"))
    parser.add_argument("--output-dir", type=Path, default=Path("output"))
    args = parser.parse_args()

    if not any([args.position, args.all, args.parse_tu, args.tu]):
        parser.error("Укажите --position, --all, --parse-tu или --tu")

    config = load_config(args.config)
    logger.info("Конфигурация загружена: api_base=%s", config.llm.api_base)

    if args.parse_tu or args.tu:
        pdf_path = args.parse_tu or args.tu
        if not pdf_path.exists():
            logger.error("Файл не найден: %s", pdf_path)
            return

        from src.llm_service import LLMService
        from src.tu import parse_tu_requirements

        service = LLMService(config)
        result_path = parse_tu_requirements(
            service=service,
            pdf_path=pdf_path,
            output_dir=args.requirements_dir,
            chunk_max_chars=config.pipeline.chunk_max_chars,
        )

        if result_path is None:
            logger.error("Не удалось извлечь требования из %s", pdf_path)
            return

        logger.info("JSON: %s", result_path)

        if args.parse_tu:
            return

        # --tu: запуск pipeline для сгенерированного JSON
        from src.pipeline import run_pipeline

        logger.info("Pipeline для: %s", result_path.stem)
        run_pipeline(
            config=config,
            requirements_dir=args.requirements_dir,
            passports_dir=args.passports_dir,
            output_dir=args.output_dir,
            position_name=result_path.stem,
        )
        return

    from src.pipeline import run_pipeline

    run_pipeline(
        config=config,
        requirements_dir=args.requirements_dir,
        passports_dir=args.passports_dir,
        output_dir=args.output_dir,
        position_name=args.position,
    )


if __name__ == "__main__":
    main()
