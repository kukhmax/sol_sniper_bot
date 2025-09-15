# 🚀 Руководство по развертыванию Solana Sniper Bot

## 📋 Содержание

1. [Системные требования](#системные-требования)
2. [Локальное развертывание](#локальное-развертывание)
3. [Docker развертывание](#docker-развертывание)
4. [Продакшн развертывание](#продакшн-развертывание)
5. [Микросервисная архитектура](#микросервисная-архитектура)
6. [Мониторинг и логирование](#мониторинг-и-логирование)
7. [Масштабирование](#масштабирование)
8. [Безопасность](#безопасность)

---

## 🖥️ Системные требования

### Минимальные требования
- **CPU**: 2 ядра, 2.0 GHz
- **RAM**: 4 GB
- **Диск**: 20 GB свободного места
- **Сеть**: Стабильное интернет-соединение (100+ Mbps)
- **ОС**: Ubuntu 20.04+, CentOS 8+, macOS 10.15+, Windows 10+

### Рекомендуемые требования
- **CPU**: 4+ ядра, 3.0+ GHz
- **RAM**: 8+ GB
- **Диск**: 50+ GB SSD
- **Сеть**: Выделенное соединение (500+ Mbps)
- **ОС**: Ubuntu 22.04 LTS

### Программное обеспечение
- **Python**: 3.9 - 3.11
- **Node.js**: 16+ (для веб-интерфейса)
- **Docker**: 20.10+ (опционально)
- **PostgreSQL**: 13+ (для продакшн)
- **Redis**: 6+ (для кэширования)
- **Nginx**: 1.18+ (для reverse proxy)

---

## 🏠 Локальное развертывание

### Быстрый старт для разработки

```bash
# 1. Клонирование репозитория
git clone https://github.com/kukhmax/sol_sniper_bot.git
cd sol_sniper_bot

# 2. Создание виртуального окружения
python3 -m venv venv
source venv/bin/activate  # Linux/Mac
# или
venv\Scripts\activate     # Windows

# 3. Установка зависимостей
cd bot
pip install -r requirements.txt

# 4. Настройка конфигурации
cp .env.example .env
# Отредактируйте .env файл

# 5. Инициализация базы данных
python -c "from app.database import get_database; get_database().initialize()"

# 6. Запуск в режиме разработки
python -m services.web_service
```

### Запуск отдельных сервисов

```bash
# API Gateway (порт 8080)
python -m services.api_gateway &

# Trading Service (порт 8081)
python -m services.trading_service &

# Monitoring Service (порт 8082)
python -m services.monitoring_service &

# Notification Service (порт 8083)
python -m services.notification_service &

# Analytics Service (порт 8084)
python -m services.analytics_service &

# Web Service (порт 8080)
python -m services.web_service &
```

### Проверка работоспособности

```bash
# Проверка API Gateway
curl http://localhost:8080/health

# Проверка всех сервисов
curl http://localhost:8080/api/services

# Проверка веб-интерфейса
open http://localhost:8080  # Mac
# или
xdg-open http://localhost:8080  # Linux
```

---

## 🐳 Docker развертывание

### Одиночный контейнер

```bash
# Сборка образа
docker build -t solana-sniper-bot .

# Запуск контейнера
docker run -d \
  --name sniper-bot \
  -p 8080:8080 \
  -e PRIVATE_KEY="your_private_key" \
  -e RPC_ENDPOINT="https://api.mainnet-beta.solana.com" \
  -e TELEGRAM_BOT_TOKEN="your_bot_token" \
  -e TELEGRAM_CHAT_ID="your_chat_id" \
  -v $(pwd)/data:/app/data \
  -v $(pwd)/logs:/app/logs \
  --restart unless-stopped \
  solana-sniper-bot
```

### Docker Compose (Рекомендуется)

**docker-compose.yml:**
```yaml
version: '3.8'

services:
  # API Gateway
  api-gateway:
    build: .
    command: python -m services.api_gateway
    ports:
      - "8080:8080"
    environment:
      - SERVICE_NAME=api_gateway
      - PORT=8080
    depends_on:
      - redis
      - postgres
    restart: unless-stopped
    networks:
      - sniper-network

  # Trading Service
  trading-service:
    build: .
    command: python -m services.trading_service
    ports:
      - "8081:8081"
    environment:
      - SERVICE_NAME=trading_service
      - PORT=8081
      - PRIVATE_KEY=${PRIVATE_KEY}
      - RPC_ENDPOINT=${RPC_ENDPOINT}
    depends_on:
      - postgres
      - redis
    restart: unless-stopped
    networks:
      - sniper-network

  # Monitoring Service
  monitoring-service:
    build: .
    command: python -m services.monitoring_service
    ports:
      - "8082:8082"
    environment:
      - SERVICE_NAME=monitoring_service
      - PORT=8082
    depends_on:
      - postgres
    restart: unless-stopped
    networks:
      - sniper-network

  # Notification Service
  notification-service:
    build: .
    command: python -m services.notification_service
    ports:
      - "8083:8083"
    environment:
      - SERVICE_NAME=notification_service
      - PORT=8083
      - TELEGRAM_BOT_TOKEN=${TELEGRAM_BOT_TOKEN}
      - TELEGRAM_CHAT_ID=${TELEGRAM_CHAT_ID}
    restart: unless-stopped
    networks:
      - sniper-network

  # Analytics Service
  analytics-service:
    build: .
    command: python -m services.analytics_service
    ports:
      - "8084:8084"
    environment:
      - SERVICE_NAME=analytics_service
      - PORT=8084
    depends_on:
      - postgres
    restart: unless-stopped
    networks:
      - sniper-network

  # Web Service
  web-service:
    build: .
    command: python -m services.web_service
    ports:
      - "8085:8085"
    environment:
      - SERVICE_NAME=web_service
      - PORT=8085
    volumes:
      - ./web:/app/web
    restart: unless-stopped
    networks:
      - sniper-network

  # PostgreSQL Database
  postgres:
    image: postgres:15-alpine
    environment:
      - POSTGRES_DB=sniper_bot
      - POSTGRES_USER=sniper
      - POSTGRES_PASSWORD=secure_password
    volumes:
      - postgres_data:/var/lib/postgresql/data
      - ./init.sql:/docker-entrypoint-initdb.d/init.sql
    ports:
      - "5432:5432"
    restart: unless-stopped
    networks:
      - sniper-network

  # Redis Cache
  redis:
    image: redis:7-alpine
    command: redis-server --appendonly yes
    volumes:
      - redis_data:/data
    ports:
      - "6379:6379"
    restart: unless-stopped
    networks:
      - sniper-network

  # Nginx Reverse Proxy
  nginx:
    image: nginx:alpine
    ports:
      - "80:80"
      - "443:443"
    volumes:
      - ./nginx.conf:/etc/nginx/nginx.conf
      - ./ssl:/etc/nginx/ssl
    depends_on:
      - api-gateway
      - web-service
    restart: unless-stopped
    networks:
      - sniper-network

volumes:
  postgres_data:
  redis_data:

networks:
  sniper-network:
    driver: bridge
```

**Запуск:**
```bash
# Создание .env файла
cp .env.example .env
# Отредактируйте переменные окружения

# Запуск всех сервисов
docker-compose up -d

# Просмотр логов
docker-compose logs -f

# Остановка
docker-compose down
```

---

## 🏭 Продакшн развертывание

### На VPS/Dedicated сервере

#### 1. Подготовка сервера

```bash
# Обновление системы
sudo apt update && sudo apt upgrade -y

# Установка зависимостей
sudo apt install -y \
  python3 python3-pip python3-venv \
  docker.io docker-compose \
  nginx certbot python3-certbot-nginx \
  postgresql postgresql-contrib \
  redis-server \
  git curl wget htop

# Настройка Docker
sudo usermod -aG docker $USER
sudo systemctl enable docker
sudo systemctl start docker

# Настройка PostgreSQL
sudo -u postgres createuser --interactive sniper
sudo -u postgres createdb sniper_bot
```

#### 2. Клонирование и настройка

```bash
# Создание пользователя для приложения
sudo useradd -m -s /bin/bash sniper
sudo su - sniper

# Клонирование репозитория
git clone https://github.com/kukhmax/sol_sniper_bot.git
cd sol_sniper_bot

# Настройка конфигурации
cp .env.example .env
nano .env  # Отредактируйте настройки
```

#### 3. Настройка Nginx

**/etc/nginx/sites-available/sniper-bot:**
```nginx
server {
    listen 80;
    server_name your-domain.com;
    
    # Redirect HTTP to HTTPS
    return 301 https://$server_name$request_uri;
}

server {
    listen 443 ssl http2;
    server_name your-domain.com;
    
    # SSL Configuration
    ssl_certificate /etc/letsencrypt/live/your-domain.com/fullchain.pem;
    ssl_certificate_key /etc/letsencrypt/live/your-domain.com/privkey.pem;
    
    # Security headers
    add_header X-Frame-Options DENY;
    add_header X-Content-Type-Options nosniff;
    add_header X-XSS-Protection "1; mode=block";
    add_header Strict-Transport-Security "max-age=31536000; includeSubDomains";
    
    # Web Interface
    location / {
        proxy_pass http://localhost:8080;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
    }
    
    # WebSocket support
    location /ws {
        proxy_pass http://localhost:8080;
        proxy_http_version 1.1;
        proxy_set_header Upgrade $http_upgrade;
        proxy_set_header Connection "upgrade";
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
    }
    
    # API endpoints
    location /api/ {
        proxy_pass http://localhost:8080;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
        
        # Rate limiting
        limit_req zone=api burst=20 nodelay;
    }
}

# Rate limiting configuration
http {
    limit_req_zone $binary_remote_addr zone=api:10m rate=10r/s;
}
```

```bash
# Активация конфигурации
sudo ln -s /etc/nginx/sites-available/sniper-bot /etc/nginx/sites-enabled/
sudo nginx -t
sudo systemctl reload nginx

# Получение SSL сертификата
sudo certbot --nginx -d your-domain.com
```

#### 4. Systemd сервисы

**/etc/systemd/system/sniper-bot.service:**
```ini
[Unit]
Description=Solana Sniper Bot
After=network.target postgresql.service redis.service
Requires=postgresql.service redis.service

[Service]
Type=forking
User=sniper
Group=sniper
WorkingDirectory=/home/sniper/sol_sniper_bot
Environment=PATH=/home/sniper/sol_sniper_bot/venv/bin
ExecStart=/usr/bin/docker-compose up -d
ExecStop=/usr/bin/docker-compose down
ExecReload=/usr/bin/docker-compose restart
Restart=always
RestartSec=10

[Install]
WantedBy=multi-user.target
```

```bash
# Активация сервиса
sudo systemctl daemon-reload
sudo systemctl enable sniper-bot
sudo systemctl start sniper-bot
sudo systemctl status sniper-bot
```

### На облачных платформах

#### AWS ECS

**task-definition.json:**
```json
{
  "family": "sniper-bot",
  "networkMode": "awsvpc",
  "requiresCompatibilities": ["FARGATE"],
  "cpu": "1024",
  "memory": "2048",
  "executionRoleArn": "arn:aws:iam::account:role/ecsTaskExecutionRole",
  "containerDefinitions": [
    {
      "name": "api-gateway",
      "image": "your-account.dkr.ecr.region.amazonaws.com/sniper-bot:latest",
      "command": ["python", "-m", "services.api_gateway"],
      "portMappings": [
        {
          "containerPort": 8080,
          "protocol": "tcp"
        }
      ],
      "environment": [
        {
          "name": "SERVICE_NAME",
          "value": "api_gateway"
        }
      ],
      "secrets": [
        {
          "name": "PRIVATE_KEY",
          "valueFrom": "arn:aws:secretsmanager:region:account:secret:sniper-bot-secrets"
        }
      ],
      "logConfiguration": {
        "logDriver": "awslogs",
        "options": {
          "awslogs-group": "/ecs/sniper-bot",
          "awslogs-region": "us-east-1",
          "awslogs-stream-prefix": "ecs"
        }
      }
    }
  ]
}
```

#### Google Cloud Run

**cloudbuild.yaml:**
```yaml
steps:
  # Build the container image
  - name: 'gcr.io/cloud-builders/docker'
    args: ['build', '-t', 'gcr.io/$PROJECT_ID/sniper-bot', '.']
  
  # Push the container image to Container Registry
  - name: 'gcr.io/cloud-builders/docker'
    args: ['push', 'gcr.io/$PROJECT_ID/sniper-bot']
  
  # Deploy container image to Cloud Run
  - name: 'gcr.io/google.com/cloudsdktool/cloud-sdk'
    entrypoint: gcloud
    args:
      - 'run'
      - 'deploy'
      - 'sniper-bot'
      - '--image'
      - 'gcr.io/$PROJECT_ID/sniper-bot'
      - '--region'
      - 'us-central1'
      - '--platform'
      - 'managed'
      - '--allow-unauthenticated'
```

#### Kubernetes

**k8s-deployment.yaml:**
```yaml
apiVersion: apps/v1
kind: Deployment
metadata:
  name: sniper-bot-api-gateway
spec:
  replicas: 3
  selector:
    matchLabels:
      app: sniper-bot-api-gateway
  template:
    metadata:
      labels:
        app: sniper-bot-api-gateway
    spec:
      containers:
      - name: api-gateway
        image: sniper-bot:latest
        command: ["python", "-m", "services.api_gateway"]
        ports:
        - containerPort: 8080
        env:
        - name: SERVICE_NAME
          value: "api_gateway"
        - name: PRIVATE_KEY
          valueFrom:
            secretKeyRef:
              name: sniper-bot-secrets
              key: private-key
        resources:
          requests:
            memory: "512Mi"
            cpu: "250m"
          limits:
            memory: "1Gi"
            cpu: "500m"
        livenessProbe:
          httpGet:
            path: /health
            port: 8080
          initialDelaySeconds: 30
          periodSeconds: 10
        readinessProbe:
          httpGet:
            path: /health
            port: 8080
          initialDelaySeconds: 5
          periodSeconds: 5
---
apiVersion: v1
kind: Service
metadata:
  name: sniper-bot-api-gateway-service
spec:
  selector:
    app: sniper-bot-api-gateway
  ports:
    - protocol: TCP
      port: 80
      targetPort: 8080
  type: LoadBalancer
```

---

## 🏗️ Микросервисная архитектура

### Схема сервисов

```
┌─────────────────┐    ┌─────────────────┐    ┌─────────────────┐
│   Web Client    │    │   Mobile App    │    │   Telegram Bot  │
└─────────┬───────┘    └─────────┬───────┘    └─────────┬───────┘
          │                      │                      │
          └──────────────────────┼──────────────────────┘
                                 │
                    ┌─────────────┴───────────┐
                    │     API Gateway         │
                    │     (Port 8080)         │
                    └─────────────┬───────────┘
                                  │
        ┌─────────────────────────┼─────────────────────────┐
        │                         │                         │
┌───────┴────────┐    ┌──────────┴──────────┐    ┌─────────┴────────┐
│ Trading Service│    │ Monitoring Service  │    │Analytics Service │
│   (Port 8081)  │    │   (Port 8082)       │    │  (Port 8084)     │
└───────┬────────┘    └──────────┬──────────┘    └─────────┬────────┘
        │                        │                         │
        └────────────────────────┼─────────────────────────┘
                                 │
                    ┌─────────────┴───────────┐
                    │ Notification Service    │
                    │     (Port 8083)         │
                    └─────────────────────────┘
```

### Конфигурация сервисов

**services/config.yaml:**
```yaml
services:
  api_gateway:
    port: 8080
    replicas: 2
    resources:
      cpu: "500m"
      memory: "1Gi"
    health_check:
      path: "/health"
      interval: 30
    
  trading_service:
    port: 8081
    replicas: 3
    resources:
      cpu: "1000m"
      memory: "2Gi"
    health_check:
      path: "/health"
      interval: 15
    
  monitoring_service:
    port: 8082
    replicas: 1
    resources:
      cpu: "250m"
      memory: "512Mi"
    
  notification_service:
    port: 8083
    replicas: 2
    resources:
      cpu: "250m"
      memory: "512Mi"
    
  analytics_service:
    port: 8084
    replicas: 1
    resources:
      cpu: "2000m"
      memory: "4Gi"

database:
  host: "postgres"
  port: 5432
  name: "sniper_bot"
  pool_size: 20
  
cache:
  host: "redis"
  port: 6379
  ttl: 300
```

### Service Discovery

**consul-config.json:**
```json
{
  "datacenter": "dc1",
  "data_dir": "/opt/consul/data",
  "log_level": "INFO",
  "server": true,
  "bootstrap_expect": 1,
  "bind_addr": "0.0.0.0",
  "client_addr": "0.0.0.0",
  "retry_join": ["consul-server"],
  "ui_config": {
    "enabled": true
  },
  "connect": {
    "enabled": true
  },
  "services": [
    {
      "name": "api-gateway",
      "port": 8080,
      "check": {
        "http": "http://localhost:8080/health",
        "interval": "10s"
      }
    },
    {
      "name": "trading-service",
      "port": 8081,
      "check": {
        "http": "http://localhost:8081/health",
        "interval": "10s"
      }
    }
  ]
}
```

---

## 📊 Мониторинг и логирование

### Prometheus конфигурация

**prometheus.yml:**
```yaml
global:
  scrape_interval: 15s
  evaluation_interval: 15s

rule_files:
  - "sniper_bot_rules.yml"

alerting:
  alertmanagers:
    - static_configs:
        - targets:
          - alertmanager:9093

scrape_configs:
  - job_name: 'sniper-bot-services'
    static_configs:
      - targets:
        - 'api-gateway:8080'
        - 'trading-service:8081'
        - 'monitoring-service:8082'
        - 'notification-service:8083'
        - 'analytics-service:8084'
    metrics_path: '/metrics'
    scrape_interval: 5s

  - job_name: 'postgres'
    static_configs:
      - targets: ['postgres-exporter:9187']

  - job_name: 'redis'
    static_configs:
      - targets: ['redis-exporter:9121']
```

### Grafana Dashboard

**dashboard.json:** (упрощенная версия)
```json
{
  "dashboard": {
    "title": "Solana Sniper Bot Monitoring",
    "panels": [
      {
        "title": "Service Health",
        "type": "stat",
        "targets": [
          {
            "expr": "up{job=\"sniper-bot-services\"}",
            "legendFormat": "{{instance}}"
          }
        ]
      },
      {
        "title": "Request Rate",
        "type": "graph",
        "targets": [
          {
            "expr": "rate(http_requests_total[5m])",
            "legendFormat": "{{service}}"
          }
        ]
      },
      {
        "title": "Trading Volume",
        "type": "graph",
        "targets": [
          {
            "expr": "trading_volume_sol_total",
            "legendFormat": "Volume (SOL)"
          }
        ]
      }
    ]
  }
}
```

### ELK Stack конфигурация

**logstash.conf:**
```ruby
input {
  beats {
    port => 5044
  }
}

filter {
  if [fields][service] == "sniper-bot" {
    json {
      source => "message"
    }
    
    date {
      match => [ "timestamp", "ISO8601" ]
    }
    
    if [level] == "ERROR" {
      mutate {
        add_tag => [ "error" ]
      }
    }
  }
}

output {
  elasticsearch {
    hosts => ["elasticsearch:9200"]
    index => "sniper-bot-%{+YYYY.MM.dd}"
  }
}
```

**filebeat.yml:**
```yaml
filebeat.inputs:
- type: log
  enabled: true
  paths:
    - /app/logs/*.log
  fields:
    service: sniper-bot
  fields_under_root: true
  multiline.pattern: '^\d{4}-\d{2}-\d{2}'
  multiline.negate: true
  multiline.match: after

output.logstash:
  hosts: ["logstash:5044"]

processors:
  - add_host_metadata:
      when.not.contains.tags: forwarded
```

---

## 📈 Масштабирование

### Горизонтальное масштабирование

**docker-compose.scale.yml:**
```yaml
version: '3.8'

services:
  # Load Balancer
  haproxy:
    image: haproxy:2.4
    ports:
      - "80:80"
      - "8404:8404"  # Stats
    volumes:
      - ./haproxy.cfg:/usr/local/etc/haproxy/haproxy.cfg
    depends_on:
      - api-gateway
    restart: unless-stopped

  # API Gateway (multiple instances)
  api-gateway:
    build: .
    command: python -m services.api_gateway
    environment:
      - SERVICE_NAME=api_gateway
    depends_on:
      - redis
      - postgres
    restart: unless-stopped
    deploy:
      replicas: 3

  # Trading Service (multiple instances)
  trading-service:
    build: .
    command: python -m services.trading_service
    environment:
      - SERVICE_NAME=trading_service
    depends_on:
      - postgres
      - redis
    restart: unless-stopped
    deploy:
      replicas: 5
```

**haproxy.cfg:**
```
global
    daemon
    maxconn 4096

defaults
    mode http
    timeout connect 5000ms
    timeout client 50000ms
    timeout server 50000ms
    option httplog

frontend http_front
    bind *:80
    default_backend http_back

backend http_back
    balance roundrobin
    option httpchk GET /health
    server api1 api-gateway_1:8080 check
    server api2 api-gateway_2:8080 check
    server api3 api-gateway_3:8080 check

frontend trading_front
    bind *:8081
    default_backend trading_back

backend trading_back
    balance leastconn
    option httpchk GET /health
    server trade1 trading-service_1:8081 check
    server trade2 trading-service_2:8081 check
    server trade3 trading-service_3:8081 check
    server trade4 trading-service_4:8081 check
    server trade5 trading-service_5:8081 check

stats enable
stats uri /stats
stats refresh 30s
```

### Автомасштабирование в Kubernetes

**hpa.yaml:**
```yaml
apiVersion: autoscaling/v2
kind: HorizontalPodAutoscaler
metadata:
  name: trading-service-hpa
spec:
  scaleTargetRef:
    apiVersion: apps/v1
    kind: Deployment
    name: trading-service
  minReplicas: 2
  maxReplicas: 10
  metrics:
  - type: Resource
    resource:
      name: cpu
      target:
        type: Utilization
        averageUtilization: 70
  - type: Resource
    resource:
      name: memory
      target:
        type: Utilization
        averageUtilization: 80
  - type: Pods
    pods:
      metric:
        name: trading_requests_per_second
      target:
        type: AverageValue
        averageValue: "100"
```

### Кэширование и оптимизация

**redis-cluster.yml:**
```yaml
version: '3.8'

services:
  redis-node-1:
    image: redis:7-alpine
    command: redis-server --cluster-enabled yes --cluster-config-file nodes.conf --cluster-node-timeout 5000 --appendonly yes
    ports:
      - "7001:6379"
    volumes:
      - redis-node-1:/data

  redis-node-2:
    image: redis:7-alpine
    command: redis-server --cluster-enabled yes --cluster-config-file nodes.conf --cluster-node-timeout 5000 --appendonly yes
    ports:
      - "7002:6379"
    volumes:
      - redis-node-2:/data

  redis-node-3:
    image: redis:7-alpine
    command: redis-server --cluster-enabled yes --cluster-config-file nodes.conf --cluster-node-timeout 5000 --appendonly yes
    ports:
      - "7003:6379"
    volumes:
      - redis-node-3:/data

  redis-cluster-init:
    image: redis:7-alpine
    command: redis-cli --cluster create redis-node-1:6379 redis-node-2:6379 redis-node-3:6379 --cluster-replicas 0 --cluster-yes
    depends_on:
      - redis-node-1
      - redis-node-2
      - redis-node-3

volumes:
  redis-node-1:
  redis-node-2:
  redis-node-3:
```

---

## 🔒 Безопасность

### Secrets Management

**vault-config.hcl:**
```hcl
storage "file" {
  path = "/vault/data"
}

listener "tcp" {
  address = "0.0.0.0:8200"
  tls_disable = 1
}

api_addr = "http://127.0.0.1:8200"
cluster_addr = "https://127.0.0.1:8201"
ui = true
```

**Использование Vault:**
```bash
# Инициализация Vault
vault operator init

# Разблокировка
vault operator unseal <unseal_key>

# Создание секретов
vault kv put secret/sniper-bot \
  private_key="your_private_key" \
  telegram_token="your_telegram_token" \
  rpc_endpoint="your_rpc_endpoint"

# Создание политики
vault policy write sniper-bot-policy - <<EOF
path "secret/data/sniper-bot" {
  capabilities = ["read"]
}
EOF

# Создание токена
vault token create -policy=sniper-bot-policy
```

### Network Security

**iptables правила:**
```bash
#!/bin/bash
# Очистка существующих правил
iptables -F
iptables -X
iptables -t nat -F
iptables -t nat -X
iptables -t mangle -F
iptables -t mangle -X

# Политика по умолчанию
iptables -P INPUT DROP
iptables -P FORWARD DROP
iptables -P OUTPUT ACCEPT

# Разрешить loopback
iptables -A INPUT -i lo -j ACCEPT
iptables -A OUTPUT -o lo -j ACCEPT

# Разрешить установленные соединения
iptables -A INPUT -m conntrack --ctstate ESTABLISHED,RELATED -j ACCEPT

# SSH доступ
iptables -A INPUT -p tcp --dport 22 -j ACCEPT

# HTTP/HTTPS
iptables -A INPUT -p tcp --dport 80 -j ACCEPT
iptables -A INPUT -p tcp --dport 443 -j ACCEPT

# Внутренние сервисы (только с localhost)
iptables -A INPUT -p tcp -s 127.0.0.1 --dport 8080:8085 -j ACCEPT
iptables -A INPUT -p tcp -s 172.16.0.0/12 --dport 8080:8085 -j ACCEPT

# PostgreSQL (только внутренняя сеть)
iptables -A INPUT -p tcp -s 172.16.0.0/12 --dport 5432 -j ACCEPT

# Redis (только внутренняя сеть)
iptables -A INPUT -p tcp -s 172.16.0.0/12 --dport 6379 -j ACCEPT

# Сохранение правил
iptables-save > /etc/iptables/rules.v4
```

### SSL/TLS конфигурация

**nginx-ssl.conf:**
```nginx
# SSL Configuration
ssl_protocols TLSv1.2 TLSv1.3;
ssl_ciphers ECDHE-RSA-AES256-GCM-SHA512:DHE-RSA-AES256-GCM-SHA512:ECDHE-RSA-AES256-GCM-SHA384:DHE-RSA-AES256-GCM-SHA384;
ssl_prefer_server_ciphers off;
ssl_session_cache shared:SSL:10m;
ssl_session_timeout 10m;
ssl_session_tickets off;
ssl_stapling on;
ssl_stapling_verify on;

# HSTS
add_header Strict-Transport-Security "max-age=63072000; includeSubDomains; preload";

# Security headers
add_header X-Frame-Options DENY;
add_header X-Content-Type-Options nosniff;
add_header X-XSS-Protection "1; mode=block";
add_header Referrer-Policy "strict-origin-when-cross-origin";
add_header Content-Security-Policy "default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; font-src 'self';";

# Rate limiting
limit_req_zone $binary_remote_addr zone=login:10m rate=1r/s;
limit_req_zone $binary_remote_addr zone=api:10m rate=10r/s;

location /api/auth/ {
    limit_req zone=login burst=3 nodelay;
    proxy_pass http://backend;
}

location /api/ {
    limit_req zone=api burst=20 nodelay;
    proxy_pass http://backend;
}
```

### Мониторинг безопасности

**fail2ban конфигурация:**
```ini
# /etc/fail2ban/jail.local
[DEFAULT]
bantime = 3600
findtime = 600
maxretry = 3

[sshd]
enabled = true
port = ssh
logpath = /var/log/auth.log
maxretry = 3

[nginx-http-auth]
enabled = true
filter = nginx-http-auth
logpath = /var/log/nginx/error.log
maxretry = 3

[nginx-limit-req]
enabled = true
filter = nginx-limit-req
logpath = /var/log/nginx/error.log
maxretry = 10

[sniper-bot-api]
enabled = true
filter = sniper-bot-api
logpath = /app/logs/api.log
maxretry = 5
bantime = 1800
```

---

## 🔄 CI/CD Pipeline

### GitHub Actions

**.github/workflows/deploy.yml:**
```yaml
name: Deploy Sniper Bot

on:
  push:
    branches: [ main ]
  pull_request:
    branches: [ main ]

jobs:
  test:
    runs-on: ubuntu-latest
    
    services:
      postgres:
        image: postgres:13
        env:
          POSTGRES_PASSWORD: postgres
          POSTGRES_DB: test_db
        options: >-
          --health-cmd pg_isready
          --health-interval 10s
          --health-timeout 5s
          --health-retries 5
      
      redis:
        image: redis:6
        options: >-
          --health-cmd "redis-cli ping"
          --health-interval 10s
          --health-timeout 5s
          --health-retries 5
    
    steps:
    - uses: actions/checkout@v3
    
    - name: Set up Python
      uses: actions/setup-python@v4
      with:
        python-version: '3.10'
    
    - name: Install dependencies
      run: |
        cd bot
        pip install -r requirements.txt
        pip install pytest pytest-cov
    
    - name: Run tests
      run: |
        cd bot
        pytest tests/ -v --cov=app --cov-report=xml
    
    - name: Upload coverage
      uses: codecov/codecov-action@v3
      with:
        file: ./bot/coverage.xml
  
  build:
    needs: test
    runs-on: ubuntu-latest
    
    steps:
    - uses: actions/checkout@v3
    
    - name: Set up Docker Buildx
      uses: docker/setup-buildx-action@v2
    
    - name: Login to DockerHub
      uses: docker/login-action@v2
      with:
        username: ${{ secrets.DOCKERHUB_USERNAME }}
        password: ${{ secrets.DOCKERHUB_TOKEN }}
    
    - name: Build and push
      uses: docker/build-push-action@v4
      with:
        context: .
        push: true
        tags: |
          ${{ secrets.DOCKERHUB_USERNAME }}/sniper-bot:latest
          ${{ secrets.DOCKERHUB_USERNAME }}/sniper-bot:${{ github.sha }}
        cache-from: type=gha
        cache-to: type=gha,mode=max
  
  deploy:
    needs: build
    runs-on: ubuntu-latest
    if: github.ref == 'refs/heads/main'
    
    steps:
    - name: Deploy to production
      uses: appleboy/ssh-action@v0.1.5
      with:
        host: ${{ secrets.HOST }}
        username: ${{ secrets.USERNAME }}
        key: ${{ secrets.SSH_KEY }}
        script: |
          cd /home/sniper/sol_sniper_bot
          git pull origin main
          docker-compose pull
          docker-compose up -d --remove-orphans
          docker system prune -f
```

### Ansible Playbook

**deploy.yml:**
```yaml
---
- name: Deploy Sniper Bot
  hosts: production
  become: yes
  vars:
    app_dir: /home/sniper/sol_sniper_bot
    docker_image: sniper-bot:latest
  
  tasks:
    - name: Update system packages
      apt:
        update_cache: yes
        upgrade: dist
    
    - name: Install Docker
      apt:
        name:
          - docker.io
          - docker-compose
        state: present
    
    - name: Start Docker service
      systemd:
        name: docker
        state: started
        enabled: yes
    
    - name: Create app directory
      file:
        path: "{{ app_dir }}"
        state: directory
        owner: sniper
        group: sniper
    
    - name: Clone repository
      git:
        repo: https://github.com/kukhmax/sol_sniper_bot.git
        dest: "{{ app_dir }}"
        version: main
      become_user: sniper
    
    - name: Copy environment file
      template:
        src: .env.j2
        dest: "{{ app_dir }}/.env"
        owner: sniper
        group: sniper
        mode: '0600'
    
    - name: Build Docker image
      docker_image:
        build:
          path: "{{ app_dir }}"
        name: "{{ docker_image }}"
        source: build
    
    - name: Start services
      docker_compose:
        project_src: "{{ app_dir }}"
        state: present
        restarted: yes
    
    - name: Wait for services to be ready
      uri:
        url: http://localhost:8080/health
        method: GET
        status_code: 200
      retries: 30
      delay: 10
```

---

## 📋 Чеклист развертывания

### Перед развертыванием

- [ ] Системные требования проверены
- [ ] Все зависимости установлены
- [ ] Конфигурационные файлы настроены
- [ ] Секреты и ключи настроены безопасно
- [ ] База данных инициализирована
- [ ] SSL сертификаты получены
- [ ] Файрвол настроен
- [ ] Мониторинг настроен
- [ ] Резервное копирование настроено

### После развертывания

- [ ] Все сервисы запущены и работают
- [ ] Health checks проходят успешно
- [ ] Веб-интерфейс доступен
- [ ] API endpoints отвечают
- [ ] Telegram бот работает
- [ ] Логи пишутся корректно
- [ ] Метрики собираются
- [ ] Алерты настроены
- [ ] Производительность в норме
- [ ] Безопасность проверена

### Регулярное обслуживание

- [ ] Обновление системных пакетов
- [ ] Обновление Docker образов
- [ ] Ротация логов
- [ ] Проверка дискового пространства
- [ ] Мониторинг производительности
- [ ] Проверка безопасности
- [ ] Резервное копирование данных
- [ ] Тестирование восстановления

---

*Это руководство покрывает основные аспекты развертывания. Для специфических случаев использования могут потребоваться дополнительные настройки.*