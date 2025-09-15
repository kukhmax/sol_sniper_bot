# 📖 Руководство пользователя Solana Sniper Bot

## 🎯 Что это за приложение?

Solana Sniper Bot - это умная торговая платформа для автоматической торговли токенами на блокчейне Solana. Приложение может:

- 🤖 **Автоматически покупать и продавать токены** по заданным условиям
- 📊 **Анализировать рынок** с помощью искусственного интеллекта
- 💰 **Находить арбитражные возможности** между разными биржами
- 📈 **Отслеживать прибыль и убытки** в реальном времени
- 🌐 **Предоставлять веб-интерфейс** для удобного управления

---

## 🚀 Быстрый старт

### Шаг 1: Подготовка

1. **Установите Python 3.9+**
   ```bash
   python --version  # Должно показать 3.9 или выше
   ```

2. **Установите Git**
   ```bash
   git --version  # Проверьте, что Git установлен
   ```

3. **Скачайте проект**
   ```bash
   git clone https://github.com/kukhmax/sol_sniper_bot.git
   cd sol_sniper_bot
   ```

### Шаг 2: Настройка окружения

1. **Создайте виртуальное окружение**
   ```bash
   python -m venv venv
   
   # На Windows:
   venv\Scripts\activate
   
   # На Mac/Linux:
   source venv/bin/activate
   ```

2. **Установите зависимости**
   ```bash
   cd bot
   pip install -r requirements.txt
   ```

### Шаг 3: Настройка конфигурации

1. **Скопируйте файл настроек**
   ```bash
   cp .env.example .env
   ```

2. **Отредактируйте файл .env**
   ```bash
   # Откройте файл .env в любом текстовом редакторе
   nano .env  # или code .env для VS Code
   ```

3. **Заполните обязательные параметры:**
   ```env
   # Ваш приватный ключ кошелька Solana (ВАЖНО: держите в секрете!)
   PRIVATE_KEY=ваш_приватный_ключ_здесь
   
   # RPC узел Solana (можно использовать бесплатный)
   RPC_ENDPOINT=https://api.mainnet-beta.solana.com
   
   # Telegram бот токен (получите у @BotFather)
   TELEGRAM_BOT_TOKEN=ваш_токен_бота
   
   # Ваш Telegram ID (получите у @userinfobot)
   TELEGRAM_CHAT_ID=ваш_chat_id
   ```

---

## 🎮 Как пользоваться приложением

### Способ 1: Веб-интерфейс (Рекомендуется)

#### Запуск веб-интерфейса

1. **Запустите все сервисы**
   ```bash
   # В папке bot/
   python -m services.web_service &
   python -m services.api_gateway &
   python -m services.trading_service &
   python -m services.monitoring_service &
   ```

2. **Откройте браузер**
   ```
   http://localhost:8080
   ```

#### Основные функции веб-интерфейса

**📊 Dashboard (Главная страница)**
- Показывает общую статистику торговли
- Отображает текущий баланс кошелька
- Показывает последние сделки
- Графики прибыли и объемов

**💹 Trading (Торговля)**
- **Ручная торговля**: Введите адрес токена, сумму и нажмите "Buy" или "Sell"
- **Автоторговля**: Включите переключатель "Enable Auto Trading"
- **Активные сделки**: Просмотр и закрытие открытых позиций

**💼 Portfolio (Портфель)**
- Просмотр всех ваших токенов
- Текущая стоимость портфеля
- Прибыль/убыток по каждому токену

**🧠 Analytics (Аналитика)**
- Предсказания цен на основе ИИ
- Анализ рыночных настроений
- Обнаруженные торговые паттерны

**🔧 Settings (Настройки)**
- Настройка торговых параметров
- Управление рисками
- Настройка уведомлений

### Способ 2: Telegram бот

1. **Запустите Telegram бота**
   ```bash
   python telegram_bot.py
   ```

2. **Найдите вашего бота в Telegram** и отправьте `/start`

3. **Основные команды:**
   - `/balance` - показать баланс кошелька
   - `/buy <адрес_токена> <сумма>` - купить токен
   - `/sell <адрес_токена> <процент>` - продать токен
   - `/portfolio` - показать портфель
   - `/settings` - настройки

### Способ 3: Командная строка

```bash
# Запуск основного бота
python sniper_bot.py

# Запуск с определенными параметрами
python sniper_bot.py --amount 0.1 --slippage 5
```

---

## 🛠️ Развертывание (Deploy)

### Локальное развертывание

#### Вариант 1: Обычный запуск

