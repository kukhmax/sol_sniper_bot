import os
import re
import csv
import asyncio
import logging
from pathlib import Path
from datetime import datetime

from typing import Dict, Optional

try:
    from dotenv import load_dotenv
except Exception:
    load_dotenv = None

from telethon import TelegramClient, events
from telethon.sessions import StringSession


def _ensure_csv(csv_path: str) -> None:
    path = Path(csv_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists():
        with path.open("w", newline="") as f:
            writer = csv.DictWriter(
                f,
                fieldnames=["timestamp", "token", "symbol", "contract", "dexscreener"],
            )
            writer.writeheader()


def _parse_message(text: str) -> Optional[Dict[str, str]]:
    # Проверяем префикс
    if not text or not text.strip().startswith("New Bullish Call"):
        return None

    # Ищем поля разными шаблонами
    token_match = re.search(r"(?:Token|Name)\s*[:\-]\s*(.+)", text, re.IGNORECASE)
    symbol_match = re.search(r"(?:Symbol|Ticker)\s*[:\-]\s*([A-Z0-9]{2,10})", text, re.IGNORECASE)
    contract_match = re.search(r"(?:Contract|Address)\s*[:\-]\s*([A-Za-z0-9]{32,})", text)
    link_match = re.search(r"(https?://dexscreener\.com/\S+)", text)

    parsed = {
        "token": token_match.group(1).strip() if token_match else "",
        "symbol": symbol_match.group(1).strip() if symbol_match else "",
        "contract": contract_match.group(1).strip() if contract_match else "",
        "dexscreener": link_match.group(1).strip() if link_match else "",
    }

    # Если вообще ничего не нашли кроме префикса — игнорируем
    if not any(parsed.values()):
        return None

    return parsed


class BullishCallsMonitor:
    def __init__(self, channel_username: str, output_csv: str):
        self.channel_username = channel_username
        self.output_csv = output_csv

        if load_dotenv:
            load_dotenv()

        self.api_id = int(os.getenv("API_ID", "0"))
        self.api_hash = os.getenv("API_HASH", "")
        self.session_str = os.getenv("TELEGRAM_SESSION", "")
        self.session_name = os.getenv("TELEGRAM_SESSION_NAME", "sol_sniper_session")

        if not self.api_id or not self.api_hash:
            raise RuntimeError("Необходимо задать API_ID и API_HASH в .env")

    async def start(self) -> None:
        _ensure_csv(self.output_csv)

        # Выбираем тип сессии: строковая или файл
        if self.session_str:
            session = StringSession(self.session_str)
        else:
            session = self.session_name

        client = TelegramClient(session, self.api_id, self.api_hash)

        @client.on(events.NewMessage(chats=self.channel_username))
        async def handler(event):
            text = event.message.message or ""
            logging.debug(f"Incoming message: {text[:200]}")
            parsed = _parse_message(text)
            if not parsed:
                return

            row = {
                "timestamp": datetime.utcnow().isoformat(),
                **parsed,
            }

            try:
                with open(self.output_csv, "a", newline="") as f:
                    writer = csv.DictWriter(
                        f,
                        fieldnames=["timestamp", "token", "symbol", "contract", "dexscreener"],
                    )
                    writer.writerow(row)
                logging.info(
                    f"Saved Bullish Call: token={row['token']} symbol={row['symbol']} contract={row['contract']}"
                )
            except Exception as e:
                logging.exception(f"Failed to write CSV: {e}")

        try:
            await client.start()
            logging.info(f"Monitoring Telegram channel: {self.channel_username}")
            await client.run_until_disconnected()
        finally:
            await client.disconnect()