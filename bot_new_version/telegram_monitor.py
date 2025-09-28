"""
Telegram Monitor для Sol Sniper Bot
Мониторинг канала BullishCallsPremium и парсинг сообщений
"""

import asyncio
import csv
import logging
import re
from datetime import datetime
from pathlib import Path
from typing import Optional, Dict, Any

try:
    from telethon import TelegramClient, events
    from telethon.errors import SessionPasswordNeededError, FloodWaitError
except ImportError:
    print("Ошибка: Необходимо установить telethon")
    print("Выполните: pip install telethon")
    exit(1)

from config import Config

logger = logging.getLogger(__name__)


class MessageParser:
    """Класс для парсинга сообщений из канала"""
    
    @staticmethod
    def parse_bullish_call(message_text: str) -> Optional[Dict[str, str]]:
        """
        Парсинг сообщения 'New Bullish Call'
        
        Args:
            message_text: Текст сообщения
            
        Returns:
            Словарь с извлеченными данными или None
        """
        if not message_text or "New Bullish Call" not in message_text:
            return None
        
        # Инициализируем результат
        result = {
            "token": "",
            "symbol": "",
            "contract": "",
            "dexscreener_link": ""
        }
        
        try:
            # Паттерны для извлечения данных
            patterns = {
                "token": [
                    r"Token[:\s]+([^\n\r]+)",
                    r"🪙[:\s]*([^\n\r]+)",
                    r"Name[:\s]+([^\n\r]+)"
                ],
                "symbol": [
                    r"Symbol[:\s]+\$?([A-Z0-9]+)",
                    r"\$([A-Z0-9]+)",
                    r"Ticker[:\s]+\$?([A-Z0-9]+)"
                ],
                "contract": [
                    r"Contract[:\s]+([A-Za-z0-9]{32,})",
                    r"CA[:\s]+([A-Za-z0-9]{32,})",
                    r"Address[:\s]+([A-Za-z0-9]{32,})"
                ],
                "dexscreener_link": [
                    r"(https?://dexscreener\.com/[^\s]+)",
                    r"DexScreener[:\s]+(https?://[^\s]+)",
                    r"Chart[:\s]+(https?://dexscreener\.com/[^\s]+)"
                ]
            }
            
            # Применяем паттерны
            for field, field_patterns in patterns.items():
                for pattern in field_patterns:
                    match = re.search(pattern, message_text, re.IGNORECASE | re.MULTILINE)
                    if match:
                        result[field] = match.group(1).strip()
                        break
            
            # Дополнительная обработка
            if result["symbol"] and not result["symbol"].startswith("$"):
                # Убираем лишние символы из символа токена
                result["symbol"] = re.sub(r'[^A-Z0-9]', '', result["symbol"].upper())
            
            # Проверяем, что хотя бы что-то найдено
            if any(result.values()):
                return result
            
        except Exception as e:
            logger.error(f"Ошибка при парсинге сообщения: {e}")
        
        return None


class CSVWriter:
    """Класс для записи данных в CSV файл"""
    
    def __init__(self, config: Config):
        self.config = config
        self.csv_file = Path(config.csv_output_file)
        self._ensure_csv_exists()
    
    def _ensure_csv_exists(self):
        """Создает CSV файл с заголовками если он не существует"""
        if not self.csv_file.exists():
            with open(self.csv_file, 'w', newline='', encoding='utf-8') as f:
                writer = csv.writer(f)
                writer.writerow(self.config.get_csv_headers())
            logger.info(f"Создан CSV файл: {self.csv_file}")
    
    def write_data(self, parsed_data: Dict[str, str], raw_message: str):
        """
        Записывает данные в CSV файл
        
        Args:
            parsed_data: Распарсенные данные
            raw_message: Исходное сообщение
        """
        try:
            timestamp = datetime.now().isoformat()
            
            row = [
                timestamp,
                parsed_data.get("token", ""),
                parsed_data.get("symbol", ""),
                parsed_data.get("contract", ""),
                parsed_data.get("dexscreener_link", ""),
                raw_message.replace('\n', ' ').replace('\r', ' ')[:500]  # Ограничиваем длину
            ]
            
            with open(self.csv_file, 'a', newline='', encoding='utf-8') as f:
                writer = csv.writer(f)
                writer.writerow(row)
            
            logger.info(f"Данные записаны в CSV: {parsed_data.get('symbol', 'Unknown')}")
            
        except Exception as e:
            logger.error(f"Ошибка при записи в CSV: {e}")