```bash
# 1. Перейдите в папку проекта
cd sol_sniper_bot/bot

# 2. Активируйте виртуальное окружение
source venv/bin/activate  # Mac/Linux
# или
venv\Scripts\activate     # Windows

# 3. Запустите нужные сервисы
python -m services.web_service
```

#### Вариант 2: Docker (Рекомендуется)

1. **Установите Docker**
   - Скачайте с официального сайта: https://docker.com

2. **Соберите образ**
   ```bash
   cd sol_sniper_bot
   docker build -t solana-sniper-bot .
   ```

3. **Запустите контейнер**
   ```bash
   docker run -d \
     --name sniper-bot \
     -p 8080:8080 \
     -e PRIVATE_KEY="ваш_приватный_ключ" \
     -e RPC_ENDPOINT="https://api.mainnet-beta.solana.com" \
     -e TELEGRAM_BOT_TOKEN="ваш_токен" \
     -e TELEGRAM_CHAT_ID="ваш_chat_id" \
     solana-sniper-bot
   ```

4. **Проверьте статус**
   ```bash
   docker ps  # Должен показать запущенный контейнер
   ```

#### Вариант 3: Docker Compose (Самый простой)

1. **Отредактируйте docker-compose.yml**
   ```yaml
   version: '3.8'
   services:
     sniper-bot:
       build: .
       ports:
         - "8080:8080"
       environment:
         - PRIVATE_KEY=ваш_приватный_ключ
         - RPC_ENDPOINT=https://api.mainnet-beta.solana.com
         - TELEGRAM_BOT_TOKEN=ваш_токен
         - TELEGRAM_CHAT_ID=ваш_chat_id
       restart: unless-stopped
   ```

2. **Запустите**
   ```bash
   docker-compose up -d
   ```

### Развертывание на сервере

#### На VPS/Dedicated сервере

1. **Подключитесь к серверу**
   ```bash
   ssh user@your-server-ip
   ```

2. **Установите зависимости**
   ```bash
   # Ubuntu/Debian
   sudo apt update
   sudo apt install python3 python3-pip git docker.io docker-compose
   
   # CentOS/RHEL
   sudo yum install python3 python3-pip git docker docker-compose
   ```

3. **Клонируйте проект**
   ```bash
   git clone https://github.com/kukhmax/sol_sniper_bot.git
   cd sol_sniper_bot
   ```

4. **Настройте и запустите**
   ```bash
   # Скопируйте и отредактируйте конфигурацию
   cp bot/.env.example bot/.env
   nano bot/.env
   
   # Запустите через Docker Compose
   docker-compose up -d
   ```

5. **Настройте автозапуск**
   ```bash
   # Создайте systemd сервис
   sudo nano /etc/systemd/system/sniper-bot.service
   ```
   
   Содержимое файла:
   ```ini
   [Unit]
   Description=Solana Sniper Bot
   After=docker.service
   Requires=docker.service
   
   [Service]
   Type=oneshot
   RemainAfterExit=yes
   WorkingDirectory=/path/to/sol_sniper_bot
   ExecStart=/usr/bin/docker-compose up -d
   ExecStop=/usr/bin/docker-compose down
   
   [Install]
   WantedBy=multi-user.target
   ```
   
   ```bash
   # Включите автозапуск
   sudo systemctl enable sniper-bot
   sudo systemctl start sniper-bot
   ```

#### На облачных платформах

**Heroku:**
```bash
# 1. Установите Heroku CLI
# 2. Войдите в аккаунт
heroku login

# 3. Создайте приложение
heroku create your-sniper-bot

# 4. Установите переменные окружения
heroku config:set PRIVATE_KEY="ваш_ключ"
heroku config:set RPC_ENDPOINT="https://api.mainnet-beta.solana.com"

# 5. Деплой
git push heroku main
```

**DigitalOcean App Platform:**
1. Создайте новое приложение в панели управления
2. Подключите GitHub репозиторий
3. Настройте переменные окружения
4. Деплой произойдет автоматически

---

## 📋 Примеры использования

### Пример 1: Простая покупка токена

**Через веб-интерфейс:**
1. Откройте http://localhost:8080
2. Перейдите на вкладку "Trading"
3. Введите адрес токена: `So11111111111111111111111111111111111111112`
4. Введите сумму: `0.1` (SOL)
5. Нажмите "Buy"

**Через Telegram:**
```
/buy So11111111111111111111111111111111111111112 0.1
```

