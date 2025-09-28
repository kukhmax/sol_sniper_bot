#!/usr/bin/env python3
"""
Sol Sniper Bot - New Version
Основной файл запуска приложения
"""

import asyncio
import logging
import sys
from pathlib import Path

# Добавляем текущую директорию в путь для импортов
sys.path.append(str(Path(__file__).parent))

from telegram_monitor import TelegramMonitor
from config import Config

# Настройка логирования
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler('bot_new_version.log'),
        logging.StreamHandler(sys.stdout)
    ]
)

logger = logging.getLogger(__name__)


class SolSniperBot:
    """Главный класс приложения Sol Sniper Bot"""
    
    def __init__(self):
        self.config = Config()
        self.telegram_monitor = None
        self.running = False
    
    async def initialize(self):
        """Инициализация всех компонентов бота"""
        try:
            logger.info("Инициализация Sol Sniper Bot...")
            
            # Инициализация мониторинга Telegram
            self.telegram_monitor = TelegramMonitor(self.config)
            await self.telegram_monitor.initialize()
            
            logger.info("Инициализация завершена успешно")
            return True
            
        except Exception as e:
            logger.error(f"Ошибка при инициализации: {e}")
            return False
    
    async def start(self):
        """Запуск основного цикла приложения"""
        if not await self.initialize():
            logger.error("Не удалось инициализировать приложение")
            return
        
        self.running = True
        logger.info("Запуск Sol Sniper Bot...")
        
        try:
            # Запуск мониторинга Telegram канала
            monitor_task = asyncio.create_task(
                self.telegram_monitor.start_monitoring()
            )
            
            # Ожидание завершения задач
            await asyncio.gather(monitor_task)
            
        except KeyboardInterrupt:
            logger.info("Получен сигнал остановки...")
        except Exception as e:
            logger.error(f"Ошибка в основном цикле: {e}")
        finally:
            await self.stop()
    
    async def stop(self):
        """Остановка приложения"""
        if not self.running:
            return
        
        logger.info("Остановка Sol Sniper Bot...")
        self.running = False
        
        if self.telegram_monitor:
            await self.telegram_monitor.stop()
        
        logger.info("Sol Sniper Bot остановлен")


async def main():
    """Главная функция приложения"""
    logger.info("=" * 50)
    logger.info("Sol Sniper Bot - New Version")
    logger.info("=" * 50)
    
    bot = SolSniperBot()
    await bot.start()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        logger.info("Приложение остановлено пользователем")
    except Exception as e:
        logger.error(f"Критическая ошибка: {e}")
        sys.exit(1)