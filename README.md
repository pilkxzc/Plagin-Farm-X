# 🚀 Plagin-Farm-X

<div align="center">

**Автоматизована система для керування Twitter/X.com активностями через AdsPower браузерні профілі з інтеграцією Telegram бота.**

[![Python](https://img.shields.io/badge/Python-3.10+-3776AB?style=for-the-badge&logo=python&logoColor=white)](https://python.org)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.110-009688?style=for-the-badge&logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com)
[![Selenium](https://img.shields.io/badge/Selenium-4.16-43B02A?style=for-the-badge&logo=selenium&logoColor=white)](https://selenium.dev)
[![Telegram](https://img.shields.io/badge/Telegram_Bot-21.3-26A5E4?style=for-the-badge&logo=telegram&logoColor=white)](https://python-telegram-bot.org)
[![License](https://img.shields.io/badge/License-MIT-yellow?style=for-the-badge)](LICENSE)

<img src="https://raw.githubusercontent.com/pilkxzc/Plagin-Farm-X/main/docs/preview.png" alt="Preview" width="800">

[🚀 Швидкий старт](#-швидкий-старт) •
[📖 Документація](#-зміст) •
[🐛 Баг-репорт](https://github.com/pilkxzc/Plagin-Farm-X/issues) •
[💡 Ідеї](https://github.com/pilkxzc/Plagin-Farm-X/discussions)

</div>

---

## 📋 Зміст

<details open>
<summary><b>🎯 Основне</b></summary>

- [Огляд](#-огляд)
- [Функціональність](#-функціональність)
- [Швидкий старт](#-швидкий-старт)
- [Демо](#-демо)
</details>

<details>
<summary><b>⚙️ Встановлення та налаштування</b></summary>

- [Вимоги](#-вимоги)
- [Встановлення](#-встановлення)
- [Конфігурація](#-конфігурація)
- [Запуск](#-запуск)
</details>

<details>
<summary><b>📱 Використання</b></summary>

- [Використання GUI](#-використання-gui)
- [Telegram Bot](#-telegram-bot)
- [Пресети](#-пресети)
- [Налаштування виконання](#-налаштування-виконання)
</details>

<details>
<summary><b>🔧 Технічна документація</b></summary>

- [Архітектура](#-архітектура)
- [API Reference](#-api-reference)
- [WebSocket Protocol](#-websocket-protocol)
- [Моделі даних](#-моделі-даних)
- [База даних](#-база-даних)
</details>

<details>
<summary><b>❓ Допомога</b></summary>

- [FAQ](#-faq)
- [Troubleshooting](#-troubleshooting)
- [Контакти](#-контакти)
</details>

---

## 🌟 Огляд

**Plagin-Farm-X** — це комплексне рішення для автоматизації активностей на Twitter/X.com з використанням множинних браузерних профілів AdsPower. 

### Що це вміє?

| Функція | Опис |
|---------|------|
| 🤖 **Автоматизація X.com** | Автоматично виконує перегляди, лайки, ретвіти та підписки |
| 📱 **Telegram інтеграція** | Моніторить чати, автоматично створює завдання при появі посилань |
| 👥 **Керування акаунтами** | Підтримка сотень браузерних профілів через AdsPower |
| 📊 **Real-time прогрес** | Прогрес-бар в Telegram з редагуванням повідомлення в реальному часі |
| ⚡ **Відновлення** | Продовжує виконання після перезапуску програми |
| 🎛️ **Гнучкі налаштування** | Пресети, співвідношення дій, фільтри, ліміти |

### Для кого?

- 🎯 **SMM-менеджери** — масштабування активності на X.com
- 🚀 **Криптопроекти** — автоматизація амбасадорських програм  
- 📈 **Маркетологи** — збільшення охоплення постів
- 🤝 **Спільноти** — координація активностей учасників

---

## ✨ Функціональність

### 🔐 Керування акаунтами

<table>
<tr>
<td width="50%">

**Можливості:**
- ✅ Синхронізація з AdsPower профілями
- ✅ Автоматичне отримання Twitter handle
- ✅ Статуси: `active`, `disabled`, `banned`, `suspended`
- ✅ Денний ліміт використань
- ✅ Історія виконання (останні 100 посилань)
- ✅ Правило "1 акаунт = 1 посилання"

</td>
<td width="50%">

**Режими вибору акаунтів:**

| Режим | Опис |
|-------|------|
| `random` | Випадковий вибір |
| `sequential` | По порядку |
| `all` | Всі доступні |

</td>
</tr>
</table>

### 📱 Telegram інтеграція

```
┌─────────────────────────────────────────────────────────────┐
│  📱 Telegram Group                                          │
│                                                             │
│  @admin: Check this https://x.com/user/status/123456        │
│                                                             │
│  🤖 Bot:                                                    │
│  ┌─────────────────────────────────────────────────────┐   │
│  │ ⏳ *Виконання...*                                   │   │
│  │                                                     │   │
│  │ 📎 `status/123456...`                              │   │
│  │ [▓▓▓▓▓▓░░░░] 60%                                  │   │
│  │ 👥 6/10 акаунтів                                   │   │
│  │ ✅ 5 | ❌ 1                                        │   │
│  │ ⏱ Залишилось: ~1хв 30с                            │   │
│  └─────────────────────────────────────────────────────┘   │
│                                                             │
└─────────────────────────────────────────────────────────────┘
```

**Функції:**
- 🔍 **Моніторинг чатів** — автоматичне виявлення X.com посилань
- ⚡ **Авто-виконання** — миттєве створення завдань
- 📊 **Live прогрес** — редагування повідомлення в реальному часі
- 🎯 **Фільтри** — ключові слова, виключення, конкретні користувачі
- 🚫 **Ліміти** — обмеження посилань за годину/день
- ✅ **Підсумки** — звіт про виконання після завершення

### ⚡ Система виконання

```
┌──────────────┐     ┌──────────────┐     ┌──────────────┐
│   Telegram   │────▶│    Queue     │────▶│   Executor   │
│   Message    │     │   Manager    │     │              │
└──────────────┘     └──────────────┘     └──────┬───────┘
                                                 │
                     ┌───────────────────────────┼───────────────────────────┐
                     │                           │                           │
              ┌──────▼──────┐             ┌──────▼──────┐             ┌──────▼──────┐
              │  Browser 1  │             │  Browser 2  │             │  Browser 3  │
              │  @user1     │             │  @user2     │             │  @user3     │
              └─────────────┘             └─────────────┘             └─────────────┘
```

| Налаштування | Опис | Діапазон |
|--------------|------|----------|
| **Паралельні браузери** | Скільки одночасно відкрито | 1-10 |
| **Затримка між акаунтами** | Пауза між переключеннями | 5-120 сек |
| **Затримка між діями** | Пауза між view/like/retweet | 1-30 сек |
| **Відновлення** | Продовжує після рестарту | Автоматично |

### 🎛️ Підтримувані дії

<table>
<tr>
<th>Дія</th>
<th>Опис</th>
<th>Селектор</th>
</tr>
<tr>
<td>👁️ <b>View</b></td>
<td>Перегляд поста (скрол до видимості)</td>
<td><code>article[data-testid="tweet"]</code></td>
</tr>
<tr>
<td>❤️ <b>Like</b></td>
<td>Поставити лайк</td>
<td><code>[data-testid="like"]</code></td>
</tr>
<tr>
<td>🔄 <b>Retweet</b></td>
<td>Зробити ретвіт</td>
<td><code>[data-testid="retweet"]</code></td>
</tr>
<tr>
<td>➕ <b>Follow</b></td>
<td>Підписатися на автора</td>
<td><code>[data-testid*="follow"]</code></td>
</tr>
<tr>
<td>💬 <b>Reply</b></td>
<td>Відповісти на пост <i>(скоро)</i></td>
<td><code>[data-testid="reply"]</code></td>
</tr>
<tr>
<td>🔖 <b>Bookmark</b></td>
<td>Зберегти в закладки <i>(скоро)</i></td>
<td><code>[data-testid="bookmark"]</code></td>
</tr>
</table>

---

## 🚀 Швидкий старт

### 5 хвилин до запуску

```bash
# 1. Клонувати репозиторій
git clone https://github.com/pilkxzc/Plagin-Farm-X.git
cd Plagin-Farm-X/python-manager

# 2. Створити віртуальне середовище
python -m venv venv
venv\Scripts\activate  # Windows
# source venv/bin/activate  # Linux/macOS

# 3. Встановити залежності
pip install -r requirements.txt

# 4. Запустити
python main.py
```

### Перші кроки

1. **Запустіть AdsPower** та створіть кілька браузерних профілів
2. **Відкрийте GUI** (`python main.py`)
3. **Синхронізуйте профілі**: вкладка `AdsPower` → `Sync All`
4. **Підключіть Telegram бота**: вкладка `📱 Telegram` → введіть токен → `Start Bot`
5. **Налаштуйте моніторинг чату**: виберіть чат → `⚙️ Monitor` → налаштуйте дії → `💾 Save`
6. **Готово!** Тепер при появі X.com посилання в чаті автоматично створиться завдання

---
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

| Ендпоінт | URL | Опис |
|----------|-----|------|
| 🌐 REST API | http://localhost:8000 | Головна сторінка |
| 📚 Swagger | http://localhost:8000/docs | Інтерактивна документація API |
| 📖 ReDoc | http://localhost:8000/redoc | Альтернативна документація |
| 🔌 WebSocket | ws://localhost:8000/ws | Для агентів |
| 📋 Logs WS | ws://localhost:8000/ws/logs | Для GUI консолі |

---

## 🖥️ Використання GUI

### Огляд інтерфейсу

```
┌────────────────────────────────────────────────────────────────────────┐
│  Plagin-Farm-X Manager                                          [─][□][×] │
├────────────────────────────────────────────────────────────────────────┤
│ ┌──────────────────────────────────────────────────────────────────┐  │
│ │ Accounts │ AdsPower │ 📱 Telegram │ 🚀 Executions │ ⚙️ Settings │  │
│ └──────────────────────────────────────────────────────────────────┘  │
│                                                                        │
│  ┌────────────────────────┐  ┌──────────────────────────────────────┐ │
│  │   📋 Account List      │  │  📊 Details / Actions                │ │
│  │                        │  │                                      │ │
│  │  ● @user1    active    │  │  Nickname: @user1                   │ │
│  │  ● @user2    active    │  │  Profile: kyowi3a                   │ │
│  │  ○ @user3    disabled  │  │  Status: active                     │ │
│  │  ✕ @user4    banned    │  │  Today uses: 3/10                   │ │
│  │                        │  │  Last used: 2025-01-07 12:30        │ │
│  └────────────────────────┘  └──────────────────────────────────────┘ │
│                                                                        │
│  ┌─────────────────────────────────────────────────────────────────┐  │
│  │ 📜 Console                                                      │  │
│  │ [03:15:22] ✓ Started execution for x.com/user/status/123       │  │
│  │ [03:15:25] ▶ [1/10] @user1 - Opening browser...                │  │
│  │ [03:15:30] ✅ @user1 - Completed view, like                    │  │
│  └─────────────────────────────────────────────────────────────────┘  │
└────────────────────────────────────────────────────────────────────────┘
```

### 📋 Вкладка "Accounts"

<details open>
<summary><b>Керування акаунтами</b></summary>

**Синхронізація з AdsPower:**
1. Перейдіть на вкладку `AdsPower`
2. Натисніть `🔄 Sync All` або `Sync Active Only`
3. Профілі з'являться на вкладці `Accounts`

**Редагування акаунта:**
1. Двічі клікніть на акаунт у списку
2. Відредагуйте поля:
   - `Nickname` — Twitter handle (@username)
   - `Status` — статус акаунта
   - `Profile ID` — ID профілю AdsPower
3. Натисніть `💾 Save`

**Статуси акаунтів:**

| Статус | Іконка | Опис | Використовується |
|--------|--------|------|------------------|
| `active` | 🟢 | Активний, готовий до роботи | ✅ Так |
| `disabled` | ⚪ | Тимчасово вимкнений | ❌ Ні |
| `banned` | 🔴 | Заблокований Twitter | ❌ Ні |
| `suspended` | 🟡 | Призупинений | ❌ Ні |

**Масові дії:**
- `Select All` — вибрати всі акаунти
- `Enable Selected` — активувати вибрані
- `Disable Selected` — деактивувати вибрані
- `Delete Selected` — видалити вибрані

</details>

### 📱 Вкладка "Telegram"

<details open>
<summary><b>Telegram інтеграція</b></summary>

**1. Підключення бота:**

```
┌─────────────────────────────────────────────────┐
│ 🤖 Telegram Bot                                 │
├─────────────────────────────────────────────────┤
│ Bot Token: [123456789:ABCdef...          ] 👁️  │
│                                                 │
│ Status: 🟢 Connected as @my_farm_bot           │
│                                                 │
│ [▶ Start Bot]  [⏹ Stop Bot]                    │
└─────────────────────────────────────────────────┘
```

1. Введіть токен бота в поле `Bot Token`
2. Натисніть `▶ Start Bot`
3. Статус має змінитись на `🟢 Connected`

**2. Налаштування моніторингу чату:**

```
┌─────────────────────────────────────────────────┐
│ ⚙️ Chat Monitor Settings                        │
├─────────────────────────────────────────────────┤
│ Chat: Ambassadors Group                         │
│ Type: supergroup                                │
│                                                 │
│ ☑️ Enable monitoring                            │
│                                                 │
│ 📌 Actions:                                     │
│ ☑️ view  [100%]  ☑️ like  [85%]                │
│ ☐ retweet [___%]  ☐ follow [___%]              │
│                                                 │
│ 👥 Accounts: [40] Mode: [random ▼]             │
│                                                 │
│ ⏱️ Delay: [5] - [30] seconds                    │
│                                                 │
│ 🔍 Filters:                                     │
│ Keywords: [airdrop, whitelist]                 │
│ Exclude:  [spam, ad]                           │
│                                                 │
│ 🚫 Limits:                                      │
│ Per hour: [10]  Per day: [50]                  │
│                                                 │
│ [💾 Save]  [🗑️ Delete]  [❌ Cancel]             │
└─────────────────────────────────────────────────┘
```

**Параметри моніторингу:**

| Параметр | Опис | Приклад |
|----------|------|---------|
| **Actions** | Які дії виконувати | view, like |
| **Action Ratios** | % акаунтів для кожної дії | view: 100%, like: 85% |
| **Accounts** | Скільки акаунтів використовувати | 40 |
| **Mode** | Як вибирати акаунти | random |
| **Delay** | Затримка між акаунтами | 5-30 сек |
| **Keywords** | Обробляти тільки з цими словами | airdrop |
| **Exclude** | Пропускати з цими словами | spam |
| **Limits** | Обмеження кількості | 10/год, 50/день |

</details>

### 🚀 Вкладка "Link Executions"

<details open>
<summary><b>Керування завданнями</b></summary>

**Створення завдання вручну:**

```
┌─────────────────────────────────────────────────┐
│ 🔗 New Link Execution                           │
├─────────────────────────────────────────────────┤
│ Link: [https://x.com/user/status/123456    ]   │
│                                                 │
│ Actions:                                        │
│ ☑️ view [100%] ☑️ like [50%] ☐ retweet ☐ follow│
│                                                 │
│ Accounts: [10] Mode: [random ▼]                │
│ Delay: [5] - [15] seconds                      │
│                                                 │
│ [🚀 Create Execution]                           │
└─────────────────────────────────────────────────┘
```

**Список завдань:**

```
┌─────────────────────────────────────────────────────────────────────┐
│ 📋 Executions                                        [🗑️ Clear Done] │
├───────┬────────────────────┬──────────┬──────────┬─────────────────┤
│ ID    │ Link               │ Status   │ Progress │ Actions         │
├───────┼────────────────────┼──────────┼──────────┼─────────────────┤
│ a1b2c │ status/123456...   │ 🟢 done  │ 10/10    │ [📋] [🗑️]      │
│ d3e4f │ status/789012...   │ 🔵 run   │ 5/15     │ [⏹] [📋]       │
│ g5h6i │ status/345678...   │ ⚪ wait  │ 0/20     │ [▶] [🗑️]       │
└───────┴────────────────────┴──────────┴──────────┴─────────────────┘
```

**Статуси завдань:**

| Статус | Іконка | Опис |
|--------|--------|------|
| `pending` | ⚪ | В черзі, очікує виконання |
| `running` | 🔵 | Виконується зараз |
| `completed` | 🟢 | Успішно завершено |
| `failed` | 🔴 | Помилка виконання |
| `cancelled` | ⚫ | Скасовано користувачем |

</details>

### ⚙️ Вкладка "Settings"

<details open>
<summary><b>Глобальні налаштування</b></summary>

```
┌─────────────────────────────────────────────────────────────────────┐
│ ⚙️ Execution Settings                                               │
├─────────────────────────────────────────────────────────────────────┤
│                                                                     │
│ 👥 Account Limits                                                   │
│ ├─ Max daily uses per account:    [10    ]                         │
│ └─ One account = one link:        [☑️]                              │
│                                                                     │
│ 🖥️ Browser Settings                                                 │
│ ├─ Max concurrent browsers:       [3     ]                         │
│ └─ Close browser after action:    [☑️]                              │
│                                                                     │
│ ⏱️ Delays                                                           │
│ ├─ Between accounts (min):        [5     ] seconds                 │
│ ├─ Between accounts (max):        [15    ] seconds                 │
│ ├─ Between actions (min):         [2     ] seconds                 │
│ └─ Between actions (max):         [5     ] seconds                 │
│                                                                     │
│                                      [💾 Save Settings]             │
└─────────────────────────────────────────────────────────────────────┘
```

| Налаштування | Опис | Рекомендація |
|--------------|------|--------------|
| **Max daily uses** | Скільки разів акаунт може використовуватись за день | 5-15 |
| **One account = one link** | Акаунт не обробляє посилання двічі | ✅ Увімкнути |
| **Max concurrent browsers** | Скільки браузерів одночасно | 2-5 |
| **Close browser after** | Закривати браузер після дій | ✅ Увімкнути |
| **Delay between accounts** | Затримка при переключенні | 5-30 сек |
| **Delay between actions** | Затримка між view/like/etc | 2-10 сек |

</details>

---

## 🤖 Telegram Bot

### Як це працює

```
┌─────────────────────────────────────────────────────────────────┐
│                        WORKFLOW                                 │
├─────────────────────────────────────────────────────────────────┤
│                                                                 │
│  1️⃣ User posts link      2️⃣ Bot detects        3️⃣ Auto-execute │
│  ┌─────────────────┐     ┌─────────────────┐    ┌─────────────┐│
│  │ @admin:         │────▶│ 🔍 X.com link   │───▶│ Create task ││
│  │ Check this:     │     │    detected!    │    │ Start exec  ││
│  │ x.com/status/123│     └─────────────────┘    └──────┬──────┘│
│  └─────────────────┘                                   │       │
│                                                        ▼       │
│  4️⃣ Progress updates     5️⃣ Browser work        6️⃣ Complete   │
│  ┌─────────────────┐     ┌─────────────────┐    ┌─────────────┐│
│  │ ⏳ Виконання... │◀────│ 🌐 Open profile │◀───│ ✅ Done!    ││
│  │ [▓▓▓░░░] 50%   │     │ 👁️ View tweet   │    │ 10/10 accs  ││
│  │ 5/10 accounts  │     │ ❤️ Like tweet   │    │ ✅8 ❌2     ││
│  └─────────────────┘     └─────────────────┘    └─────────────┘│
│         ▲                                              │       │
│         └──────────────────────────────────────────────┘       │
│                    Real-time message editing                    │
└─────────────────────────────────────────────────────────────────┘
```

### Формати повідомлень

**📊 Прогрес виконання (редагується в реальному часі):**

```
⏳ *Виконання...*

📎 `status/123456...`
[▓▓▓▓▓▓░░░░] 60%
👥 6/10 акаунтів
✅ 5 | ❌ 1
⏱ Залишилось: ~1хв 30с
```

**✅ Успішне завершення:**

```
✅ *Виконано успішно!*

📎 `status/123456...`
[▓▓▓▓▓▓▓▓▓▓] 100%
👥 10/10 акаунтів
✅ 9 | ❌ 1
⏱ Час: 3хв 45с

📋 Деталі:
- View: 10 ✓
- Like: 8 ✓ (85% ratio)
```

**❌ Помилка:**

```
❌ *Помилка виконання*

📎 `status/123456...`
Причина: AdsPower API timeout

Спробуйте ще раз або перевірте:
1. AdsPower запущений
2. Профілі доступні
3. Інтернет з'єднання
```

### Фільтри моніторингу

<table>
<tr>
<th>Фільтр</th>
<th>Опис</th>
<th>Приклад</th>
<th>Результат</th>
</tr>
<tr>
<td><b>Keywords</b></td>
<td>Обробляти ТІЛЬКИ якщо є слова</td>
<td><code>airdrop, whitelist</code></td>
<td>✅ "New airdrop link: x.com/..."<br>❌ "Check this: x.com/..."</td>
</tr>
<tr>
<td><b>Exclude</b></td>
<td>НЕ обробляти якщо є слова</td>
<td><code>spam, ad, #ad</code></td>
<td>✅ "New post: x.com/..."<br>❌ "Spam link #ad x.com/..."</td>
</tr>
<tr>
<td><b>From Users</b></td>
<td>Тільки від конкретних користувачів</td>
<td><code>@admin, @moderator</code></td>
<td>✅ Повідомлення від @admin<br>❌ Повідомлення від @random</td>
</tr>
<tr>
<td><b>Thread IDs</b></td>
<td>Тільки конкретні топіки (форум)</td>
<td><code>123, 456</code></td>
<td>✅ Повідомлення в топіку 123<br>❌ Повідомлення в топіку 789</td>
</tr>
</table>

---

## 🎛️ Пресети

### Що таке пресети?

Пресети — це збережені конфігурації для швидкого застосування. Замість налаштовувати кожен раз, ви можете зберегти улюблені комбінації та використовувати їх одним кліком.

### Приклади пресетів

<table>
<tr>
<th>Пресет</th>
<th>Дії</th>
<th>Акаунти</th>
<th>Використання</th>
</tr>
<tr>
<td>🔥 <b>Full Engagement</b></td>
<td>view 100%, like 100%, retweet 50%</td>
<td>50, random</td>
<td>Важливі пости проекту</td>
</tr>
<tr>
<td>👁️ <b>Views Only</b></td>
<td>view 100%</td>
<td>100, all</td>
<td>Збільшення переглядів</td>
</tr>
<tr>
<td>❤️ <b>Soft Engagement</b></td>
<td>view 100%, like 30%</td>
<td>20, random</td>
<td>Природня активність</td>
</tr>
<tr>
<td>🚀 <b>Viral Push</b></td>
<td>view 100%, like 80%, retweet 80%</td>
<td>all, sequential</td>
<td>Максимальне поширення</td>
</tr>
</table>

### Створення пресету

1. Перейдіть на вкладку `Presets`
2. Натисніть `➕ New Preset`
3. Налаштуйте:
   - **Name** — назва пресету
   - **Actions** — які дії включити
   - **Ratios** — відсоток для кожної дії
   - **Accounts** — кількість та режим
   - **Delays** — затримки
4. Натисніть `💾 Save`

---

## 🏗️ Архітектура

### Загальна схема

```
┌─────────────────────────────────────────────────────────────────────────┐
│                           PLAGIN-FARM-X                                 │
├─────────────────────────────────────────────────────────────────────────┤
│                                                                         │
│    ┌─────────────┐         ┌─────────────────────┐                     │
│    │  Telegram   │◀───────▶│     FastAPI         │                     │
│    │    Bot      │         │     Server          │                     │
│    │             │   WS    │   (main.py)         │                     │
│    └─────────────┘         └──────────┬──────────┘                     │
│                                       │                                 │
│           ┌───────────────────────────┼───────────────────────────┐    │
│           │                           │                           │    │
│           ▼                           ▼                           ▼    │
│    ┌─────────────┐         ┌─────────────────┐         ┌─────────────┐│
│    │   Tkinter   │         │   Execution     │         │  AdsPower   ││
│    │     GUI     │◀───────▶│    Engine       │────────▶│   Client    ││
│    │             │         │                 │         │             ││
│    └─────────────┘         └────────┬────────┘         └──────┬──────┘│
│                                     │                         │        │
│                                     ▼                         ▼        │
│                            ┌─────────────────┐      ┌─────────────────┐│
│                            │    Selenium     │      │    AdsPower     ││
│                            │   WebDriver     │◀────▶│      API        ││
│                            └────────┬────────┘      │  :50325         ││
│                                     │               └─────────────────┘│
│                                     ▼                                  │
│                            ┌─────────────────┐                         │
│                            │  Chrome Profiles │                        │
│                            │  (via AdsPower)  │                        │
│                            └─────────────────┘                         │
└─────────────────────────────────────────────────────────────────────────┘
```

### Компоненти системи

<table>
<tr>
<th>Компонент</th>
<th>Файл</th>
<th>Опис</th>
<th>Технології</th>
</tr>
<tr>
<td>🌐 <b>FastAPI Server</b></td>
<td><code>main.py</code></td>
<td>REST API, WebSocket, виконання завдань</td>
<td>FastAPI, Uvicorn, Pydantic</td>
</tr>
<tr>
<td>🖥️ <b>GUI</b></td>
<td><code>main.py</code></td>
<td>Графічний інтерфейс користувача</td>
<td>Tkinter, ttk</td>
</tr>
<tr>
<td>🤖 <b>Telegram Bot</b></td>
<td><code>telegram_bot.py</code></td>
<td>Моніторинг чатів, сповіщення, прогрес</td>
<td>python-telegram-bot, aiohttp</td>
</tr>
<tr>
<td>🦊 <b>AdsPower Client</b></td>
<td><code>main.py</code></td>
<td>API для керування профілями</td>
<td>requests, aiohttp</td>
</tr>
<tr>
<td>🌍 <b>Selenium</b></td>
<td><code>main.py</code></td>
<td>Автоматизація браузера</td>
<td>selenium, Remote WebDriver</td>
</tr>
<tr>
<td>💾 <b>State</b></td>
<td><code>data.json</code></td>
<td>Збереження даних</td>
<td>JSON</td>
</tr>
</table>

### Потоки даних

```
┌────────────────────────────────────────────────────────────────────┐
│                        DATA FLOW                                   │
├────────────────────────────────────────────────────────────────────┤
│                                                                    │
│  Telegram Message                                                  │
│       │                                                            │
│       ▼                                                            │
│  ┌─────────────┐    ┌─────────────┐    ┌─────────────┐            │
│  │ Bot Handler │───▶│ Link Parser │───▶│ Filter Check │           │
│  └─────────────┘    └─────────────┘    └──────┬──────┘            │
│                                               │                    │
│                                    ┌──────────┴──────────┐        │
│                                    ▼                     ▼        │
│                              [PASSED]               [REJECTED]    │
│                                    │                     │        │
│                                    ▼                     ▼        │
│                          ┌─────────────────┐      (ignore)        │
│                          │ Create Execution │                      │
│                          └────────┬────────┘                       │
│                                   │                                │
│                                   ▼                                │
│                          ┌─────────────────┐                       │
│                          │  Execution Queue │                      │
│                          └────────┬────────┘                       │
│                                   │                                │
│                                   ▼                                │
│  ┌────────────────────────────────────────────────────────────┐   │
│  │                    EXECUTION ENGINE                         │   │
│  │                                                             │   │
│  │  for account in selected_accounts:                         │   │
│  │      1. Open AdsPower profile                              │   │
│  │      2. Connect Selenium                                    │   │
│  │      3. Navigate to X.com link                              │   │
│  │      4. Execute actions (view, like, etc)                   │   │
│  │      5. Close browser                                       │   │
│  │      6. Send progress update → Telegram                     │   │
│  │      7. Wait delay                                          │   │
│  │                                                             │   │
│  └────────────────────────────────────────────────────────────┘   │
│                                   │                                │
│                                   ▼                                │
│                          ┌─────────────────┐                       │
│                          │ Completion Report│                      │
│                          │   → Telegram     │                      │
│                          └─────────────────┘                       │
└────────────────────────────────────────────────────────────────────┘
```

### Комунікація між процесами

```
┌─────────────────────────────────────────────────────────────────┐
│              INTER-PROCESS COMMUNICATION                        │
├─────────────────────────────────────────────────────────────────┤
│                                                                 │
│   GUI Process                    Server Process                 │
│  ┌─────────────┐                ┌─────────────┐                │
│  │   Tkinter   │                │   FastAPI   │                │
│  │             │                │   Uvicorn   │                │
│  │  - Controls │    HTTP API    │             │                │
│  │  - Display  │◀──────────────▶│  - REST     │                │
│  │  - TG Bot   │                │  - Execute  │                │
│  │             │    WebSocket   │  - State    │                │
│  │             │◀──────────────▶│             │                │
│  └──────┬──────┘                └──────┬──────┘                │
│         │                              │                        │
│         │  telegram_progress           │                        │
│         │◀─────────────────────────────┤                        │
│         │                              │                        │
│         ▼                              │                        │
│  ┌─────────────┐                       │                        │
│  │ TG Bot API  │                       │                        │
│  │ edit_message│                       │                        │
│  └─────────────┘                       │                        │
│                                                                 │
└─────────────────────────────────────────────────────────────────┘
```

---

## 📡 API Reference

### 🔑 Базова інформація

| Параметр | Значення |
|----------|----------|
| **Base URL** | `http://localhost:8000` |
| **Format** | JSON |
| **Authentication** | Не потрібна (локальний API) |

### 📋 Акаунти (`/api/accounts`)

<details>
<summary><b>POST /api/accounts</b> — Створити/оновити акаунт</summary>

**Request:**
```http
POST /api/accounts
Content-Type: application/json

{
  "account_hash": "sha256-hash-of-nickname",
  "nickname": "@username",
  "adspower_profile_id": "kyowi3a",
  "profile_number": 5,
  "status": "active"
}
```

**Response (200):**
```json
{
  "account_hash": "sha256-hash-of-nickname",
  "nickname": "@username",
  "adspower_profile_id": "kyowi3a",
  "profile_number": 5,
  "status": "active",
  "last_used": null,
  "today_uses": 0,
  "total_uses": 0,
  "executed_links": []
}
```

</details>

<details>
<summary><b>GET /api/accounts</b> — Отримати всі акаунти</summary>

**Response (200):**
```json
[
  {
    "account_hash": "abc123",
    "nickname": "@user1",
    "status": "active",
    "adspower_profile_id": "kyowi3a",
    "profile_number": 5,
    "last_used": "2025-01-07T12:30:00",
    "today_uses": 3,
    "total_uses": 45,
    "executed_links": ["x.com/status/123", "x.com/status/456"]
  }
]
```

</details>

<details>
<summary><b>GET /api/accounts/{hash}</b> — Отримати акаунт</summary>

**Response (200):**
```json
{
  "account_hash": "abc123",
  "nickname": "@user1",
  "status": "active",
  ...
}
```

**Response (404):**
```json
{"detail": "Account not found"}
```

</details>

<details>
<summary><b>DELETE /api/accounts/{hash}</b> — Видалити акаунт</summary>

**Response (200):**
```json
{"deleted": "abc123"}
```

</details>

---

### 🚀 Link Executions (`/api/link-executions`)

<details>
<summary><b>POST /api/link-executions</b> — Створити завдання</summary>

**Request:**
```http
POST /api/link-executions
Content-Type: application/json

{
  "link": "https://x.com/user/status/123456789",
  "actions": ["view", "like"],
  "action_ratios": {"view": 100, "like": 85},
  "accounts_count": 40,
  "accounts_mode": "random",
  "delay_min": 5,
  "delay_max": 30,
  "source": "telegram",
  "source_chat_id": -1001234567890,
  "source_message": "Check this post!"
}
```

**Parameters:**

| Поле | Тип | Обов'язкове | Опис |
|------|-----|-------------|------|
| `link` | string | ✅ | X.com посилання |
| `actions` | string[] | ✅ | Дії: view, like, retweet, follow |
| `action_ratios` | object | ❌ | % для кожної дії (100 за замовч.) |
| `accounts_count` | int | ❌ | Кількість акаунтів (10 за замовч.) |
| `accounts_mode` | string | ❌ | random, sequential, all |
| `delay_min` | int | ❌ | Мін. затримка в секундах |
| `delay_max` | int | ❌ | Макс. затримка в секундах |
| `source` | string | ❌ | manual, telegram, preset |
| `source_chat_id` | int | ❌ | ID Telegram чату |

**Response (200):**
```json
{
  "id": "a1b2c3d4-e5f6",
  "link": "https://x.com/user/status/123456789",
  "status": "pending",
  "created_at": "2025-01-07T12:00:00",
  ...
}
```

</details>

<details>
<summary><b>GET /api/link-executions</b> — Отримати всі завдання</summary>

**Query Parameters:**

| Параметр | Тип | Опис |
|----------|-----|------|
| `status` | string | Фільтр по статусу |
| `limit` | int | Ліміт результатів |

**Response (200):**
```json
[
  {
    "id": "a1b2c3d4-e5f6",
    "link": "https://x.com/...",
    "status": "running",
    "accounts_count": 40,
    "executed_accounts": ["hash1", "hash2"],
    "failed_accounts": [],
    "progress_message_id": 2487,
    ...
  }
]
```

</details>

<details>
<summary><b>GET /api/link-executions/{id}</b> — Отримати завдання</summary>

**Response (200):**
```json
{
  "id": "a1b2c3d4-e5f6",
  "link": "https://x.com/user/status/123456789",
  "actions": ["view", "like"],
  "action_ratios": {"view": 100, "like": 85},
  "status": "running",
  "created_at": "2025-01-07T12:00:00",
  "started_at": "2025-01-07T12:00:05",
  "completed_at": null,
  "accounts_count": 40,
  "executed_accounts": ["hash1", "hash2", "hash3"],
  "failed_accounts": ["hash4"],
  "current_account": "hash5",
  "logs": [
    "[12:00:05] Started execution",
    "[12:00:10] @user1 - view ✓",
    "[12:00:12] @user1 - like ✓"
  ],
  "progress_message_id": 2487,
  "source": "telegram",
  "source_chat_id": -1001234567890
}
```

</details>

<details>
<summary><b>PATCH /api/link-executions/{id}/progress-message</b> — Оновити ID повідомлення</summary>

**Request:**
```json
{"progress_message_id": 2487}
```

**Response (200):**
```json
{"ok": true}
```

</details>

<details>
<summary><b>DELETE /api/link-executions/{id}</b> — Видалити завдання</summary>

**Response (200):**
```json
{"deleted": "a1b2c3d4-e5f6"}
```

</details>

---

### ⚙️ Chat Monitor (`/api/chat-monitor`)

<details>
<summary><b>GET /api/chat-monitor</b> — Отримати всі налаштування</summary>

**Response (200):**
```json
{
  "-1001234567890": {
    "chat_id": -1001234567890,
    "chat_title": "Ambassadors Group",
    "chat_type": "supergroup",
    "enabled": true,
    "actions": ["view", "like"],
    "action_ratios": {"view": 100, "like": 85},
    "accounts_count": 40,
    "accounts_mode": "random",
    "filter_keywords": ["airdrop"],
    "filter_exclude": ["spam"],
    "max_links_per_hour": 10,
    "max_links_per_day": 50,
    "links_processed_today": 5
  }
}
```

</details>

<details>
<summary><b>POST /api/chat-monitor/{chat_id}</b> — Створити/оновити</summary>

**Request:**
```json
{
  "chat_title": "My Group",
  "chat_type": "supergroup",
  "enabled": true,
  "actions": ["view", "like"],
  "action_ratios": {"view": 100, "like": 50},
  "accounts_count": 20,
  "accounts_mode": "random",
  "delay_min": 5,
  "delay_max": 30,
  "filter_keywords": ["important", "airdrop"],
  "filter_exclude": ["spam", "ad"],
  "filter_from_users": ["@admin"],
  "max_links_per_hour": 5,
  "max_links_per_day": 20
}
```

</details>

<details>
<summary><b>POST /api/chat-monitor/{chat_id}/toggle</b> — Увімк/Вимк</summary>

**Response (200):**
```json
{"enabled": false}
```

</details>

---

### 🦊 AdsPower (`/api/adspower`)

<details>
<summary><b>GET /api/adspower/profiles</b> — Список профілів</summary>

**Response (200):**
```json
[
  {
    "user_id": "kyowi3a",
    "serial_number": 5,
    "name": "Profile 5",
    "group_name": "Twitter",
    "created_time": 1704067200,
    "remark": "@username"
  }
]
```

</details>

<details>
<summary><b>POST /api/adspower/sync</b> — Синхронізація</summary>

**Response (200):**
```json
{
  "synced": 50,
  "new": 5,
  "updated": 45
}
```

</details>

<details>
<summary><b>GET /api/adspower/profiles/{user_id}/start</b> — Запустити</summary>

**Response (200):**
```json
{
  "ws": {
    "selenium": "127.0.0.1:59721",
    "puppeteer": "ws://127.0.0.1:59721/devtools/browser/..."
  },
  "debug_port": "59721",
  "webdriver": "C:/path/to/chromedriver.exe"
}
```

</details>

---

### ⚙️ Settings (`/api/execution-settings`)

<details>
<summary><b>GET /api/execution-settings</b> — Отримати</summary>

**Response (200):**
```json
{
  "max_daily_uses_per_account": 10,
  "max_concurrent_browsers": 3,
  "delay_between_accounts_min": 5,
  "delay_between_accounts_max": 15,
  "delay_between_actions_min": 2,
  "delay_between_actions_max": 5,
  "close_browser_after_action": true,
  "one_account_one_link": true
}
```

</details>

<details>
<summary><b>PUT /api/execution-settings</b> — Оновити</summary>

**Request:**
```json
{
  "max_daily_uses_per_account": 15,
  "max_concurrent_browsers": 5
}
```

</details>

---

### 📱 Telegram (`/api/telegram`)

<details>
<summary><b>GET /api/telegram/chats</b> — Отримати чати</summary>

**Response (200):**
```json
{
  "-1001234567890": {
    "chat_id": -1001234567890,
    "chat_title": "Ambassadors Group",
    "chat_type": "supergroup",
    "member_count": 500
  }
}
```

</details>

<details>
<summary><b>GET /api/telegram/messages</b> — Отримати повідомлення</summary>

**Query Parameters:**
- `chat_id` (optional) — фільтр по чату
- `limit` (optional, default 100) — максимум повідомлень

**Response (200):**
```json
[
  {
    "message_id": 123,
    "chat_id": -1001234567890,
    "chat_title": "My Group",
    "sender_name": "John Doe",
    "text": "Check this: https://x.com/user/status/123",
    "date": "2025-01-07T12:00:00",
    "x_links": ["https://x.com/user/status/123"]
  }
]
```

</details>

---

## 🔌 WebSocket Protocol

### Підключення

| Endpoint | Опис |
|----------|------|
| `ws://localhost:8000/ws?account_hash=xxx` | Агент браузера |
| `ws://localhost:8000/ws/logs` | GUI для логів та команд |

### Agent → Server

<details>
<summary><b>Heartbeat</b> — Періодичний пінг</summary>

```json
{
  "type": "heartbeat",
  "account_hash": "unique-hash",
  "timestamp": "2025-01-07T12:00:00.000Z",
  "active_executions": ["exec-123", "exec-456"]
}
```

</details>

<details>
<summary><b>Status</b> — Статус виконання</summary>

```json
{
  "type": "status",
  "execution_id": "exec-123",
  "status": "success",
  "log": "Like action completed",
  "error": null
}
```

**Можливі статуси:** `running`, `success`, `failed`

</details>

### Server → Agent

<details>
<summary><b>Command</b> — Команда для виконання</summary>

```json
{
  "type": "command",
  "command_id": "cmd-789",
  "execution_id": "exec-123",
  "params": {
    "type": "click",
    "selector": "[data-testid='like']",
    "wait": [2, 5]
  }
}
```

**Типи команд:**
- `open_url` — відкрити URL
- `click` — клікнути елемент
- `wait` — чекати N секунд
- `close` — закрити вкладку

</details>

### Server → GUI (Log WebSocket)

<details>
<summary><b>Log</b> — Лог повідомлення</summary>

```json
{
  "type": "log",
  "message": "[12:00:00] Started execution exec-123"
}
```

</details>

<details>
<summary><b>Telegram Progress</b> — Команда оновити Telegram прогрес</summary>

```json
{
  "type": "telegram_progress",
  "data": {
    "chat_id": -1001234567890,
    "message_id": 12345,
    "execution_id": "exec-123",
    "current": 5,
    "total": 10,
    "success": 4,
    "failed": 1,
    "message": "Processing account @user5"
  }
}
```

GUI отримує цю команду і викликає Telegram API для редагування повідомлення.

</details>

<details>
<summary><b>Telegram Resume</b> — Команда відновити виконання</summary>

```json
{
  "type": "telegram_resume",
  "data": {
    "chat_id": -1001234567890,
    "message_id": 12345,
    "execution_id": "exec-123",
    "link": "https://x.com/user/status/123",
    "remaining": 5
  }
}
```

</details>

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

### 🔴 AdsPower не підключається

<details>
<summary>Симптоми та рішення</summary>

**Симптоми:**
```
Error: Connection refused to local.adspower.net:50325
```

**Рішення:**
1. ✅ Переконайтесь, що AdsPower запущений і видно іконку в треї
2. ✅ Перевірте API в браузері: `http://local.adspower.net:50325/api/v1/user/list`
3. ✅ Перевірте firewall налаштування Windows
4. ✅ Спробуйте перезапустити AdsPower від імені адміністратора

</details>

---

### 🔴 Telegram бот не бачить повідомлення

<details>
<summary>Симптоми та рішення</summary>

**Симптоми:**
- Бот не реагує на повідомлення в групі
- Команди `/start`, `/help` працюють тільки в приватних повідомленнях

**Рішення:**
1. ✅ Бот має бути **адміністратором** групи
2. ✅ Вимкніть **Privacy Mode** для бота:
   - Відкрийте @BotFather
   - `/mybots` → Виберіть бота → Bot Settings → Group Privacy → Turn off
3. ✅ Перевірте токен бота в GUI
4. ✅ Видаліть бота з групи і додайте знову

</details>

---

### 🔴 Telegram прогрес-бар не оновлюється

<details>
<summary>Симптоми та рішення</summary>

**Симптоми:**
```
Progress: ░░░░░░░░░░░░░░░░░░░░ 0%  (застрягло)
```

**Технічна причина:**
GUI та FastAPI сервер працюють в різних процесах з різними об'єктами `state`. 
Сервер не має прямого доступу до Telegram бота GUI.

**Рішення (вже реалізовано в поточній версії):**
- Сервер надсилає команди через WebSocket до GUI
- GUI отримує команду `telegram_progress` і викликає Telegram API

**Якщо все одно не працює:**
1. ✅ Перевірте, що GUI підключено до WebSocket логів (консоль)
2. ✅ Переконайтесь, що Telegram бот запущений (вкладка Telegram у GUI)
3. ✅ Перевірте що `progress_message_id` встановлено для завдання

</details>

---

### 🔴 Selenium не підключається до профілю

<details>
<summary>Симптоми та рішення</summary>

**Симптоми:**
```
Error: cannot parse debuggerAddress
Error: Could not connect to browser
```

**Рішення:**
1. ✅ Переконайтесь, що AdsPower повертає правильний `ws.selenium`
2. ✅ Перевірте версію Selenium: потрібна **4.16.0** або вище
3. ✅ Профіль має бути запущений через AdsPower API, не вручну
4. ✅ Спробуйте запустити/зупинити профіль через GUI

**Приклад правильної відповіді AdsPower:**
```json
{
  "code": 0,
  "data": {
    "ws": {
      "selenium": "127.0.0.1:59721"
    }
  }
}
```

</details>

---

### 🔴 Акаунти не обираються для завдання

<details>
<summary>Симптоми та рішення</summary>

**Симптоми:**
```
No eligible accounts found
```

**Перевірте:**
1. ✅ Статус акаунтів — має бути `active`
2. ✅ Денний ліміт використань — `today_uses < max_daily_uses_per_account`
3. ✅ Якщо `one_account_one_link=True` — акаунт вже обробляв це посилання
4. ✅ У акаунта є `adspower_profile_id`
5. ✅ Кількість запитаних акаунтів не перевищує кількість доступних

**Діагностика:**
```bash
curl http://localhost:8000/api/accounts | jq '.[] | select(.status=="active")'
```

</details>

---

### 🔴 Помилка "message is not modified"

<details>
<summary>Симптоми та рішення</summary>

**Симптоми:**
```
telegram.error.BadRequest: Message is not modified
```

**Пояснення:**
Це **нормально** — Telegram API повертає помилку коли намагаєтесь оновити повідомлення без зміни тексту.

**Рішення:**
Ця помилка ігнорується в коді автоматично. Якщо бачите її в логах — не звертайте уваги.

</details>

---

### 🔴 Завдання "зависло" в статусі running

<details>
<summary>Симптоми та рішення</summary>

**Симптоми:**
- Завдання показує `status: running` але нічого не відбувається
- Програма була перезапущена під час виконання

**Рішення:**
1. ✅ Система автоматично відновлює незавершені завдання при старті
2. ✅ Якщо завдання "застрягло" — видаліть його через API:
   ```bash
   curl -X DELETE http://localhost:8000/api/link-executions/{id}
   ```
3. ✅ Або встановіть статус `failed`:
   ```bash
   curl -X PATCH http://localhost:8000/api/link-executions/{id} \
     -H "Content-Type: application/json" \
     -d '{"status": "failed"}'
   ```

</details>

---

### 🔴 Python 3.13 несумісність

<details>
<summary>Симптоми та рішення</summary>

**Симптоми:**
```
AttributeError: module 'pkgutil' has no attribute 'ImpImporter'
ImportError: cannot import name 'formatargspec' from 'inspect'
```

**Рішення:**
Використовуйте **Python 3.11** або **3.12**. Python 3.13 має breaking changes.

```bash
# Перевірте версію
python --version

# Використайте pyenv або встановіть Python 3.12
pyenv install 3.12.0
pyenv local 3.12.0
```

</details>

---

## 📁 Структура проекту

```
Plagin-Farm-X/
├── 📁 python-manager/          # 🎯 Основний модуль (Python)
│   ├── main.py                 # FastAPI сервер + Tkinter GUI
│   ├── requirements.txt        # Python залежності
│   └── data.json              # Локальна база даних
│
├── 📁 server/                  # Legacy TypeScript сервер
│   └── src/
│       ├── database.ts        # SQLite setup
│       ├── websocket.ts       # WebSocket manager
│       └── routes.ts          # REST API
│
├── 📁 agent/                   # Chrome Extension (Legacy)
│   └── src/
│       ├── background.ts      # Service worker
│       └── content.ts         # Content script
│
└── 📁 shared/                  # Спільні типи TypeScript
    └── types.ts
```

> **Примітка:** Основна розробка ведеться в `python-manager/`. 
> TypeScript модулі (`server/`, `agent/`) є Legacy і можуть бути видалені в майбутньому.

---

## 🔮 Плани на майбутнє

| Функція | Статус | Опис |
|---------|--------|------|
| 🤖 AI коментарі | 🔜 Planned | Генерація коментарів через GPT |
| 🛡️ Модерація | 🔜 Planned | Фільтрація токсичного контенту |
| 🌐 Multi-platform | 🔜 Planned | Підтримка Instagram, TikTok |
| 📊 Аналітика | 🔜 Planned | Статистика ефективності |
| 🔄 Proxy rotation | 🔜 Planned | Автоматична ротація проксі |

---

## 👥 Автори

<table>
  <tr>
    <td align="center">
      <a href="https://github.com/pilkxzc">
        <b>pilkxzc</b>
      </a>
      <br>
      <sub>Initial work</sub>
    </td>
  </tr>
</table>

---

## 🙏 Подяки

| Проект | Використання |
|--------|--------------|
| [AdsPower](https://www.adspower.com/) | Браузерні профілі |
| [python-telegram-bot](https://python-telegram-bot.org/) | Telegram Bot API |
| [FastAPI](https://fastapi.tiangolo.com/) | REST API framework |
| [Selenium](https://www.selenium.dev/) | Автоматизація браузера |
| [aiohttp](https://docs.aiohttp.org/) | Async HTTP клієнт |

---

## 📄 Ліцензія

Цей проект розповсюджується під ліцензією MIT. Див. файл `LICENSE` для деталей.

---

<p align="center">
  <img src="https://img.shields.io/badge/Made%20with-❤️-red?style=for-the-badge" alt="Made with love"/>
  <br><br>
  <b>⭐ Star this repo if you find it useful!</b>
  <br><br>
  <a href="#-plagin-farm-x">⬆️ На початок</a>
</p>
