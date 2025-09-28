"""
Конфигурация для Sol Sniper Bot - New Version
"""

import os
from dataclasses import dataclass
from typing import Optional


@dataclass
class Config:
    """Класс конфигурации приложения"""
    
    # Telegram настройки
    telegram_api_id: Optional[str] = None
    telegram_api_hash: Optional[str] = None
    telegram_phone: Optional[str] = None
    telegram_session_name: str = "sol_sniper_session"
    
    # Канал для мониторинга
    target_channel: str = "BullishCallsPremium"
    target_channel_url: str = "https://t.me/BullishCallsPremium"
    
    # Настройки парсинга
    trigger_phrase: str = "New Bullish Call"
    
    # Файлы данных
    csv_output_file: str = "bullish_calls.csv"
    log_file: str = "bot_new_version.log"
    
    # Интервалы (в секундах)
    monitoring_interval: int = 5
    reconnect_delay: int = 30
    
    def __post_init__(self):
        """Инициализация после создания объекта"""
        # Загружаем переменные окружения
        self.telegram_api_id = os.getenv("TELEGRAM_API_ID")
        self.telegram_api_hash = os.getenv("TELEGRAM_API_HASH")
        self.telegram_phone = os.getenv("TELEGRAM_PHONE")
        
        # Переопределяем из переменных окружения если есть
        self.target_channel = os.getenv("TARGET_CHANNEL", self.target_channel)
        self.csv_output_file = os.getenv("CSV_OUTPUT_FILE", self.csv_output_file)
        self.monitoring_interval = int(os.getenv("MONITORING_INTERVAL", self.monitoring_interval))
    
    def validate(self) -> bool:
        """Проверка корректности конфигурации"""
        if not self.telegram_api_id:
            print("Ошибка: TELEGRAM_API_ID не установлен")
            return False
        
        if not self.telegram_api_hash:
            print("Ошибка: TELEGRAM_API_HASH не установлен")
            return False
        
        if not self.telegram_phone:
            print("Ошибка: TELEGRAM_PHONE не установлен")
            return False
        
        return True
    
    def get_csv_headers(self) -> list:
        """Возвращает заголовки для CSV файла"""
        return [
            "timestamp",
            "token",
            "symbol", 
            "contract",
            "dexscreener_link",
            "raw_message"
        ]