class TelegramMonitor:
    """Основной класс мониторинга Telegram канала"""
    
    def __init__(self, config: Config):
        self.config = config
        self.client = None
        self.csv_writer = CSVWriter(config)
        self.parser = MessageParser()
        self.running = False
    
    async def initialize(self):
        """Инициализация Telegram клиента"""
        if not self.config.validate():
            raise ValueError("Некорректная конфигурация")
        
        try:
            self.client = TelegramClient(
                self.config.telegram_session_name,
                self.config.telegram_api_id,
                self.config.telegram_api_hash
            )
            
            await self.client.start(phone=self.config.telegram_phone)
            
            if not await self.client.is_user_authorized():
                logger.error("Пользователь не авторизован")
                return False
            
            logger.info("Telegram клиент инициализирован успешно")
            return True
            
        except Exception as e:
            logger.error(f"Ошибка инициализации Telegram клиента: {e}")
            return False
    
    async def start_monitoring(self):
        """Запуск мониторинга канала"""
        if not self.client:
            logger.error("Клиент не инициализирован")
            return
        
        self.running = True
        logger.info(f"Начинаем мониторинг канала: {self.config.target_channel}")
        
        try:
            # Получаем информацию о канале
            channel = await self.client.get_entity(self.config.target_channel)
            logger.info(f"Подключились к каналу: {channel.title}")
            
            # Обработчик новых сообщений
            @self.client.on(events.NewMessage(chats=channel))
            async def handle_new_message(event):
                await self._process_message(event.message)
            
            # Основной цикл мониторинга
            while self.running:
                try:
                    await asyncio.sleep(self.config.monitoring_interval)
                except asyncio.CancelledError:
                    break
                except Exception as e:
                    logger.error(f"Ошибка в цикле мониторинга: {e}")
                    await asyncio.sleep(self.config.reconnect_delay)
        
        except Exception as e:
            logger.error(f"Ошибка при мониторинге: {e}")
        finally:
            await self.stop()
    
    async def _process_message(self, message):
        """
        Обработка нового сообщения
        
        Args:
            message: Объект сообщения Telegram
        """
        try:
            if not message.text:
                return
            
            message_text = message.text
            logger.debug(f"Получено сообщение: {message_text[:100]}...")
            
            # Проверяем, содержит ли сообщение триггерную фразу
            if self.config.trigger_phrase in message_text:
                logger.info("Найдено сообщение 'New Bullish Call'")
                
                # Парсим сообщение
                parsed_data = self.parser.parse_bullish_call(message_text)
                
                if parsed_data:
                    logger.info(f"Успешно распарсены данные: {parsed_data}")
                    
                    # Записываем в CSV
                    self.csv_writer.write_data(parsed_data, message_text)
                    
                    # Логируем результат
                    self._log_parsed_data(parsed_data)
                else:
                    logger.warning("Не удалось распарсить данные из сообщения")
        
        except Exception as e:
            logger.error(f"Ошибка при обработке сообщения: {e}")
    
    def _log_parsed_data(self, data: Dict[str, str]):
        """Логирование распарсенных данных"""
        logger.info("=" * 50)
        logger.info("НОВЫЙ BULLISH CALL ОБНАРУЖЕН:")
        logger.info(f"Token: {data.get('token', 'N/A')}")
        logger.info(f"Symbol: {data.get('symbol', 'N/A')}")
        logger.info(f"Contract: {data.get('contract', 'N/A')}")
        logger.info(f"DexScreener: {data.get('dexscreener_link', 'N/A')}")
        logger.info("=" * 50)
    
    async def stop(self):
        """Остановка мониторинга"""
        self.running = False
        if self.client:
            await self.client.disconnect()
            logger.info("Telegram клиент отключен")