# Dev Progress (bot_new_version)

Дата: ${DATE}

## Шаг 1: Инициализация приложения и мониторинг канала

Что сделано:
- Создан файл `main.py` с запуском приложения, аргументами командной строки (`--debug`, `--channel`, `--output`) и настройкой логирования.
- Добавлен отдельный скрипт `bullish_calls_monitor.py` для мониторинга канала `BullishCallsPremium` через Telethon.
- Реализовано условие: если сообщение начинается с `New Bullish Call`, парсинг полей `token`, `symbol`, `contract`, `dexscreener` с записью в CSV.
- Автоматическое создание CSV файла и директории `data/` при первом запуске.
- Добавлен файл `.env.example` с переменными окружения (`API_ID`, `API_HASH`, `TELEGRAM_SESSION_NAME`, `CHANNEL_USERNAME`, `OUTPUT_CSV`).
- Создан `requirements.txt` с зависимостями (`telethon`, `python-dotenv`).

Как запускать:
```bash
# Активировать виртуальное окружение (если не активно)
source .venv/bin/activate

# Установить зависимости новой версии
pip install -r bot_new_version/requirements.txt

# Скопировать .env.example -> .env и заполнить API_ID / API_HASH
cp bot_new_version/.env.example bot_new_version/.env

# Запуск
python bot_new_version/main.py --debug --channel BullishCallsPremium --output data/bullish_calls.csv
```

Структура CSV:
- timestamp
- token
- symbol
- contract
- dexscreener

Примечания:
- Если есть строковая сессия Telethon, задайте `TELEGRAM_SESSION` в `.env`.
- Без строковой сессии будет использоваться файл сессии `sol_sniper_session` в корне проекта.

## Исправления
- Исправлен импорт в `main.py`: заменён относительный импорт на локальный (`from bullish_calls_monitor import BullishCallsMonitor`), чтобы корректно запускать скрипт командой `python bot_new_version/main.py`.
- Добавлен `__init__.py` для возможности запуска как пакета через `python -m bot_new_version.main`.

## Шаг 2: Цена и маркеткап из DexScreener

Что сделано:
- Интегрирован запрос к DexScreener API (`httpx`) для получения `priceUsd`, а также `marketCap` (или запасной `fdv`) и метки времени обновления `updatedAt`.
- CSV расширен колонками: `price_usd`, `market_cap_usd`, `dex_updated_at`.

Примечания:
- Парсится `chain` и идентификатор из ссылки DexScreener, сначала пробуем эндпоинт пар `latest/dex/pairs/{chain}/{id}`, затем — эндпоинт токенов `latest/dex/tokens/{contract}`.
- Если значения недоступны, поля остаются пустыми.