**Через командную строку:**
```bash
python -c "
from app.raydium import buy
from app.utils import fetch_pool_keys

token_address = 'So11111111111111111111111111111111111111112'
pool_keys = fetch_pool_keys(token_address)
buy(token_address, pool_keys, 0.1, 10, 'SOL')
"
```

### Пример 2: Настройка автоторговли

1. **Откройте веб-интерфейс** → Trading
2. **Включите "Enable Auto Trading"**
3. **Настройте параметры:**
   - Default SOL Amount: `0.05`
   - Max Daily Trades: `20`
   - Stop Loss: `-15%`
   - Take Profit: `25%`
4. **Сохраните настройки**

Теперь бот будет автоматически торговать по вашим правилам!

### Пример 3: Мониторинг арбитража

1. **Откройте Analytics** → Arbitrage Opportunities
2. **Просмотрите найденные возможности**
3. **Выберите подходящую** (с хорошей прибылью и низким риском)
4. **Нажмите "Execute"** для автоматического выполнения

---

## 🔧 Настройка параметров

### Основные настройки торговли

```python
# В файле bot/app/config.py или через веб-интерфейс

TRADING_SETTINGS = {
    'default_sol_amount': 0.01,      # Сумма по умолчанию (SOL)
    'default_slippage': 10,          # Проскальзывание (%) 
    'priority_fee': 0.00005,         # Приоритетная комиссия
    'max_daily_trades': 50,          # Максимум сделок в день
}

RISK_MANAGEMENT = {
    'stop_loss_percentage': -10,     # Стоп-лосс (%)
    'take_profit_percentage': 30,    # Тейк-профит (%)
    'max_position_size': 0.1,        # Максимальный размер позиции
    'max_daily_loss': 1.0,           # Максимальный дневной убыток
}
```

### Настройка уведомлений

```python
NOTIFICATION_SETTINGS = {
    'send_trade_notifications': True,    # Уведомления о сделках
    'send_pnl_updates': True,           # Обновления P&L
    'pnl_update_threshold': 30,         # Порог для уведомлений (%)
    'send_system_alerts': True,         # Системные уведомления
}
```

---

## 🚨 Устранение проблем

### Проблема: "Не могу подключиться к RPC"

**Симптомы:**
- Ошибки подключения к Solana
- Таймауты при получении данных

**Решение:**
1. **Проверьте RPC endpoint:**
   ```bash
   curl -X POST -H "Content-Type: application/json" \
     -d '{"jsonrpc":"2.0","id":1,"method":"getHealth"}' \
     https://api.mainnet-beta.solana.com
   ```

2. **Попробуйте другие RPC:**
   ```env
   # Бесплатные RPC
   RPC_ENDPOINT=https://api.mainnet-beta.solana.com
   RPC_ENDPOINT=https://solana-api.projectserum.com
   
   # Платные (быстрее)
   RPC_ENDPOINT=https://rpc.ankr.com/solana
   RPC_ENDPOINT=https://solana.getblock.io/mainnet/
   ```

### Проблема: "Недостаточно SOL для транзакции"

**Симптомы:**
- Ошибка "Insufficient funds"
- Сделки не выполняются

**Решение:**
1. **Проверьте баланс:**
   ```bash
   # Через веб-интерфейс или
   python -c "from app.utils import get_sol_balance; print(get_sol_balance())"
   ```

2. **Пополните кошелек** минимум на 0.1 SOL для комиссий

3. **Уменьшите сумму торговли:**
   ```python
   # В настройках
   default_sol_amount = 0.005  # Вместо 0.01
   ```

### Проблема: "Telegram бот не отвечает"

**Симптомы:**
- Бот не реагирует на команды
- Нет уведомлений

**Решение:**
1. **Проверьте токен бота:**
   ```bash
   curl https://api.telegram.org/bot<YOUR_TOKEN>/getMe
   ```

2. **Проверьте Chat ID:**
   - Отправьте сообщение боту
   - Перейдите: `https://api.telegram.org/bot<YOUR_TOKEN>/getUpdates`
   - Найдите ваш chat_id в ответе

3. **Перезапустите бота:**
   ```bash
   pkill -f telegram_bot.py
   python telegram_bot.py
   ```

### Проблема: "Веб-интерфейс не загружается"

**Симптомы:**
- Страница не открывается
- Ошибка подключения

**Решение:**
1. **Проверьте, что сервис запущен:**
   ```bash
   ps aux | grep web_service
   netstat -tlnp | grep 8080
   ```

2. **Проверьте логи:**
   ```bash
   tail -f logs/web_service.log
   ```

3. **Перезапустите сервис:**
   ```bash
   pkill -f web_service
   python -m services.web_service
   ```

