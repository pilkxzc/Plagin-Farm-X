# 🚀 Plagin-Farm-X

**Автоматизована система для керування Twitter/X.com активностями через AdsPower браузерні профілі з інтеграцією Telegram бота.**

![Python](https://img.shields.io/badge/Python-3.10+-blue)
![FastAPI](https://img.shields.io/badge/FastAPI-0.110-green)
![Selenium](https://img.shields.io/badge/Selenium-4.16-orange)

---

## 📋 Зміст

- [Огляд](#-огляд)
- [Функціональність](#-функціональність)
- [Архітектура](#-архітектура)
- [Вимоги](#-вимоги)
- [Встановлення](#-встановлення)
- [Конфігурація](#-конфігурація)
- [Запуск](#-запуск)
- [Використання GUI](#-використання-gui)
- [Telegram Bot](#-telegram-bot)
- [API Reference](#-api-reference)
- [WebSocket Protocol](#-websocket-protocol)
- [Моделі даних](#-моделі-даних)
- [База даних](#-база-даних)
- [Troubleshooting](#-troubleshooting)

---

## 🌟 Огляд

**Plagin-Farm-X** — це комплексне рішення для автоматизації активностей на Twitter/X.com з використанням множинних браузерних профілів AdsPower. Система дозволяє:

- ✅ Автоматично виконувати дії (перегляд, лайк, ретвіт, підписка) на посиланнях X.com
- ✅ Керувати сотнями браузерних профілів через AdsPower
- ✅ Моніторити Telegram чати на наявність X.com посилань
- ✅ Автоматично створювати завдання при появі нових посилань
- ✅ Відстежувати прогрес виконання в реальному часі
- ✅ Налаштовувати співвідношення дій (наприклад, 100% view, 50% like)

---

## ✨ Функціональність

### 🔐 Керування акаунтами
- Синхронізація з AdsPower профілями
- Статуси акаунтів: `active`, `disabled`, `banned`, `suspended`
- Відстеження використання: денний ліміт, історія виконання
- Правило "1 акаунт = 1 посилання" (опціонально)
- Автоматичний вибір доступних акаунтів

### 📱 Telegram інтеграція
- Моніторинг груп та каналів на X.com посилання
- Автоматичне створення завдань при появі нових посилань
- Прогрес-бар під час виконання (редагування повідомлення в реальному часі)
- Фільтри: ключові слова, виключення, конкретні користувачі
- Ліміти: максимум посилань за годину/день
- Повідомлення про завершення з результатами

### ⚡ Система виконання завдань
- Черга завдань з пріоритетами
- Паралельне виконання (налаштовувана кількість браузерів)
- Затримки між акаунтами та діями
- Відновлення після перезапуску
- Логування кожної дії

### 🎛️ Пресети
- Збереження налаштувань для швидкого застосування
- Вибір дій та їх співвідношень
- Налаштування кількості акаунтів та режиму вибору
- Затримки між діями

### 🌐 AdsPower інтеграція
- Синхронізація профілів
- Запуск/зупинка браузерів
- Отримання WebDriver адреси для Selenium
- Отримання Twitter хендла з профілю

---

## 🏗️ Архітектура

```
┌─────────────────────────────────────────────────────────────────┐
│                         Plagin-Farm-X                           │
├─────────────────────────────────────────────────────────────────┤
│                                                                 │
│  ┌──────────────┐    ┌──────────────┐    ┌──────────────┐      │
│  │   Telegram   │───▶│   Python     │◀───│   AdsPower   │      │
│  │     Bot      │    │   Manager    │    │    Client    │      │
│  │              │    │   (FastAPI)  │    │              │      │
│  └──────────────┘    └──────┬───────┘    └──────────────┘      │
│                             │                    │               │
│                             ▼                    ▼               │
│                      ┌──────────────┐    ┌──────────────┐       │
│                      │   Tkinter    │    │   Selenium   │       │
│                      │     GUI      │    │   WebDriver  │       │
│                      └──────────────┘    └──────────────┘       │
│                                                 │                │
│                                                 ▼                │
│                                          ┌──────────────┐       │
│                                          │   Chrome     │       │
│                                          │   Profiles   │       │
│                                          └──────────────┘       │
│                                                                 │
└─────────────────────────────────────────────────────────────────┘
```

### Компоненти:

| Компонент | Опис | Технології |
|-----------|------|------------|
| **Python Manager** | Основний сервер з REST API та WebSocket | FastAPI, Uvicorn, Pydantic |
| **GUI** | Графічний інтерфейс для керування | Tkinter, ttk |
| **Telegram Bot** | Моніторинг чатів та сповіщення | python-telegram-bot |
| **AdsPower Client** | API клієнт для AdsPower | requests |
| **Selenium** | Автоматизація браузера | selenium, Remote WebDriver |

---

## 📦 Вимоги

### Системні вимоги
- **OS**: Windows 10/11, macOS, Linux
- **Python**: 3.10+
- **RAM**: 4GB+ (залежить від кількості браузерів)
- **Диск**: 1GB+ вільного місця

### Програмне забезпечення
- [AdsPower](https://www.adspower.com/) (локальний API на порту 50325)
- Chrome браузер (встановлюється з AdsPower)

### Python залежності
```
fastapi==0.110.0
uvicorn[standard]==0.29.0
pydantic==2.6.4
requests==2.32.3
python-dotenv==1.0.1
websockets==14.1
selenium==4.16.0
python-telegram-bot==21.0
```

---

## 🛠️ Встановлення

### 1. Клонування репозиторію
```bash
git clone https://github.com/pilkxzc/Plagin-Farm-X.git
cd Plagin-Farm-X
```

### 2. Створення віртуального середовища
```bash
cd python-manager
python -m venv venv

# Windows
venv\Scripts\activate

# Linux/macOS
source venv/bin/activate
```

### 3. Встановлення залежностей
```bash
pip install -r requirements.txt
```

### 4. Налаштування AdsPower
1. Встановіть [AdsPower](https://www.adspower.com/)
2. Створіть браузерні профілі
3. Переконайтесь, що локальний API запущений (порт 50325)

### 5. Створення Telegram бота
1. Напишіть [@BotFather](https://t.me/BotFather) в Telegram
2. Створіть нового бота: `/newbot`
3. Скопіюйте токен бота
4. Додайте бота в групи/канали, які хочете моніторити
5. Вимкніть Privacy Mode в налаштуваннях групи (щоб бот бачив всі повідомлення)

---

## ⚙️ Конфігурація

### Файл `.env`

Створіть файл `python-manager/.env`:

```env
# AdsPower API
ADSPOWER_API_URL=http://local.adspower.net:50325
ADSPOWER_API_KEY=

# Telegram Bot
TELEGRAM_BOT_TOKEN=your_bot_token_here

# Optional: Chrome extension path
EXTENSION_PATH=
```

### Параметри конфігурації

| Параметр | Опис | За замовчуванням |
|----------|------|------------------|
| `ADSPOWER_API_URL` | URL локального API AdsPower | `http://local.adspower.net:50325` |
| `ADSPOWER_API_KEY` | API ключ (необов'язковий для локального) | `""` |
| `TELEGRAM_BOT_TOKEN` | Токен Telegram бота | `""` |
| `EXTENSION_PATH` | Шлях до Chrome розширення | `""` |

---

## 🚀 Запуск

### Графічний режим (GUI)
```bash
cd python-manager
python main.py
```

Відкриється GUI з вкладками:
- **Accounts** - керування акаунтами
- **Tasks** - створення задач (legacy)
- **Executions** - моніторинг виконання
- **Agents** - підключені агенти (legacy)
- **Logs** - логи програми
- **Console** - консоль сервера
- **AdsPower** - синхронізація профілів
- **📱 Telegram** - Telegram інтеграція
- **Presets** - пресети дій
- **🚀 Link Executions** - завдання на посилання
- **⚙️ Settings** - налаштування

### Headless режим (без GUI)
```bash
cd python-manager
uvicorn main:app --host 0.0.0.0 --port 8000 --reload
```

### Перевірка роботи
- REST API: http://localhost:8000
- Документація Swagger: http://localhost:8000/docs
- WebSocket: ws://localhost:8000/ws
- WebSocket логи: ws://localhost:8000/ws/logs

---

## 🖥️ Використання GUI

### Вкладка "Accounts"
1. **Синхронізація з AdsPower**: 
   - Перейдіть на вкладку "AdsPower"
   - Натисніть "Sync All" або "Sync Active Only"
   - Профілі з'являться на вкладці "Accounts"

2. **Редагування акаунта**:
   - Двічі клікніть на акаунт
   - Змініть nickname, status, profile_id
   - Натисніть "Save"

3. **Статуси акаунтів**:
   - `active` - використовується для завдань
   - `disabled` - тимчасово вимкнений
   - `banned` - заблокований Twitter
   - `suspended` - призупинений

### Вкладка "📱 Telegram"

1. **Підключення бота**:
   - Введіть Bot Token
   - Натисніть "▶ Start Bot"
   - Статус має змінитись на "🟢 Connected"

2. **Налаштування моніторингу чату**:
   - Виберіть чат зі списку
   - Натисніть "⚙️ Monitor"
   - Налаштуйте:
     - **Actions**: view, like, retweet, follow
     - **Action Ratios**: % акаунтів для кожної дії
     - **Accounts**: кількість та режим вибору
     - **Filters**: ключові слова, виключення
     - **Limits**: макс. посилань за годину/день
   - Натисніть "💾 Save"

3. **Ручне виконання**:
   - Виберіть посилання з повідомлення
   - Використовуйте кнопки дій або пресети

### Вкладка "🚀 Link Executions"

1. **Створення завдання**:
   - Вставте X.com посилання
   - Виберіть дії
   - Налаштуйте кількість акаунтів
   - Натисніть "Create Execution"

2. **Моніторинг**:
   - Список показує всі завдання
   - Статуси: `pending`, `running`, `completed`, `failed`
   - Деталі: виконані/невдалі акаунти

3. **Керування**:
   - "Cancel" - скасувати pending завдання
   - "Delete" - видалити завдання
   - "Clear Completed" - очистити завершені

### Вкладка "⚙️ Settings"

| Налаштування | Опис |
|--------------|------|
| Max daily uses per account | Скільки разів акаунт може використовуватись за день |
| Max concurrent browsers | Скільки браузерів відкрито одночасно |
| Delay between accounts | Затримка між акаунтами (секунди) |
| Delay between actions | Затримка між діями в одному браузері |
| Close browser after action | Закривати браузер після виконання |
| One account = one link | Акаунт не може двічі обробити те саме посилання |

---

## 🤖 Telegram Bot

### Команди бота
| Команда | Опис |
|---------|------|
| `/start` | Привітання та інструкції |
| `/help` | Допомога |
| `/status` | Статус системи |
| `/queue` | Черга завдань |

### Формат прогрес-повідомлення
Коли виявлено X.com посилання в моніторному чаті:

```
⏳ Виконання...

📎 `status/123456...`
[▓▓▓▓░░░░░░] 40%
👥 4/10 акаунтів
✅ 3 | ❌ 1
⏱ Залишилось: ~2хв 15с
```

Після завершення:

```
✅ Успішно виконано

📎 `status/123456...`
[▓▓▓▓▓▓▓▓▓▓] 100%
👥 10/10 акаунтів
✅ 9 | ❌ 1
⏱ Час: 3хв 45с
```

### Фільтри моніторингу

| Фільтр | Опис | Приклад |
|--------|------|---------|
| Keywords | Обробляти тільки якщо є слова | `airdrop, whitelist` |
| Exclude | Пропускати якщо є слова | `spam, ad` |
| Thread IDs | Тільки конкретні топіки | `123, 456` |
| From Users | Тільки від конкретних користувачів | `@admin, @mod` |

---

## 📡 API Reference

### Акаунти

#### Створити акаунт
```http
POST /api/accounts
Content-Type: application/json

{
  "account_hash": "unique-hash-or-sha256",
  "nickname": "@username",
  "adspower_profile_id": "abc123",
  "profile_number": 1,
  "status": "active"
}
```

#### Отримати всі акаунти
```http
GET /api/accounts
```

#### Отримати акаунт
```http
GET /api/accounts/{account_hash}
```

#### Оновити акаунт
```http
PUT /api/accounts/{account_hash}
Content-Type: application/json

{
  "nickname": "@new_username",
  "status": "disabled"
}
```

#### Видалити акаунт
```http
DELETE /api/accounts/{account_hash}
```

---

### Link Executions

#### Створити завдання
```http
POST /api/link-executions
Content-Type: application/json

{
  "link": "https://x.com/user/status/123456789",
  "actions": ["view", "like"],
  "action_ratios": {"view": 100, "like": 50},
  "accounts_count": 10,
  "accounts_mode": "random",
  "delay_min": 5,
  "delay_max": 30,
  "source": "telegram",
  "source_chat_id": -1001234567890
}
```

#### Отримати всі завдання
```http
GET /api/link-executions
```

#### Отримати завдання
```http
GET /api/link-executions/{exec_id}
```

#### Оновити progress_message_id
```http
PATCH /api/link-executions/{exec_id}/progress-message
Content-Type: application/json

{
  "progress_message_id": 12345
}
```

#### Видалити завдання
```http
DELETE /api/link-executions/{exec_id}
```

---

### Chat Monitor Settings

#### Отримати всі налаштування
```http
GET /api/chat-monitor
```

#### Отримати налаштування чату
```http
GET /api/chat-monitor/{chat_id}
```

#### Створити/оновити налаштування
```http
POST /api/chat-monitor/{chat_id}
Content-Type: application/json

{
  "chat_title": "My Group",
  "chat_type": "supergroup",
  "enabled": true,
  "actions": ["view", "like"],
  "action_ratios": {"view": 100, "like": 50},
  "accounts_count": 5,
  "accounts_mode": "random",
  "delay_min": 5,
  "delay_max": 30,
  "filter_keywords": ["airdrop"],
  "filter_exclude": ["spam"],
  "max_links_per_hour": 10,
  "max_links_per_day": 50
}
```

#### Видалити налаштування
```http
DELETE /api/chat-monitor/{chat_id}
```

#### Увімкнути/вимкнути моніторинг
```http
POST /api/chat-monitor/{chat_id}/toggle
```

---

### Execution Settings

#### Отримати налаштування
```http
GET /api/execution-settings
```

#### Оновити налаштування
```http
PUT /api/execution-settings
Content-Type: application/json

{
  "max_daily_uses_per_account": 10,
  "max_concurrent_browsers": 3,
  "delay_between_accounts_min": 5,
  "delay_between_accounts_max": 15,
  "close_browser_after_action": true,
  "one_account_one_link": true
}
```

---

### AdsPower

#### Список профілів
```http
GET /api/adspower/profiles
```

#### Синхронізація профілів
```http
POST /api/adspower/sync
```

#### Запустити профіль
```http
GET /api/adspower/profiles/{user_id}/start
```

#### Зупинити профіль
```http
GET /api/adspower/profiles/{user_id}/stop
```

---

### Telegram

#### Отримати чати
```http
GET /api/telegram/chats
```

#### Отримати повідомлення
```http
GET /api/telegram/messages?chat_id={chat_id}&limit=100
```

#### Зберегти повідомлення
```http
POST /api/telegram/save-message
Content-Type: application/json

{
  "message_id": 123,
  "chat_id": -1001234567890,
  "chat_title": "My Group",
  "sender_name": "John Doe",
  "text": "Check this: https://x.com/user/status/123",
  "date": "2025-01-07T12:00:00",
  "x_links": ["https://x.com/user/status/123"]
}
```

---

## 🔌 WebSocket Protocol

### Підключення агента
```
ws://localhost:8000/ws?account_hash=unique-hash
```

### Підключення для логів (GUI)
```
ws://localhost:8000/ws/logs
```

### Agent → Server

**Heartbeat:**
```json
{
  "type": "heartbeat",
  "account_hash": "hash",
  "timestamp": "2025-01-07T12:00:00",
  "active_executions": []
}
```

**Status:**
```json
{
  "type": "status",
  "execution_id": "abc123",
  "status": "success",
  "log": "Completed like action",
  "error": null
}
```

### Server → Agent

**Command:**
```json
{
  "type": "command",
  "command_id": "cmd-123",
  "execution_id": "exec-456",
  "params": {
    "type": "click",
    "selector": "[data-testid='like']"
  }
}
```

---

## 📊 Моделі даних

### Account
```python
class Account:
    account_hash: str           # Унікальний ідентифікатор
    nickname: str               # Twitter handle (@username)
    status: str                 # active | disabled | banned | suspended
    adspower_profile_id: str    # ID профілю в AdsPower
    profile_number: int         # Номер профілю
    last_used: str              # ISO timestamp останнього використання
    today_uses: int             # Використань сьогодні
    total_uses: int             # Всього використань
    executed_links: List[str]   # Оброблені посилання (останні 100)
```

### LinkExecution
```python
class LinkExecution:
    id: str                     # Унікальний ID
    link: str                   # X.com посилання
    actions: List[str]          # ["view", "like", "retweet", "follow"]
    action_ratios: Dict[str, int]  # {"view": 100, "like": 50}
    source: str                 # manual | telegram | preset
    source_chat_id: int         # ID Telegram чату (якщо з Telegram)
    source_message: str         # Текст повідомлення
    
    accounts_count: int         # Кількість акаунтів
    accounts_mode: str          # random | sequential | all
    delay_min: int              # Мін. затримка між акаунтами
    delay_max: int              # Макс. затримка
    
    status: str                 # pending | running | completed | failed
    created_at: str             # Час створення
    started_at: str             # Час початку
    completed_at: str           # Час завершення
    
    executed_accounts: List[str]  # Успішно виконані
    failed_accounts: List[str]    # Невдалі
    current_account: str          # Поточний акаунт
    logs: List[str]               # Логи
    error: str                    # Помилка (якщо є)
    
    progress_message_id: int    # ID Telegram повідомлення для редагування
```

### ChatMonitorSettings
```python
class ChatMonitorSettings:
    chat_id: int                # ID Telegram чату
    chat_title: str             # Назва чату
    chat_type: str              # group | channel | supergroup
    enabled: bool               # Увімкнено
    
    actions: List[str]          # Дії для виконання
    action_ratios: Dict[str, int]  # Співвідношення дій
    accounts_count: int         # Кількість акаунтів
    accounts_mode: str          # Режим вибору
    delay_min: int              # Мін. затримка
    delay_max: int              # Макс. затримка
    
    filter_keywords: List[str]  # Фільтр: ключові слова
    filter_exclude: List[str]   # Фільтр: виключення
    filter_thread_ids: List[int]  # Фільтр: топіки
    filter_from_users: List[str]  # Фільтр: користувачі
    
    max_links_per_hour: int     # Ліміт за годину
    max_links_per_day: int      # Ліміт за день
    
    links_processed_today: int  # Оброблено сьогодні
    links_processed_total: int  # Всього оброблено
```

### ExecutionSettings
```python
class ExecutionSettings:
    max_daily_uses_per_account: int = 10
    max_concurrent_browsers: int = 3
    delay_between_accounts_min: int = 5
    delay_between_accounts_max: int = 15
    delay_between_actions_min: int = 2
    delay_between_actions_max: int = 5
    close_browser_after_action: bool = True
    one_account_one_link: bool = True
```

---

## 💾 База даних

Дані зберігаються в `python-manager/data.json`:

```json
{
  "accounts": {
    "hash1": {...},
    "hash2": {...}
  },
  "tasks": {},
  "executions": {},
  "link_executions": {
    "exec_id_1": {...},
    "exec_id_2": {...}
  },
  "execution_settings": {...},
  "telegram_messages": [...],
  "telegram_chats": {...},
  "chat_monitor_settings": {
    "-1001234567890": {...}
  },
  "presets": {...}
}
```

---

## 🔧 Troubleshooting

### AdsPower не підключається
1. Переконайтесь, що AdsPower запущений
2. Перевірте порт 50325: `http://local.adspower.net:50325/api/v1/user/list`
3. Перевірте firewall налаштування

### Telegram бот не бачить повідомлення
1. Бот має бути адміном групи
2. Вимкніть Privacy Mode: Group Settings → Bot Settings → Privacy Mode: OFF
3. Перевірте токен бота

### Selenium не підключається
```
Error: cannot parse debuggerAddress
```
**Рішення**: Система використовує Remote WebDriver. Переконайтесь, що AdsPower повертає правильну адресу `ws.selenium`.

### Акаунти не обираються для завдання
1. Перевірте статус акаунтів (має бути `active`)
2. Перевірте денний ліміт використань
3. Якщо `one_account_one_link=True`, перевірте чи акаунт вже обробляв це посилання
4. Перевірте чи є `adspower_profile_id`

### Telegram повідомлення не редагується
```
Error: message is not modified
```
Це нормально - Telegram API повертає помилку якщо текст не змінився.

---

## 🗂️ Структура проекту (Legacy)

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

---

## 👥 Автори

- **pilkxzc** - *Initial work* - [GitHub](https://github.com/pilkxzc)

---

## 🙏 Подяки

- [AdsPower](https://www.adspower.com/) - браузерні профілі
- [python-telegram-bot](https://python-telegram-bot.org/) - Telegram API
- [FastAPI](https://fastapi.tiangolo.com/) - REST API framework
- [Selenium](https://www.selenium.dev/) - автоматизація браузера

---

<p align="center">
  <b>⭐ Star this repo if you find it useful!</b>
</p>
