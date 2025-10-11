import asyncio
import argparse
import logging
import os
from pathlib import Path

try:
    from dotenv import load_dotenv
except Exception:
    load_dotenv = None


def setup_logging(debug: bool) -> None:
    level = logging.DEBUG if debug else logging.INFO
    logging.basicConfig(
        level=level,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )


def ensure_directories(output_csv: str) -> None:
    Path(output_csv).parent.mkdir(parents=True, exist_ok=True)


async def run_monitor(channel: str, output_csv: str) -> None:
    # Импорт внутри функции, чтобы изоляция зависимостей не мешала запуску
    # Используем локальный импорт без относительного пути для запуска через `python bot_new_version/main.py`
    from bullish_calls_monitor import BullishCallsMonitor

    monitor = BullishCallsMonitor(channel_username=channel, output_csv=output_csv)
    await monitor.start()


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Sol Sniper Bot (new version)")
    parser.add_argument("--debug", "-d", action="store_true", help="Включить подробное логирование")
    parser.add_argument(
        "--channel",
        "-c",
        default="BullishCallsPremium",
        help="Юзернейм телеграм-канала для мониторинга",
    )
    parser.add_argument(
        "--output",
        "-o",
        default=str(Path("data/bullish_calls.csv")),
        help="Путь к CSV файлу для записи",
    )
    return parser.parse_args()


def load_env():
    # Загружаем .env если доступна библиотека
    if load_dotenv:
        env_path = Path(__file__).resolve().parent / ".env"
        if env_path.exists():
            load_dotenv(env_path)
        else:
            load_dotenv()  # fallback: загрузить из корня


def main():
    args = parse_args()
    setup_logging(debug=args.debug)
    load_env()

    logging.info("Starting Sol Sniper Bot (new version)")
    logging.info(f"Monitoring channel: {args.channel}")

    ensure_directories(args.output)

    try:
        asyncio.run(run_monitor(channel=args.channel, output_csv=args.output))
    except KeyboardInterrupt:
        logging.info("Stopped by user")
    except Exception as e:
        logging.exception(f"Fatal error: {e}")


if __name__ == "__main__":
    main()