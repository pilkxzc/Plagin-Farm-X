# Plagin-Farm-X

Task Manager для браузерних профілів з real-time керуванням.

## Що це

Система для керування задачами (VIEW, LIKE) через Chrome-профілі:
- **Server** — створює задачі, розподіляє профілі, відправляє команди через WebSocket
- **Agent** — Chrome extension, виконує команди в браузері, відправляє статуси

## Як працює

1. Створюєш задачу (URL + дії)
2. Server розподіляє по профілях
3. Agent отримує команди через WebSocket
4. Виконання у пачках (batch)
5. Real-time статуси

## Технології

- **Backend**: Node.js + Express + WebSocket + SQLite
- **Agent**: Chrome Extension (Manifest V3)
- **Auth**: Hash-based (account_hash)

## Структура

```
/server          - Task Manager Server
  /src
    /repositories  - DB repositories
    database.ts    - SQLite setup
    websocket.ts   - WebSocket manager
    executor.ts    - Task execution engine
    routes.ts      - REST API
    index.ts       - Entry point

/agent           - Browser Agent (Chrome Extension)
  /src
    background.ts  - Service worker
    content.ts     - Content script
    config.ts      - Configuration
  manifest.json    - Extension manifest

/python-manager   - Lightweight FastAPI manager (для тесту в Python)
  main.py         - REST + WS сервер
  requirements.txt

/shared          - Спільні типи
  types.ts         - TypeScript interfaces
```

## Запуск

### Server

```bash
cd server
npm install
cp .env.example .env
npm run dev
```

Server запускається на:
- HTTP API: `http://localhost:3000`
- WebSocket: `ws://localhost:3001`

### Agent

```bash
cd agent
npm install
npm run build
```

### Python Manager (альтернативний тестовий сервер)

```bash
cd python-manager
pip install -r requirements.txt
python main.py  # відкриє GUI + підніме сервер на 8000
# якщо без GUI: uvicorn main:app --reload --port 8000
```

API/WS:
- REST: http://localhost:8000
  - POST /api/accounts {account_hash, nickname?}
  - POST /api/tasks {url, actions:[{type, count, wait?, selector?}], batch_size?}
  - GET /api/tasks, /api/tasks/{id}/executions, /api/executions
- WS для агентів: ws://localhost:8000/ws?account_hash=...
  - Надсилає {type:"command", execution_id, commands:[...]} коли є черга
  - Приймає {type:"status", execution_id, status, log?, error?}

Встановлення в Chrome:
1. Відкрити `chrome://extensions/`
2. Увімкнути "Developer mode"
3. "Load unpacked" → вибрати `agent/dist`

Налаштування:
1. Відкрити Options сторінку розширення (кнопка "Details" → "Extension options" або клік по іконці)
2. Ввести `nickname` (з @) — `account_hash` згенерується автоматично (SHA-256 від ніка)
3. Перевірити/змінити `serverUrl`, `wsUrl`
4. Зберегти — агент зареєструє акаунт на сервері та підключиться

## API

### Створити акаунт

```bash
POST /api/accounts
{
  "account_hash": "unique-hash-123",
  "type": "normal",
  "profile_path": "/path/to/profile"
}
```

### Створити задачу

```bash
POST /api/tasks
{
  "url": "https://x.com/post/123",
  "actions": [
    { "type": "VIEW", "count": 30, "wait": [5, 10] },
    { "type": "LIKE", "count": 10 }
  ],
  "batch_size": 10
}
```

### Отримати задачі

```bash
GET /api/tasks
GET /api/tasks/:id
GET /api/tasks/:id/executions
```

### Отримати акаунти

```bash
GET /api/accounts
GET /api/accounts/:id
PATCH /api/accounts/:id/status
```

## Приклад використання

```bash
# 1. Створити акаунт
curl -X POST http://localhost:3000/api/accounts \
  -H "Content-Type: application/json" \
  -d '{"account_hash": "agent-001", "type": "normal"}'

# 2. Підключити Agent з account_hash "agent-001"

# 3. Створити задачу
curl -X POST http://localhost:3000/api/tasks \
  -H "Content-Type: application/json" \
  -d '{
    "url": "https://x.com/post/123",
    "actions": [
      {"type": "VIEW", "count": 10, "wait": [3, 7]},
      {"type": "LIKE", "count": 5}
    ],
    "batch_size": 5
  }'
```

## WebSocket Protocol

### Agent → Server

**Auth:**
```json
{"type": "auth", "account_hash": "unique-hash"}
```

**Heartbeat:**
```json
{"type": "heartbeat", "account_hash": "hash", "timestamp": "...", "active_executions": [...]}
```

**Status:**
```json
{"type": "status", "execution_id": "...", "status": "running|success|failed", "log": "...", "error": "..."}
```

### Server → Agent

**Auth Success:**
```json
{"type": "auth_success", "account_id": "..."}
```

**Command:**
```json
{
  "type": "command",
  "command_id": "...",
  "execution_id": "...",
  "type": "open_url|wait|click|close",
  "params": {"url": "...", "seconds": 5, "selector": "..."}
}
```

## Типи акаунтів

- `normal` — звичайні акаунти
- `++` — акаунти для коментарів (майбутнє)

## Статуси акаунтів

- `active` — активний
- `limited` — обмежений
- `banned` — заблокований
- `unknown` — невідомо

## Статуси задач

- `pending` — очікує виконання
- `in_progress` — виконується
- `completed` — завершена
- `failed` — провалена
- `paused` — призупинена

## База даних

SQLite з таблицями:
- `accounts` — акаунти
- `tasks` — задачі
- `task_executions` — виконання задач

## Майбутні функції

- AI коментарі
- Модерація
- Multi-platform (інші соц. мережі)