### Проблема: "Высокие комиссии за транзакции"

**Симптомы:**
- Большие расходы на gas
- Убыточные мелкие сделки

**Решение:**
1. **Уменьшите priority fee:**
   ```python
   priority_fee = 0.00001  # Вместо 0.00005
   ```

2. **Увеличьте минимальную сумму сделки:**
   ```python
   min_trade_amount = 0.05  # Минимум 0.05 SOL
   ```

3. **Используйте Jupiter для лучших цен:**
   ```python
   preferred_dex = ['jupiter', 'orca', 'raydium']
   ```

---

## 📊 Мониторинг и логи

### Просмотр логов

```bash
# Основные логи
tail -f logs/enhanced.log

# Логи торговли
tail -f logs/trading.log

# Логи ошибок
tail -f logs/errors.log

# Логи веб-сервиса
tail -f logs/web_service.log
```

### Мониторинг через веб-интерфейс

1. **Откройте** http://localhost:8080
2. **Перейдите на вкладку "Monitoring"**
3. **Просмотрите:**
   - Состояние всех сервисов
   - Использование ресурсов
   - Активные алерты
   - Метрики производительности

### Настройка алертов

```python
# В настройках мониторинга
ALERT_SETTINGS = {
    'cpu_threshold': 80,           # Алерт при CPU > 80%
    'memory_threshold': 90,        # Алерт при RAM > 90%
    'error_rate_threshold': 10,    # Алерт при ошибках > 10%
    'balance_threshold': 0.01,     # Алерт при балансе < 0.01 SOL
}
```

---

## 🔒 Безопасность

### Защита приватного ключа

1. **Никогда не делитесь** приватным ключом
2. **Используйте переменные окружения:**
   ```bash
   export PRIVATE_KEY="ваш_ключ"
   # Вместо хранения в коде
   ```

3. **Создайте отдельный кошелек** для торговли
4. **Регулярно выводите прибыль** на основной кошелек

### Настройка файрвола

```bash
# Ubuntu/Debian
sudo ufw enable
sudo ufw allow 22    # SSH
sudo ufw allow 8080  # Веб-интерфейс
sudo ufw deny 8081   # Закрыть остальные порты
sudo ufw deny 8082
sudo ufw deny 8083
```

### Резервное копирование

```bash
# Создайте скрипт backup.sh
#!/bin/bash
DATE=$(date +%Y%m%d_%H%M%S)
tar -czf "backup_${DATE}.tar.gz" \
  bot/logs/ \
  bot/data/ \
  bot/.env \
  bot/config/

# Запускайте ежедневно через cron
0 2 * * * /path/to/backup.sh
```

---

## 📞 Поддержка

### Получение помощи

1. **Проверьте логи** на наличие ошибок
2. **Посмотрите Issues** на GitHub
3. **Создайте новый Issue** с описанием проблемы
4. **Приложите логи** и конфигурацию (без приватных ключей!)

### Полезные команды для диагностики

```bash
# Проверка системы
python --version
pip list | grep solana
df -h  # Свободное место
free -h  # Память

# Проверка сети
ping google.com
curl -I https://api.mainnet-beta.solana.com

# Проверка процессов
ps aux | grep python
netstat -tlnp | grep 808

# Проверка Docker (если используется)
docker ps
docker logs sniper-bot
```

---

## 🎓 Дополнительные ресурсы

### Документация
- [Solana Documentation](https://docs.solana.com/)
- [Raydium SDK](https://raydium.gitbook.io/)
- [Jupiter API](https://docs.jup.ag/)

### Сообщества
- [Solana Discord](https://discord.gg/solana)
- [Raydium Discord](https://discord.gg/raydium)
- [DeFi Telegram группы](https://t.me/solana_defi)

### Инструменты
- [Solscan](https://solscan.io/) - Обозреватель блоков
- [DexScreener](https://dexscreener.com/) - Анализ токенов
- [Jupiter](https://jup.ag/) - Агрегатор DEX

---

## ⚠️ Отказ от ответственности

**ВАЖНО:** Торговля криптовалютами связана с высокими рисками. Вы можете потерять все вложенные средства. 

- ✅ Начинайте с малых сумм
- ✅ Изучайте рынок перед торговлей  
- ✅ Используйте стоп-лоссы
- ✅ Не инвестируйте больше, чем можете позволить себе потерять
- ❌ Не торгуйте на заемные средства
- ❌ Не следуйте слепо сигналам других

**Авторы не несут ответственности за ваши торговые решения и возможные убытки.**

---

*Удачной торговли! 🚀*