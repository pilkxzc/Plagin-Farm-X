"""
Telegram Admin Commands Module - Extended Version
Full bot management through Telegram commands.
"""
import asyncio
import json
import logging
import os
import re
from datetime import datetime, timedelta
from pathlib import Path
from typing import Optional, List, Dict, Any, Set
from dataclasses import dataclass, field, asdict
from collections import defaultdict

import aiohttp
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    CommandHandler,
    CallbackQueryHandler,
    ContextTypes,
    Application,
)

logger = logging.getLogger(__name__)

# Data file paths
DATA_DIR = Path(__file__).parent / "data"
ADMINS_FILE = DATA_DIR / "admins.json"
SETTINGS_FILE = DATA_DIR / "bot_settings.json"
USER_DATA_FILE = DATA_DIR / "user_data.json"
BLACKLIST_FILE = DATA_DIR / "blacklist.json"

# API URL for backend
API_URL = "http://localhost:8000"


# ============== DATA CLASSES ==============

@dataclass
class BotSettings:
    """Global bot settings"""
    # Limits for regular users (non-admins)
    user_max_accounts: int = 5  # Max accounts per execution
    user_max_daily_requests: int = 3  # Max requests per day
    user_cooldown_minutes: int = 30  # Cooldown between requests
    user_allowed_actions: List[str] = field(default_factory=lambda: ["view", "like"])
    user_can_use_bot: bool = True  # Can regular users use the bot at all

    # Limits for admins
    admin_max_accounts: int = 100  # Max accounts (0 = unlimited)
    admin_max_daily_requests: int = 0  # 0 = unlimited
    admin_cooldown_minutes: int = 0  # 0 = no cooldown
    admin_allowed_actions: List[str] = field(default_factory=lambda: ["view", "like", "retweet", "follow", "comment"])

    # Global execution settings
    max_concurrent_tasks: int = 3  # Max parallel executions
    delay_between_accounts_min: int = 3
    delay_between_accounts_max: int = 10
    delay_between_actions_min: int = 1
    delay_between_actions_max: int = 3

    # Queue settings
    max_queue_size: int = 50  # Max tasks in queue
    task_timeout_minutes: int = 60  # Auto-cancel after this time
    priority_boost_admins: bool = True  # Admins get priority in queue

    # Auto-execution settings
    auto_execute_enabled: bool = True
    auto_execute_default_accounts: int = 10
    auto_execute_default_actions: List[str] = field(default_factory=lambda: ["view", "like"])

    # Safety settings
    max_accounts_per_link_total: int = 200  # Max accounts on single link ever
    account_daily_limit: int = 20  # Max uses per account per day

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> 'BotSettings':
        return cls(**{k: v for k, v in data.items() if k in cls.__dataclass_fields__})


@dataclass
class UserData:
    """Per-user tracking data"""
    user_id: int
    username: str = ""
    first_name: str = ""
    requests_today: int = 0
    requests_total: int = 0
    last_request_time: Optional[str] = None
    last_reset_date: Optional[str] = None
    is_whitelisted: bool = False  # Bypass limits
    custom_max_accounts: Optional[int] = None  # Override default
    custom_cooldown: Optional[int] = None  # Override default
    notes: str = ""

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> 'UserData':
        return cls(**{k: v for k, v in data.items() if k in cls.__dataclass_fields__})


# ============== MANAGERS ==============

class SettingsManager:
    """Manages bot settings with persistence"""

    def __init__(self):
        self.settings = BotSettings()
        self._load()

    def _load(self) -> None:
        try:
            DATA_DIR.mkdir(parents=True, exist_ok=True)
            if SETTINGS_FILE.exists():
                data = json.loads(SETTINGS_FILE.read_text(encoding='utf-8'))
                self.settings = BotSettings.from_dict(data)
                logger.info("Bot settings loaded")
        except Exception as e:
            logger.error(f"Failed to load settings: {e}")

    def save(self) -> None:
        try:
            DATA_DIR.mkdir(parents=True, exist_ok=True)
            SETTINGS_FILE.write_text(
                json.dumps(self.settings.to_dict(), indent=2, ensure_ascii=False),
                encoding='utf-8'
            )
        except Exception as e:
            logger.error(f"Failed to save settings: {e}")

    def get(self, key: str, default=None):
        return getattr(self.settings, key, default)

    def set(self, key: str, value) -> bool:
        if hasattr(self.settings, key):
            setattr(self.settings, key, value)
            self.save()
            return True
        return False


class UserDataManager:
    """Manages per-user data with persistence"""

    def __init__(self):
        self.users: Dict[int, UserData] = {}
        self._load()

    def _load(self) -> None:
        try:
            DATA_DIR.mkdir(parents=True, exist_ok=True)
            if USER_DATA_FILE.exists():
                data = json.loads(USER_DATA_FILE.read_text(encoding='utf-8'))
                for uid, udata in data.items():
                    self.users[int(uid)] = UserData.from_dict(udata)
                logger.info(f"Loaded {len(self.users)} user records")
        except Exception as e:
            logger.error(f"Failed to load user data: {e}")

    def save(self) -> None:
        try:
            DATA_DIR.mkdir(parents=True, exist_ok=True)
            data = {str(uid): u.to_dict() for uid, u in self.users.items()}
            USER_DATA_FILE.write_text(
                json.dumps(data, indent=2, ensure_ascii=False),
                encoding='utf-8'
            )
        except Exception as e:
            logger.error(f"Failed to save user data: {e}")

    def get_user(self, user_id: int, username: str = "", first_name: str = "") -> UserData:
        if user_id not in self.users:
            self.users[user_id] = UserData(
                user_id=user_id,
                username=username,
                first_name=first_name
            )
            self.save()
        else:
            # Update username/name if changed
            u = self.users[user_id]
            if username and u.username != username:
                u.username = username
            if first_name and u.first_name != first_name:
                u.first_name = first_name
        return self.users[user_id]

    def increment_requests(self, user_id: int) -> None:
        user = self.get_user(user_id)
        today = datetime.now().strftime("%Y-%m-%d")

        # Reset daily counter if new day
        if user.last_reset_date != today:
            user.requests_today = 0
            user.last_reset_date = today

        user.requests_today += 1
        user.requests_total += 1
        user.last_request_time = datetime.now().isoformat()
        self.save()

    def can_make_request(self, user_id: int, is_admin: bool, settings: BotSettings) -> tuple[bool, str]:
        """Check if user can make a request. Returns (allowed, reason)"""
        user = self.get_user(user_id)
        today = datetime.now().strftime("%Y-%m-%d")

        # Reset daily counter if new day
        if user.last_reset_date != today:
            user.requests_today = 0
            user.last_reset_date = today
            self.save()

        # Whitelisted users bypass all limits
        if user.is_whitelisted:
            return True, ""

        # Check if user can use bot at all
        if not is_admin and not settings.user_can_use_bot:
            return False, "Бот доступний тільки для адміністраторів"

        # Get limits based on admin status
        max_daily = settings.admin_max_daily_requests if is_admin else settings.user_max_daily_requests
        cooldown = settings.admin_cooldown_minutes if is_admin else settings.user_cooldown_minutes

        # Custom user limits override defaults
        if user.custom_cooldown is not None:
            cooldown = user.custom_cooldown

        # Check daily limit (0 = unlimited)
        if max_daily > 0 and user.requests_today >= max_daily:
            return False, f"Досягнуто ліміт запитів на сьогодні ({max_daily})"

        # Check cooldown
        if cooldown > 0 and user.last_request_time:
            last_time = datetime.fromisoformat(user.last_request_time)
            cooldown_end = last_time + timedelta(minutes=cooldown)
            if datetime.now() < cooldown_end:
                remaining = (cooldown_end - datetime.now()).seconds // 60
                return False, f"Кулдаун: зачекайте ще {remaining + 1} хв"

        return True, ""


class AdminManager:
    """Manages admin users and their permissions"""

    def __init__(self):
        self.admins: Set[int] = set()
        self.owner_id: Optional[int] = None
        self.super_admins: Set[int] = set()  # Can change settings
        self._load()

    def _load(self) -> None:
        try:
            DATA_DIR.mkdir(parents=True, exist_ok=True)
            if ADMINS_FILE.exists():
                data = json.loads(ADMINS_FILE.read_text(encoding='utf-8'))
                self.admins = set(data.get("admins", []))
                self.owner_id = data.get("owner_id")
                self.super_admins = set(data.get("super_admins", []))
                # Owner is always super admin
                if self.owner_id:
                    self.super_admins.add(self.owner_id)
                logger.info(f"Loaded {len(self.admins)} admins, owner: {self.owner_id}")
        except Exception as e:
            logger.error(f"Failed to load admins: {e}")

    def _save(self) -> None:
        try:
            DATA_DIR.mkdir(parents=True, exist_ok=True)
            data = {
                "admins": list(self.admins),
                "owner_id": self.owner_id,
                "super_admins": list(self.super_admins)
            }
            ADMINS_FILE.write_text(json.dumps(data, indent=2), encoding='utf-8')
        except Exception as e:
            logger.error(f"Failed to save admins: {e}")

    def is_admin(self, user_id: int) -> bool:
        return user_id in self.admins

    def is_super_admin(self, user_id: int) -> bool:
        return user_id in self.super_admins

    def is_owner(self, user_id: int) -> bool:
        return user_id == self.owner_id

    def add_admin(self, user_id: int, added_by: int, super_admin: bool = False) -> bool:
        if user_id in self.admins:
            return False

        self.admins.add(user_id)
        if super_admin:
            self.super_admins.add(user_id)

        if self.owner_id is None:
            self.owner_id = user_id
            self.super_admins.add(user_id)

        self._save()
        return True

    def remove_admin(self, user_id: int, removed_by: int) -> tuple[bool, str]:
        if user_id not in self.admins:
            return False, "Цей користувач не є адміністратором"
        if user_id == self.owner_id:
            return False, "Не можна видалити власника бота"

        self.admins.discard(user_id)
        self.super_admins.discard(user_id)
        self._save()
        return True, "Адміністратора видалено"

    def set_super_admin(self, user_id: int, is_super: bool) -> bool:
        if user_id not in self.admins:
            return False
        if is_super:
            self.super_admins.add(user_id)
        else:
            if user_id != self.owner_id:  # Owner always super
                self.super_admins.discard(user_id)
        self._save()
        return True

    def get_admins_list(self) -> List[int]:
        return list(self.admins)


class BlacklistManager:
    """Manages blacklisted users and chats"""

    def __init__(self):
        self.blocked_users: Set[int] = set()
        self.blocked_chats: Set[int] = set()
        self._load()

    def _load(self) -> None:
        try:
            DATA_DIR.mkdir(parents=True, exist_ok=True)
            if BLACKLIST_FILE.exists():
                data = json.loads(BLACKLIST_FILE.read_text(encoding='utf-8'))
                self.blocked_users = set(data.get("users", []))
                self.blocked_chats = set(data.get("chats", []))
        except Exception as e:
            logger.error(f"Failed to load blacklist: {e}")

    def _save(self) -> None:
        try:
            DATA_DIR.mkdir(parents=True, exist_ok=True)
            data = {
                "users": list(self.blocked_users),
                "chats": list(self.blocked_chats)
            }
            BLACKLIST_FILE.write_text(json.dumps(data, indent=2), encoding='utf-8')
        except Exception as e:
            logger.error(f"Failed to save blacklist: {e}")

    def is_blocked(self, user_id: int = None, chat_id: int = None) -> bool:
        if user_id and user_id in self.blocked_users:
            return True
        if chat_id and chat_id in self.blocked_chats:
            return True
        return False

    def block_user(self, user_id: int) -> bool:
        if user_id in self.blocked_users:
            return False
        self.blocked_users.add(user_id)
        self._save()
        return True

    def unblock_user(self, user_id: int) -> bool:
        if user_id not in self.blocked_users:
            return False
        self.blocked_users.discard(user_id)
        self._save()
        return True

    def block_chat(self, chat_id: int) -> bool:
        if chat_id in self.blocked_chats:
            return False
        self.blocked_chats.add(chat_id)
        self._save()
        return True

    def unblock_chat(self, chat_id: int) -> bool:
        if chat_id not in self.blocked_chats:
            return False
        self.blocked_chats.discard(chat_id)
        self._save()
        return True


# Global managers
admin_manager = AdminManager()
settings_manager = SettingsManager()
user_data_manager = UserDataManager()
blacklist_manager = BlacklistManager()

# Task tracking (in-memory, synced with API)
active_tasks: Dict[str, dict] = {}  # task_id -> task_info


# ============== DECORATORS ==============

def admin_only(func):
    """Decorator to restrict command to admins only"""
    async def wrapper(update: Update, context: ContextTypes.DEFAULT_TYPE):
        user_id = update.effective_user.id

        # Check blacklist first
        if blacklist_manager.is_blocked(user_id=user_id):
            return

        if not admin_manager.is_admin(user_id):
            await update.message.reply_text(
                "⛔ Команда тільки для адміністраторів.\n"
                f"Ваш ID: `{user_id}`",
                parse_mode="Markdown"
            )
            return
        return await func(update, context)
    return wrapper


def super_admin_only(func):
    """Decorator to restrict command to super admins only"""
    async def wrapper(update: Update, context: ContextTypes.DEFAULT_TYPE):
        user_id = update.effective_user.id
        if not admin_manager.is_super_admin(user_id):
            await update.message.reply_text("⛔ Команда тільки для супер-адмінів.")
            return
        return await func(update, context)
    return wrapper


def owner_only(func):
    """Decorator to restrict command to owner only"""
    async def wrapper(update: Update, context: ContextTypes.DEFAULT_TYPE):
        user_id = update.effective_user.id
        if not admin_manager.is_owner(user_id):
            await update.message.reply_text("⛔ Команда тільки для власника бота.")
            return
        return await func(update, context)
    return wrapper


def check_limits(func):
    """Decorator to check user limits before execution"""
    async def wrapper(update: Update, context: ContextTypes.DEFAULT_TYPE):
        user_id = update.effective_user.id
        chat_id = update.effective_chat.id

        # Check blacklist
        if blacklist_manager.is_blocked(user_id=user_id, chat_id=chat_id):
            return

        # Check limits
        is_admin = admin_manager.is_admin(user_id)
        can_request, reason = user_data_manager.can_make_request(
            user_id, is_admin, settings_manager.settings
        )

        if not can_request:
            await update.message.reply_text(f"⛔ {reason}")
            return

        return await func(update, context)
    return wrapper


# ============== API HELPERS ==============

async def _api_request(method: str, endpoint: str, data: dict = None) -> tuple[bool, Any]:
    """Make API request to backend"""
    try:
        timeout = aiohttp.ClientTimeout(total=15)
        async with aiohttp.ClientSession(timeout=timeout) as session:
            url = f"{API_URL}{endpoint}"

            if method == "GET":
                async with session.get(url) as resp:
                    if resp.status == 200:
                        return True, await resp.json()
                    return False, f"HTTP {resp.status}"

            elif method == "POST":
                async with session.post(url, json=data) as resp:
                    if resp.status in (200, 201):
                        return True, await resp.json()
                    return False, f"HTTP {resp.status}"

            elif method == "DELETE":
                async with session.delete(url) as resp:
                    if resp.status in (200, 204):
                        try:
                            return True, await resp.json()
                        except:
                            return True, {}
                    return False, f"HTTP {resp.status}"

            elif method == "PUT":
                async with session.put(url, json=data) as resp:
                    if resp.status in (200, 201):
                        return True, await resp.json()
                    return False, f"HTTP {resp.status}"

    except asyncio.TimeoutError:
        return False, "Timeout"
    except Exception as e:
        return False, str(e)


# ============== ADMIN MANAGEMENT COMMANDS ==============

async def cmd_iam_admin(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """/iam_admin - Register yourself as admin (first user becomes owner)"""
    user_id = update.effective_user.id
    user_name = update.effective_user.full_name or update.effective_user.username

    if len(admin_manager.admins) == 0:
        admin_manager.add_admin(user_id, user_id, super_admin=True)
        await update.message.reply_text(
            f"👑 *Вітаю, {user_name}!*\n\n"
            f"Ви зареєстровані як власник бота.\n"
            f"Ваш ID: `{user_id}`\n\n"
            f"📋 Напишіть /bot\\_help для списку команд",
            parse_mode="Markdown"
        )
    elif admin_manager.is_admin(user_id):
        role = "👑 власник" if admin_manager.is_owner(user_id) else "⭐ супер-адмін" if admin_manager.is_super_admin(user_id) else "👤 адмін"
        await update.message.reply_text(
            f"✅ Ви вже є адміністратором ({role}).\n"
            f"Ваш ID: `{user_id}`",
            parse_mode="Markdown"
        )
    else:
        await update.message.reply_text(
            f"⛔ Бот вже має власника.\n"
            f"Ваш ID: `{user_id}`\n"
            f"Зверніться до адміністратора для отримання доступу.",
            parse_mode="Markdown"
        )


@admin_only
async def cmd_admins(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """/admins - Show list of admins"""
    admins = admin_manager.get_admins_list()

    if not admins:
        await update.message.reply_text("📭 Список адмінів порожній.")
        return

    text = "👥 *Адміністратори бота:*\n\n"
    for i, admin_id in enumerate(admins, 1):
        is_owner = admin_id == admin_manager.owner_id
        is_super = admin_id in admin_manager.super_admins

        role = ""
        if is_owner:
            role = " 👑"
        elif is_super:
            role = " ⭐"

        # Try to get user info
        user = user_data_manager.users.get(admin_id)
        name = f"@{user.username}" if user and user.username else f"User"

        text += f"{i}. `{admin_id}` {name}{role}\n"

    text += "\n👑 = власник, ⭐ = супер-адмін"
    await update.message.reply_text(text, parse_mode="Markdown")


@owner_only
async def cmd_addadmin(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """/addadmin <user_id> [super] - Add new admin"""
    if not context.args:
        await update.message.reply_text(
            "❓ *Використання:*\n"
            "`/addadmin <user_id>` - звичайний адмін\n"
            "`/addadmin <user_id> super` - супер-адмін\n\n"
            "💡 Супер-адмін може змінювати налаштування бота",
            parse_mode="Markdown"
        )
        return

    try:
        new_admin_id = int(context.args[0])
    except ValueError:
        await update.message.reply_text("❌ Невірний формат ID.")
        return

    is_super = len(context.args) > 1 and context.args[1].lower() in ("super", "s", "+")

    if admin_manager.add_admin(new_admin_id, update.effective_user.id, super_admin=is_super):
        role = "супер-адміна ⭐" if is_super else "адміна"
        await update.message.reply_text(
            f"✅ Користувача `{new_admin_id}` додано як {role}.",
            parse_mode="Markdown"
        )
    else:
        await update.message.reply_text(f"ℹ️ Користувач вже є адміністратором.")


@owner_only
async def cmd_removeadmin(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """/removeadmin <user_id> - Remove admin"""
    if not context.args:
        await update.message.reply_text("❓ Використання: `/removeadmin <user_id>`", parse_mode="Markdown")
        return

    try:
        admin_id = int(context.args[0])
    except ValueError:
        await update.message.reply_text("❌ Невірний формат ID.")
        return

    success, message = admin_manager.remove_admin(admin_id, update.effective_user.id)
    await update.message.reply_text(f"{'✅' if success else '❌'} {message}")


@owner_only
async def cmd_setsuper(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """/setsuper <user_id> [on/off] - Set super admin status"""
    if not context.args:
        await update.message.reply_text(
            "❓ *Використання:*\n"
            "`/setsuper <user_id>` - зробити супер-адміном\n"
            "`/setsuper <user_id> off` - зняти супер-адміна",
            parse_mode="Markdown"
        )
        return

    try:
        user_id = int(context.args[0])
    except ValueError:
        await update.message.reply_text("❌ Невірний формат ID.")
        return

    is_super = not (len(context.args) > 1 and context.args[1].lower() in ("off", "0", "-"))

    if admin_manager.set_super_admin(user_id, is_super):
        status = "супер-адміном ⭐" if is_super else "звичайним адміном"
        await update.message.reply_text(f"✅ Користувач `{user_id}` тепер {status}.", parse_mode="Markdown")
    else:
        await update.message.reply_text("❌ Користувач не є адміністратором.")


# ============== SETTINGS COMMANDS ==============

@super_admin_only
async def cmd_settings(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """/settings - Show current bot settings"""
    s = settings_manager.settings

    text = """⚙️ *Налаштування бота*

👤 *Для звичайних користувачів:*
• Макс. акаунтів: {user_max_accounts}
• Запитів/день: {user_max_daily} {user_daily_note}
• Кулдаун: {user_cooldown} хв
• Дозволені дії: {user_actions}
• Доступ: {user_access}

👑 *Для адмінів:*
• Макс. акаунтів: {admin_max_accounts}
• Запитів/день: {admin_max_daily}
• Кулдаун: {admin_cooldown}
• Дозволені дії: {admin_actions}

🔧 *Глобальні:*
• Паралельних задач: {max_concurrent}
• Черга макс: {max_queue}
• Таймаут задачі: {task_timeout} хв
• Пріоритет адмінам: {priority}
• Ліміт акаунта/день: {account_limit}

📡 *Авто-виконання:*
• Статус: {auto_enabled}
• Акаунтів: {auto_accounts}
• Дії: {auto_actions}

💡 `/set <param> <value>` - змінити параметр
""".format(
        user_max_accounts=s.user_max_accounts,
        user_max_daily=s.user_max_daily_requests if s.user_max_daily_requests > 0 else "∞",
        user_daily_note="" if s.user_max_daily_requests > 0 else "(безліміт)",
        user_cooldown=s.user_cooldown_minutes,
        user_actions=", ".join(s.user_allowed_actions) or "немає",
        user_access="✅ дозволено" if s.user_can_use_bot else "❌ заборонено",
        admin_max_accounts=s.admin_max_accounts if s.admin_max_accounts > 0 else "∞",
        admin_max_daily=s.admin_max_daily_requests if s.admin_max_daily_requests > 0 else "∞",
        admin_cooldown=f"{s.admin_cooldown_minutes} хв" if s.admin_cooldown_minutes > 0 else "немає",
        admin_actions=", ".join(s.admin_allowed_actions),
        max_concurrent=s.max_concurrent_tasks,
        max_queue=s.max_queue_size,
        task_timeout=s.task_timeout_minutes,
        priority="✅" if s.priority_boost_admins else "❌",
        account_limit=s.account_daily_limit,
        auto_enabled="✅ увімкнено" if s.auto_execute_enabled else "❌ вимкнено",
        auto_accounts=s.auto_execute_default_accounts,
        auto_actions=", ".join(s.auto_execute_default_actions)
    )

    await update.message.reply_text(text, parse_mode="Markdown")


@super_admin_only
async def cmd_set(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """/set <param> <value> - Change a setting"""
    if len(context.args) < 2:
        await update.message.reply_text(
            "❓ *Використання:* `/set <параметр> <значення>`\n\n"
            "*Параметри:*\n"
            "• `user_max` - макс акаунтів для юзерів\n"
            "• `user_daily` - запитів/день для юзерів\n"
            "• `user_cd` - кулдаун для юзерів (хв)\n"
            "• `user_access` - доступ юзерів (on/off)\n"
            "• `admin_max` - макс акаунтів для адмінів\n"
            "• `admin_daily` - запитів/день для адмінів\n"
            "• `admin_cd` - кулдаун для адмінів (хв)\n"
            "• `concurrent` - паралельних задач\n"
            "• `queue` - розмір черги\n"
            "• `timeout` - таймаут задачі (хв)\n"
            "• `acc_limit` - ліміт акаунта/день\n"
            "• `auto` - авто-виконання (on/off)\n"
            "• `auto_acc` - акаунтів для авто\n"
            "• `delay_min` - мін затримка (сек)\n"
            "• `delay_max` - макс затримка (сек)\n\n"
            "*Приклад:* `/set user_max 10`",
            parse_mode="Markdown"
        )
        return

    param = context.args[0].lower()
    value = context.args[1]

    # Mapping shortcuts to actual setting names
    param_map = {
        "user_max": "user_max_accounts",
        "user_daily": "user_max_daily_requests",
        "user_cd": "user_cooldown_minutes",
        "user_access": "user_can_use_bot",
        "admin_max": "admin_max_accounts",
        "admin_daily": "admin_max_daily_requests",
        "admin_cd": "admin_cooldown_minutes",
        "concurrent": "max_concurrent_tasks",
        "queue": "max_queue_size",
        "timeout": "task_timeout_minutes",
        "acc_limit": "account_daily_limit",
        "auto": "auto_execute_enabled",
        "auto_acc": "auto_execute_default_accounts",
        "delay_min": "delay_between_accounts_min",
        "delay_max": "delay_between_accounts_max",
    }

    actual_param = param_map.get(param, param)

    # Convert value
    if value.lower() in ("on", "true", "1", "yes", "так"):
        value = True
    elif value.lower() in ("off", "false", "0", "no", "ні"):
        value = False
    else:
        try:
            value = int(value)
        except ValueError:
            pass

    if settings_manager.set(actual_param, value):
        await update.message.reply_text(f"✅ `{actual_param}` = `{value}`", parse_mode="Markdown")
    else:
        await update.message.reply_text(f"❌ Невідомий параметр: {param}")


@super_admin_only
async def cmd_setactions(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """/setactions <user/admin> <actions> - Set allowed actions"""
    if len(context.args) < 2:
        await update.message.reply_text(
            "❓ *Використання:*\n"
            "`/setactions user view,like`\n"
            "`/setactions admin view,like,retweet,follow,comment`\n\n"
            "*Дії:* view, like, retweet, follow, comment",
            parse_mode="Markdown"
        )
        return

    target = context.args[0].lower()
    actions = [a.strip().lower() for a in context.args[1].split(",")]
    valid_actions = {"view", "like", "retweet", "follow", "comment"}
    actions = [a for a in actions if a in valid_actions]

    if not actions:
        await update.message.reply_text("❌ Жодної валідної дії не вказано")
        return

    if target == "user":
        settings_manager.settings.user_allowed_actions = actions
    elif target == "admin":
        settings_manager.settings.admin_allowed_actions = actions
    else:
        await update.message.reply_text("❌ Вкажіть `user` або `admin`", parse_mode="Markdown")
        return

    settings_manager.save()
    await update.message.reply_text(f"✅ Дії для {target}: {', '.join(actions)}")


# ============== USER MANAGEMENT COMMANDS ==============

@admin_only
async def cmd_userinfo(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """/userinfo [user_id] - Show user info and stats"""
    if context.args:
        try:
            user_id = int(context.args[0])
        except ValueError:
            await update.message.reply_text("❌ Невірний формат ID")
            return
    else:
        # If replying to a message, get that user
        if update.message.reply_to_message:
            user_id = update.message.reply_to_message.from_user.id
        else:
            user_id = update.effective_user.id

    user = user_data_manager.get_user(user_id)
    is_admin = admin_manager.is_admin(user_id)
    is_blocked = blacklist_manager.is_blocked(user_id=user_id)

    text = f"""👤 *Інформація про користувача*

ID: `{user_id}`
Username: @{user.username or 'немає'}
Ім'я: {user.first_name or 'невідомо'}

📊 *Статистика:*
• Запитів сьогодні: {user.requests_today}
• Запитів всього: {user.requests_total}
• Останній запит: {user.last_request_time or 'ніколи'}

🔐 *Статус:*
• Адмін: {'✅ ' + ('👑 власник' if admin_manager.is_owner(user_id) else '⭐ супер' if admin_manager.is_super_admin(user_id) else 'так') if is_admin else '❌ ні'}
• Заблоковано: {'❌ так' if is_blocked else '✅ ні'}
• Whitelist: {'✅ так' if user.is_whitelisted else '❌ ні'}

⚙️ *Персональні ліміти:*
• Макс акаунтів: {user.custom_max_accounts or 'за замовч.'}
• Кулдаун: {user.custom_cooldown or 'за замовч.'} хв

📝 Нотатки: {user.notes or 'немає'}
"""

    await update.message.reply_text(text, parse_mode="Markdown")


@super_admin_only
async def cmd_setuser(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """/setuser <user_id> <param> <value> - Set user-specific limits"""
    if len(context.args) < 3:
        await update.message.reply_text(
            "❓ *Використання:*\n"
            "`/setuser <user_id> <param> <value>`\n\n"
            "*Параметри:*\n"
            "• `max` - макс акаунтів\n"
            "• `cd` - кулдаун (хв)\n"
            "• `whitelist` - on/off\n"
            "• `note` - нотатка\n\n"
            "*Приклад:* `/setuser 123456789 max 20`",
            parse_mode="Markdown"
        )
        return

    try:
        user_id = int(context.args[0])
    except ValueError:
        await update.message.reply_text("❌ Невірний формат ID")
        return

    param = context.args[1].lower()
    value = " ".join(context.args[2:])

    user = user_data_manager.get_user(user_id)

    if param == "max":
        user.custom_max_accounts = int(value) if value != "0" else None
    elif param == "cd":
        user.custom_cooldown = int(value) if value != "0" else None
    elif param == "whitelist":
        user.is_whitelisted = value.lower() in ("on", "true", "1", "yes")
    elif param == "note":
        user.notes = value
    else:
        await update.message.reply_text(f"❌ Невідомий параметр: {param}")
        return

    user_data_manager.save()
    await update.message.reply_text(f"✅ Користувачу `{user_id}` встановлено {param} = {value}", parse_mode="Markdown")


@admin_only
async def cmd_users(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """/users - Show active users list"""
    users = list(user_data_manager.users.values())

    if not users:
        await update.message.reply_text("📭 Немає даних про користувачів")
        return

    # Sort by total requests
    users.sort(key=lambda u: u.requests_total, reverse=True)

    text = f"👥 *Користувачі ({len(users)}):*\n\n"

    for i, user in enumerate(users[:20], 1):
        name = f"@{user.username}" if user.username else user.first_name or "?"
        is_admin = "👑" if admin_manager.is_owner(user.user_id) else "⭐" if admin_manager.is_super_admin(user.user_id) else "👤" if admin_manager.is_admin(user.user_id) else ""
        wl = "🔓" if user.is_whitelisted else ""

        text += f"{i}. {is_admin}{wl} {name}\n"
        text += f"   📊 {user.requests_today}/{user.requests_total} | ID: `{user.user_id}`\n"

    if len(users) > 20:
        text += f"\n_...і ще {len(users) - 20}_"

    await update.message.reply_text(text, parse_mode="Markdown")


# ============== BLACKLIST COMMANDS ==============

@super_admin_only
async def cmd_block(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """/block <user_id/chat_id> - Block user or chat"""
    if not context.args:
        # If replying to a message, block that user
        if update.message.reply_to_message:
            user_id = update.message.reply_to_message.from_user.id
            if admin_manager.is_admin(user_id):
                await update.message.reply_text("❌ Не можна заблокувати адміністратора")
                return
            blacklist_manager.block_user(user_id)
            await update.message.reply_text(f"🚫 Користувача `{user_id}` заблоковано", parse_mode="Markdown")
            return

        await update.message.reply_text(
            "❓ *Використання:*\n"
            "`/block <user_id>` - заблокувати користувача\n"
            "`/block chat <chat_id>` - заблокувати чат\n"
            "Або відповідайте на повідомлення користувача",
            parse_mode="Markdown"
        )
        return

    if context.args[0].lower() == "chat":
        if len(context.args) < 2:
            # Block current chat
            chat_id = update.effective_chat.id
        else:
            chat_id = int(context.args[1])
        blacklist_manager.block_chat(chat_id)
        await update.message.reply_text(f"🚫 Чат `{chat_id}` заблоковано", parse_mode="Markdown")
    else:
        user_id = int(context.args[0])
        if admin_manager.is_admin(user_id):
            await update.message.reply_text("❌ Не можна заблокувати адміністратора")
            return
        blacklist_manager.block_user(user_id)
        await update.message.reply_text(f"🚫 Користувача `{user_id}` заблоковано", parse_mode="Markdown")


@super_admin_only
async def cmd_unblock(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """/unblock <user_id/chat_id> - Unblock user or chat"""
    if not context.args:
        await update.message.reply_text("❓ Використання: `/unblock <user_id>` або `/unblock chat <chat_id>`", parse_mode="Markdown")
        return

    if context.args[0].lower() == "chat":
        chat_id = int(context.args[1])
        blacklist_manager.unblock_chat(chat_id)
        await update.message.reply_text(f"✅ Чат `{chat_id}` розблоковано", parse_mode="Markdown")
    else:
        user_id = int(context.args[0])
        blacklist_manager.unblock_user(user_id)
        await update.message.reply_text(f"✅ Користувача `{user_id}` розблоковано", parse_mode="Markdown")


@admin_only
async def cmd_blacklist(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """/blacklist - Show blacklist"""
    text = "🚫 *Чорний список:*\n\n"

    if blacklist_manager.blocked_users:
        text += "*Користувачі:*\n"
        for uid in blacklist_manager.blocked_users:
            text += f"• `{uid}`\n"
    else:
        text += "*Користувачі:* немає\n"

    text += "\n"

    if blacklist_manager.blocked_chats:
        text += "*Чати:*\n"
        for cid in blacklist_manager.blocked_chats:
            text += f"• `{cid}`\n"
    else:
        text += "*Чати:* немає\n"

    await update.message.reply_text(text, parse_mode="Markdown")


# ============== ACCOUNT COMMANDS ==============

@admin_only
async def cmd_accounts(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """/accounts - Show list of accounts"""
    success, data = await _api_request("GET", "/api/accounts")

    if not success:
        await update.message.reply_text(f"❌ Помилка: {data}")
        return

    if not data:
        await update.message.reply_text("📭 Акаунтів не знайдено.")
        return

    text = f"📱 *Акаунти ({len(data)}):*\n\n"

    for i, acc in enumerate(data[:20], 1):
        nickname = acc.get("nickname") or "Без імені"
        status = acc.get("status", "unknown")
        today_uses = acc.get("today_uses", 0)
        profile_num = acc.get("profile_number", "?")
        max_daily = settings_manager.settings.account_daily_limit

        status_emoji = "✅" if status == "active" else "⏸️" if status == "paused" else "❌"
        limit_warn = "⚠️" if today_uses >= max_daily * 0.8 else ""

        text += f"{i}. {status_emoji} *{nickname}* (#{profile_num})\n"
        text += f"   Сьогодні: {today_uses}/{max_daily} {limit_warn}\n"

    if len(data) > 20:
        text += f"\n_...і ще {len(data) - 20} акаунтів_"

    # Summary
    active = sum(1 for a in data if a.get("status") == "active")
    available = sum(1 for a in data if a.get("status") == "active" and a.get("today_uses", 0) < settings_manager.settings.account_daily_limit)
    text += f"\n\n📊 Активних: {active} | Доступних: {available}"

    await update.message.reply_text(text, parse_mode="Markdown")


@admin_only
async def cmd_acc_status(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """/acc_status - Detailed account status"""
    success, accounts = await _api_request("GET", "/api/accounts")

    if not success:
        await update.message.reply_text(f"❌ Помилка: {accounts}")
        return

    if not accounts:
        await update.message.reply_text("📭 Акаунтів не знайдено.")
        return

    active = sum(1 for a in accounts if a.get("status") == "active")
    paused = sum(1 for a in accounts if a.get("status") == "paused")
    total_uses_today = sum(a.get("today_uses", 0) for a in accounts)
    total_uses_all = sum(a.get("total_uses", 0) for a in accounts)

    max_daily = settings_manager.settings.account_daily_limit
    available = sum(1 for a in accounts if a.get("status") == "active" and a.get("today_uses", 0) < max_daily)
    exhausted = sum(1 for a in accounts if a.get("status") == "active" and a.get("today_uses", 0) >= max_daily)

    text = f"""📊 *Статус акаунтів*

📱 *Всього:* {len(accounts)}
✅ Активних: {active}
⏸️ На паузі: {paused}
🟢 Доступних зараз: {available}
🔴 Вичерпано ліміт: {exhausted}

📈 *Використання:*
Сьогодні: {total_uses_today}
Всього: {total_uses_all}
Ліміт/день на акаунт: {max_daily}

💡 `/set acc_limit <N>` - змінити ліміт
"""

    await update.message.reply_text(text, parse_mode="Markdown")


# ============== TASK/EXECUTION COMMANDS ==============

@admin_only
async def cmd_tasks(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """/tasks - Show all tasks with detailed status"""
    success, executions = await _api_request("GET", "/api/link-executions")

    if not success:
        await update.message.reply_text(f"❌ Помилка: {executions}")
        return

    if not executions:
        await update.message.reply_text("📭 Немає задач.")
        return

    running = [e for e in executions if e.get("status") == "running"]
    pending = [e for e in executions if e.get("status") == "pending"]
    completed = [e for e in executions if e.get("status") == "completed"][-10:]
    failed = [e for e in executions if e.get("status") == "failed"][-5:]

    text = f"📋 *Задачі ({len(executions)}):*\n\n"

    if running:
        text += "🔄 *Виконуються:*\n"
        for e in running:
            exec_id = e.get("id", "?")[:8]
            link = e.get("link", "")
            # Extract username from link
            match = re.search(r'x\.com/([^/]+)', link)
            link_short = f"@{match.group(1)}" if match else link[:25]

            done = len(e.get("executed_accounts", []))
            total = e.get("accounts_count", 0)
            pct = int(done / total * 100) if total > 0 else 0

            text += f"  `{exec_id}` {link_short}\n"
            text += f"  ▓{'█' * (pct // 10)}{'░' * (10 - pct // 10)}▓ {done}/{total}\n\n"

    if pending:
        text += f"⏳ *В черзі:* {len(pending)}\n"
        for e in pending[:3]:
            exec_id = e.get("id", "?")[:8]
            text += f"  `{exec_id}` - {e.get('accounts_count', 0)} акк\n"
        if len(pending) > 3:
            text += f"  _...і ще {len(pending) - 3}_\n"
        text += "\n"

    if completed:
        text += f"✅ *Завершені (останні):*\n"
        for e in completed[-3:]:
            exec_id = e.get("id", "?")[:8]
            done = len(e.get("executed_accounts", []))
            text += f"  `{exec_id}` - {done} акк ✓\n"
        text += "\n"

    if failed:
        text += f"❌ *Помилки:* {len(failed)}\n"

    text += "_Команди:_\n"
    text += "`/cancel <id>` - скасувати\n"
    text += "`/cancel all` - скасувати все\n"
    text += "`/taskinfo <id>` - деталі"

    await update.message.reply_text(text, parse_mode="Markdown")


@admin_only
async def cmd_cancel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """/cancel <id/all> - Cancel task(s)"""
    if not context.args:
        await update.message.reply_text(
            "❓ *Використання:*\n"
            "`/cancel <task_id>` - скасувати задачу\n"
            "`/cancel all` - скасувати всі\n"
            "`/cancel pending` - скасувати тільки в черзі\n"
            "`/cancel running` - скасувати активні",
            parse_mode="Markdown"
        )
        return

    target = context.args[0].lower()

    if target == "all":
        success, executions = await _api_request("GET", "/api/link-executions")
        if success:
            cancelled = 0
            for e in executions:
                if e.get("status") in ("pending", "running"):
                    ok, _ = await _api_request("DELETE", f"/api/link-executions/{e['id']}")
                    if ok:
                        cancelled += 1
            await update.message.reply_text(f"✅ Скасовано {cancelled} задач")
        else:
            await update.message.reply_text("❌ Помилка отримання задач")

    elif target == "pending":
        success, executions = await _api_request("GET", "/api/link-executions")
        if success:
            cancelled = 0
            for e in executions:
                if e.get("status") == "pending":
                    ok, _ = await _api_request("DELETE", f"/api/link-executions/{e['id']}")
                    if ok:
                        cancelled += 1
            await update.message.reply_text(f"✅ Скасовано {cancelled} задач з черги")
        else:
            await update.message.reply_text("❌ Помилка")

    elif target == "running":
        success, executions = await _api_request("GET", "/api/link-executions")
        if success:
            cancelled = 0
            for e in executions:
                if e.get("status") == "running":
                    ok, _ = await _api_request("DELETE", f"/api/link-executions/{e['id']}")
                    if ok:
                        cancelled += 1
            await update.message.reply_text(f"✅ Скасовано {cancelled} активних задач")
        else:
            await update.message.reply_text("❌ Помилка")

    else:
        # Cancel specific task
        exec_id = target
        success, result = await _api_request("DELETE", f"/api/link-executions/{exec_id}")

        if success:
            await update.message.reply_text(f"✅ Задачу `{exec_id}` скасовано", parse_mode="Markdown")
        else:
            await update.message.reply_text(f"❌ Не вдалося скасувати: {result}")


@admin_only
async def cmd_taskinfo(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """/taskinfo <id> - Show detailed task info"""
    if not context.args:
        await update.message.reply_text("❓ Використання: `/taskinfo <task_id>`", parse_mode="Markdown")
        return

    exec_id = context.args[0]
    success, task = await _api_request("GET", f"/api/link-executions/{exec_id}")

    if not success:
        await update.message.reply_text(f"❌ Задачу не знайдено")
        return

    status_emoji = {
        "pending": "⏳",
        "running": "🔄",
        "completed": "✅",
        "failed": "❌"
    }.get(task.get("status"), "❓")

    executed = task.get("executed_accounts", [])
    failed = task.get("failed_accounts", [])

    text = f"""📋 *Деталі задачі*

ID: `{task.get('id')}`
Статус: {status_emoji} {task.get('status')}
Посилання: `{task.get('link', '')[:50]}...`

📊 *Прогрес:*
• Акаунтів: {len(executed)}/{task.get('accounts_count', 0)}
• Помилок: {len(failed)}
• Дії: {', '.join(task.get('actions', []))}

⏱ *Час:*
• Створено: {task.get('created_at', 'N/A')[:16]}
• Почато: {(task.get('started_at') or 'N/A')[:16]}
• Завершено: {(task.get('completed_at') or '-')[:16]}

📝 *Джерело:* {task.get('source', 'manual')}
"""

    if task.get("error"):
        text += f"\n❌ *Помилка:* {task.get('error')}"

    if task.get("logs"):
        text += f"\n\n📜 *Останні логи:*\n"
        for log in task.get("logs", [])[-5:]:
            text += f"• {log[:50]}\n"

    await update.message.reply_text(text, parse_mode="Markdown")


# ============== EXECUTION COMMANDS (for all users with limits) ==============

@check_limits
async def cmd_do(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """/do <link> [accounts] [actions] - Execute actions (respects user limits)"""
    user_id = update.effective_user.id
    is_admin = admin_manager.is_admin(user_id)
    user = user_data_manager.get_user(user_id)
    s = settings_manager.settings

    if not context.args:
        # Show help with user's limits
        max_acc = user.custom_max_accounts or (s.admin_max_accounts if is_admin else s.user_max_accounts)
        allowed_actions = s.admin_allowed_actions if is_admin else s.user_allowed_actions

        await update.message.reply_text(
            f"❓ *Використання:*\n"
            f"`/do <link> [акаунтів] [дії]`\n\n"
            f"*Ваші ліміти:*\n"
            f"• Макс акаунтів: {max_acc if max_acc > 0 else '∞'}\n"
            f"• Дозволені дії: {', '.join(allowed_actions)}\n\n"
            f"*Приклади:*\n"
            f"`/do https://x.com/user/status/123`\n"
            f"`/do https://x.com/... 10 like`",
            parse_mode="Markdown"
        )
        return

    # Parse link
    link = context.args[0]
    if not re.match(r'https?://(?:twitter\.com|x\.com)/', link):
        await update.message.reply_text("❌ Невірний формат посилання")
        return

    # Get user's limits
    max_accounts = user.custom_max_accounts or (s.admin_max_accounts if is_admin else s.user_max_accounts)
    allowed_actions = s.admin_allowed_actions if is_admin else s.user_allowed_actions

    # Parse accounts count
    accounts_count = min(5, max_accounts) if max_accounts > 0 else 5
    if len(context.args) > 1:
        try:
            requested = int(context.args[1])
            if max_accounts > 0:
                accounts_count = min(requested, max_accounts)
            else:
                accounts_count = requested
        except ValueError:
            pass

    # Parse actions
    actions = ["view", "like"]
    if len(context.args) > 2:
        requested_actions = [a.strip().lower() for a in context.args[2].split(",")]
        actions = [a for a in requested_actions if a in allowed_actions]
        if not actions:
            await update.message.reply_text(
                f"❌ Дії не дозволені.\n"
                f"Ваші дозволені дії: {', '.join(allowed_actions)}"
            )
            return
    else:
        # Default to allowed actions only
        actions = [a for a in ["view", "like"] if a in allowed_actions]

    # Create execution
    exec_data = {
        "link": link,
        "actions": actions,
        "action_ratios": {a: 100 for a in actions},
        "accounts_count": accounts_count,
        "accounts_mode": "random",
        "delay_min": s.delay_between_accounts_min,
        "delay_max": s.delay_between_accounts_max,
        "source": "telegram",
        "source_chat_id": update.effective_chat.id,
        "source_message": f"By @{update.effective_user.username or user_id}"
    }

    success, result = await _api_request("POST", "/api/link-executions", exec_data)

    if success:
        # Increment user's request counter
        user_data_manager.increment_requests(user_id)

        exec_id = result.get("id", "?")[:8]
        await update.message.reply_text(
            f"✅ *Задачу створено!*\n\n"
            f"ID: `{exec_id}`\n"
            f"Акаунтів: {accounts_count}\n"
            f"Дії: {', '.join(actions)}\n\n"
            f"Статус: ⏳ В черзі",
            parse_mode="Markdown"
        )
    else:
        await update.message.reply_text(f"❌ Помилка: {result}")


@admin_only
async def cmd_exec(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """/exec <link> [accounts] [actions] - Admin execute (no limits)"""
    if not context.args:
        await update.message.reply_text(
            "❓ *Використання:*\n"
            "`/exec <link> [акаунтів] [дії]`\n\n"
            "*Приклади:*\n"
            "`/exec https://x.com/user/status/123`\n"
            "`/exec https://x.com/... 50 like,retweet`\n"
            "`/exec https://x.com/... all` - всі акаунти",
            parse_mode="Markdown"
        )
        return

    link = context.args[0]
    if not re.match(r'https?://(?:twitter\.com|x\.com)/', link):
        await update.message.reply_text("❌ Невірний формат посилання")
        return

    # Parse accounts - support "all"
    accounts_count = 10
    use_all = False
    if len(context.args) > 1:
        if context.args[1].lower() == "all":
            use_all = True
            # Get available accounts count
            ok, accs = await _api_request("GET", "/api/accounts")
            if ok:
                available = sum(1 for a in accs if a.get("status") == "active" and
                              a.get("today_uses", 0) < settings_manager.settings.account_daily_limit)
                accounts_count = available
            else:
                accounts_count = 100
        else:
            try:
                accounts_count = int(context.args[1])
            except ValueError:
                pass

    # Parse actions
    actions = ["view", "like"]
    if len(context.args) > 2:
        actions = [a.strip().lower() for a in context.args[2].split(",")]
        valid_actions = {"view", "like", "retweet", "follow", "comment"}
        actions = [a for a in actions if a in valid_actions]
        if not actions:
            actions = ["view", "like"]

    exec_data = {
        "link": link,
        "actions": actions,
        "action_ratios": {a: 100 for a in actions},
        "accounts_count": accounts_count,
        "accounts_mode": "all" if use_all else "random",
        "delay_min": settings_manager.settings.delay_between_accounts_min,
        "delay_max": settings_manager.settings.delay_between_accounts_max,
        "source": "telegram",
        "source_chat_id": update.effective_chat.id,
        "source_message": f"Admin @{update.effective_user.username or update.effective_user.id}"
    }

    success, result = await _api_request("POST", "/api/link-executions", exec_data)

    if success:
        exec_id = result.get("id", "?")[:8]
        await update.message.reply_text(
            f"✅ *Задачу створено!*\n\n"
            f"ID: `{exec_id}`\n"
            f"Акаунтів: {accounts_count}{' (всі)' if use_all else ''}\n"
            f"Дії: {', '.join(actions)}\n\n"
            f"Статус: ⏳ В черзі",
            parse_mode="Markdown"
        )
    else:
        await update.message.reply_text(f"❌ Помилка: {result}")


@admin_only
async def cmd_quick(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """/quick [N] - Quick execute on replied message"""
    reply = update.message.reply_to_message

    if not reply:
        await update.message.reply_text(
            "❓ Відповідайте на повідомлення з посиланням.\n\n"
            "`/quick` - 5 акаунтів\n"
            "`/quick 20` - 20 акаунтів\n"
            "`/quick all` - всі акаунти",
            parse_mode="Markdown"
        )
        return

    text = reply.text or reply.caption or ""
    link_match = re.search(r'https?://(?:twitter\.com|x\.com)/\S+', text)

    if not link_match:
        await update.message.reply_text("❌ Немає посилання на x.com")
        return

    link = re.sub(r'[.,!?;]+$', '', link_match.group(0))

    # Get accounts count
    accounts = 5
    use_all = False
    if context.args:
        if context.args[0].lower() == "all":
            use_all = True
            ok, accs = await _api_request("GET", "/api/accounts")
            if ok:
                accounts = sum(1 for a in accs if a.get("status") == "active" and
                             a.get("today_uses", 0) < settings_manager.settings.account_daily_limit)
            else:
                accounts = 100
        else:
            try:
                accounts = int(context.args[0])
            except ValueError:
                pass

    exec_data = {
        "link": link,
        "actions": ["view", "like"],
        "action_ratios": {"view": 100, "like": 100},
        "accounts_count": accounts,
        "accounts_mode": "all" if use_all else "random",
        "source": "telegram",
        "source_chat_id": update.effective_chat.id
    }

    success, result = await _api_request("POST", "/api/link-executions", exec_data)

    if success:
        await update.message.reply_text(
            f"✅ Запущено: {accounts} акк{' (всі)' if use_all else ''}, view+like"
        )
    else:
        await update.message.reply_text(f"❌ {result}")


# ============== MONITOR COMMANDS ==============

@admin_only
async def cmd_monitors(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """/monitors - Show all monitors"""
    success, monitors = await _api_request("GET", "/api/chat-monitor")

    if not success:
        await update.message.reply_text(f"❌ Помилка: {monitors}")
        return

    if not monitors:
        await update.message.reply_text(
            "📭 *Немає налаштованих моніторів*\n\n"
            "Використайте `/monitor` для налаштування.",
            parse_mode="Markdown"
        )
        return

    text = f"📡 *Монітори ({len(monitors)}):*\n\n"

    for m in monitors:
        chat_id = m.get("chat_id")
        title = m.get("chat_title") or f"Chat {chat_id}"
        enabled = m.get("enabled", False)
        actions = m.get("actions", [])
        accounts = m.get("accounts_count", 0)
        processed = m.get("links_processed_today", 0)

        status = "🟢" if enabled else "🔴"

        text += f"{status} *{title}*\n"
        text += f"   ID: `{chat_id}`\n"
        text += f"   Дії: {', '.join(actions)}\n"
        text += f"   Акаунтів: {accounts} | Сьогодні: {processed}\n\n"

    await update.message.reply_text(text, parse_mode="Markdown")


@admin_only
async def cmd_monitor(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """/monitor [accounts] [actions] - Configure monitor for current chat"""
    chat_id = update.effective_chat.id
    chat_title = update.effective_chat.title or f"Chat {chat_id}"

    success, current = await _api_request("GET", f"/api/chat-monitor/{chat_id}")

    if not context.args:
        if not success or not current or not current.get("chat_id"):
            await update.message.reply_text(
                f"📡 *Монітор не налаштований*\n\n"
                f"Chat ID: `{chat_id}`\n\n"
                f"*Налаштувати:*\n"
                f"`/monitor 10` - 10 акаунтів\n"
                f"`/monitor 20 like,retweet` - 20 акк, дії\n"
                f"`/monitor all` - всі доступні акаунти",
                parse_mode="Markdown"
            )
        else:
            enabled = current.get("enabled", False)
            actions = current.get("actions", [])
            accounts = current.get("accounts_count", 0)

            text = f"""📡 *Налаштування монітора*

Chat: *{chat_title}*
ID: `{chat_id}`
Статус: {'🟢 Увімкнено' if enabled else '🔴 Вимкнено'}

*Дії:* {', '.join(actions)}
*Акаунтів:* {accounts}

*Команди:*
`/enable` - увімкнути
`/disable` - вимкнути
`/monitor <N> [дії]` - змінити
"""
            await update.message.reply_text(text, parse_mode="Markdown")
        return

    # Parse arguments
    use_all = context.args[0].lower() == "all"

    if use_all:
        ok, accs = await _api_request("GET", "/api/accounts")
        accounts_count = sum(1 for a in accs if a.get("status") == "active") if ok else 50
    else:
        try:
            accounts_count = int(context.args[0])
        except ValueError:
            await update.message.reply_text("❌ Вкажіть число акаунтів або `all`", parse_mode="Markdown")
            return

    actions = ["view", "like"]
    if len(context.args) > 1:
        actions = [a.strip().lower() for a in context.args[1].split(",")]
        valid_actions = {"view", "like", "retweet", "follow", "comment"}
        actions = [a for a in actions if a in valid_actions]
        if not actions:
            actions = ["view", "like"]

    settings = {
        "chat_id": chat_id,
        "chat_title": chat_title,
        "enabled": True,
        "actions": actions,
        "action_ratios": {a: 100 for a in actions},
        "accounts_count": accounts_count,
        "accounts_mode": "all" if use_all else "random",
        "delay_min": settings_manager.settings.delay_between_accounts_min,
        "delay_max": settings_manager.settings.delay_between_accounts_max
    }

    success, result = await _api_request("POST", f"/api/chat-monitor/{chat_id}", settings)

    if success:
        await update.message.reply_text(
            f"✅ *Монітор налаштовано!*\n\n"
            f"Акаунтів: {accounts_count}{' (всі)' if use_all else ''}\n"
            f"Дії: {', '.join(actions)}\n"
            f"Статус: 🟢 Увімкнено",
            parse_mode="Markdown"
        )
    else:
        await update.message.reply_text(f"❌ Помилка: {result}")


@admin_only
async def cmd_enable(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """/enable - Enable monitor"""
    chat_id = update.effective_chat.id
    success, _ = await _api_request("POST", f"/api/chat-monitor/{chat_id}/toggle", {"enabled": True})

    if success:
        await update.message.reply_text("✅ Монітор увімкнено")
    else:
        await update.message.reply_text("❌ Спочатку налаштуйте монітор: `/monitor`", parse_mode="Markdown")


@admin_only
async def cmd_disable(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """/disable - Disable monitor"""
    chat_id = update.effective_chat.id
    success, _ = await _api_request("POST", f"/api/chat-monitor/{chat_id}/toggle", {"enabled": False})

    if success:
        await update.message.reply_text("🔴 Монітор вимкнено")
    else:
        await update.message.reply_text("❌ Монітор не налаштовано")


# ============== STATS & STATUS ==============

@admin_only
async def cmd_stats(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """/stats - Overall statistics"""
    acc_ok, accounts = await _api_request("GET", "/api/accounts")
    exec_ok, executions = await _api_request("GET", "/api/link-executions")
    mon_ok, monitors = await _api_request("GET", "/api/chat-monitor")

    text = "📊 *Статистика*\n\n"

    if acc_ok and accounts:
        active = sum(1 for a in accounts if a.get("status") == "active")
        available = sum(1 for a in accounts if a.get("status") == "active" and
                       a.get("today_uses", 0) < settings_manager.settings.account_daily_limit)
        today_uses = sum(a.get("today_uses", 0) for a in accounts)
        total_uses = sum(a.get("total_uses", 0) for a in accounts)

        text += f"📱 *Акаунти:*\n"
        text += f"  Всього: {len(accounts)} | Активних: {active}\n"
        text += f"  Доступних: {available}\n"
        text += f"  Сьогодні: {today_uses} | Всього: {total_uses}\n\n"

    if exec_ok and executions:
        running = sum(1 for e in executions if e.get("status") == "running")
        pending = sum(1 for e in executions if e.get("status") == "pending")
        completed = sum(1 for e in executions if e.get("status") == "completed")

        text += f"📋 *Задачі:*\n"
        text += f"  Активних: {running} | В черзі: {pending}\n"
        text += f"  Завершено: {completed}\n\n"

    if mon_ok and monitors:
        enabled = sum(1 for m in monitors if m.get("enabled"))
        text += f"📡 *Монітори:* {len(monitors)} (активних: {enabled})\n\n"

    # User stats
    users_count = len(user_data_manager.users)
    admins_count = len(admin_manager.admins)
    text += f"👥 *Користувачі:* {users_count} | Адміни: {admins_count}\n"

    await update.message.reply_text(text, parse_mode="Markdown")


@admin_only
async def cmd_bot_status(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """/bot_status - System status"""
    text = "🤖 *Статус системи*\n\n"

    api_ok, _ = await _api_request("GET", "/api/accounts")
    text += f"API: {'✅' if api_ok else '❌'}\n"

    ads_ok, profiles = await _api_request("GET", "/api/adspower/profiles")
    text += f"AdsPower: {'✅' if ads_ok else '❌'}"
    if ads_ok and profiles:
        text += f" ({len(profiles)} профілів)"
    text += "\n"

    text += f"\n*Telegram:*\n"
    text += f"Chat ID: `{update.effective_chat.id}`\n"
    if update.effective_chat.title:
        text += f"Назва: {update.effective_chat.title}\n"

    text += f"\n*Адміни:* {len(admin_manager.admins)}\n"
    text += f"*Blacklist:* {len(blacklist_manager.blocked_users)} users, {len(blacklist_manager.blocked_chats)} chats\n"

    await update.message.reply_text(text, parse_mode="Markdown")


async def cmd_my_stats(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """/my_stats - Show your personal stats"""
    user_id = update.effective_user.id
    user = user_data_manager.get_user(
        user_id,
        update.effective_user.username or "",
        update.effective_user.first_name or ""
    )
    is_admin = admin_manager.is_admin(user_id)
    s = settings_manager.settings

    max_daily = s.admin_max_daily_requests if is_admin else s.user_max_daily_requests
    cooldown = user.custom_cooldown or (s.admin_cooldown_minutes if is_admin else s.user_cooldown_minutes)
    max_acc = user.custom_max_accounts or (s.admin_max_accounts if is_admin else s.user_max_accounts)

    # Calculate cooldown remaining
    cd_remaining = ""
    if cooldown > 0 and user.last_request_time:
        last_time = datetime.fromisoformat(user.last_request_time)
        cooldown_end = last_time + timedelta(minutes=cooldown)
        if datetime.now() < cooldown_end:
            remaining = (cooldown_end - datetime.now()).seconds // 60
            cd_remaining = f" (залишилось {remaining + 1} хв)"

    text = f"""📊 *Ваша статистика*

👤 ID: `{user_id}`
Статус: {'👑 Власник' if admin_manager.is_owner(user_id) else '⭐ Супер-адмін' if admin_manager.is_super_admin(user_id) else '👤 Адмін' if is_admin else '🙂 Користувач'}

📈 *Використання:*
• Сьогодні: {user.requests_today}/{max_daily if max_daily > 0 else '∞'}
• Всього: {user.requests_total}
• Кулдаун: {cooldown} хв{cd_remaining}

⚙️ *Ваші ліміти:*
• Макс акаунтів: {max_acc if max_acc > 0 else '∞'}
• Дозволені дії: {', '.join(s.admin_allowed_actions if is_admin else s.user_allowed_actions)}
"""

    if user.is_whitelisted:
        text += "\n🔓 *Whitelist* - ліміти не діють"

    await update.message.reply_text(text, parse_mode="Markdown")


# ============== HELP COMMAND ==============

async def cmd_bot_help(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """/bot_help - Show all commands"""
    user_id = update.effective_user.id
    is_admin = admin_manager.is_admin(user_id)
    is_super = admin_manager.is_super_admin(user_id)
    is_owner = admin_manager.is_owner(user_id)

    text = """📚 *Команди бота*

"""

    # Commands for everyone
    text += """👤 *Для всіх:*
`/do <link> [N] [дії]` - накрутка
`/my_stats` - ваша статистика
`/iam_admin` - стати адміном
`/ping` - фільтр гілки
`/status` - статус фільтрації

"""

    if is_admin:
        text += """👑 *Для адмінів:*
`/exec <link> [N/all] [дії]` - накрутка без лімітів
`/quick [N/all]` - швидка (reply)
`/tasks` - список задач
`/cancel <id/all/pending>` - скасувати
`/taskinfo <id>` - деталі задачі

`/accounts` - акаунти
`/acc_status` - статус акаунтів

`/monitors` - всі монітори
`/monitor [N/all] [дії]` - налаштувати
`/enable` `/disable` - увімкнути/вимкнути

`/stats` - статистика
`/bot_status` - статус системи
`/admins` - список адмінів
`/userinfo [id]` - інфо юзера
`/users` - список користувачів

"""

    if is_super:
        text += """⭐ *Для супер-адмінів:*
`/settings` - всі налаштування
`/set <param> <value>` - змінити
`/setactions <user/admin> <дії>`
`/setuser <id> <param> <value>`
`/block` `/unblock` - чорний список
`/blacklist` - показати blacklist

"""

    if is_owner:
        text += """👑 *Для власника:*
`/addadmin <id> [super]`
`/removeadmin <id>`
`/setsuper <id> [on/off]`

"""

    text += """💡 *Приклади:*
`/do https://x.com/... 10 like`
`/exec https://x.com/... all like,retweet`
`/monitor 50 view,like,retweet`
`/set user_max 10`
`/cancel all`
"""

    await update.message.reply_text(text, parse_mode="Markdown")


# ============== CALLBACK HANDLERS ==============

async def callback_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handle inline keyboard callbacks"""
    query = update.callback_query
    await query.answer()

    data = query.data

    if data.startswith("cancel_"):
        exec_id = data.replace("cancel_", "")
        success, _ = await _api_request("DELETE", f"/api/link-executions/{exec_id}")
        if success:
            await query.edit_message_text(f"✅ Задачу `{exec_id}` скасовано", parse_mode="Markdown")
        else:
            await query.edit_message_text("❌ Не вдалося скасувати")

    elif data.startswith("enable_"):
        chat_id = data.replace("enable_", "")
        await _api_request("POST", f"/api/chat-monitor/{chat_id}/toggle", {"enabled": True})
        await query.edit_message_text("✅ Монітор увімкнено")

    elif data.startswith("disable_"):
        chat_id = data.replace("disable_", "")
        await _api_request("POST", f"/api/chat-monitor/{chat_id}/toggle", {"enabled": False})
        await query.edit_message_text("🔴 Монітор вимкнено")


# ============== REGISTRATION ==============

def register_admin_commands(application: Application) -> None:
    """Register all command handlers"""

    # Admin management
    application.add_handler(CommandHandler("iam_admin", cmd_iam_admin))
    application.add_handler(CommandHandler("admins", cmd_admins))
    application.add_handler(CommandHandler("addadmin", cmd_addadmin))
    application.add_handler(CommandHandler("removeadmin", cmd_removeadmin))
    application.add_handler(CommandHandler("setsuper", cmd_setsuper))

    # Settings
    application.add_handler(CommandHandler("settings", cmd_settings))
    application.add_handler(CommandHandler("set", cmd_set))
    application.add_handler(CommandHandler("setactions", cmd_setactions))

    # User management
    application.add_handler(CommandHandler("userinfo", cmd_userinfo))
    application.add_handler(CommandHandler("setuser", cmd_setuser))
    application.add_handler(CommandHandler("users", cmd_users))
    application.add_handler(CommandHandler("my_stats", cmd_my_stats))

    # Blacklist
    application.add_handler(CommandHandler("block", cmd_block))
    application.add_handler(CommandHandler("unblock", cmd_unblock))
    application.add_handler(CommandHandler("blacklist", cmd_blacklist))

    # Accounts
    application.add_handler(CommandHandler("accounts", cmd_accounts))
    application.add_handler(CommandHandler("acc_status", cmd_acc_status))

    # Tasks/Executions
    application.add_handler(CommandHandler("tasks", cmd_tasks))
    application.add_handler(CommandHandler("cancel", cmd_cancel))
    application.add_handler(CommandHandler("taskinfo", cmd_taskinfo))
    application.add_handler(CommandHandler("do", cmd_do))
    application.add_handler(CommandHandler("exec", cmd_exec))
    application.add_handler(CommandHandler("quick", cmd_quick))

    # Monitors
    application.add_handler(CommandHandler("monitors", cmd_monitors))
    application.add_handler(CommandHandler("monitor", cmd_monitor))
    application.add_handler(CommandHandler("enable", cmd_enable))
    application.add_handler(CommandHandler("disable", cmd_disable))

    # Stats
    application.add_handler(CommandHandler("stats", cmd_stats))
    application.add_handler(CommandHandler("bot_status", cmd_bot_status))
    application.add_handler(CommandHandler("bot_help", cmd_bot_help))

    # Callbacks
    application.add_handler(CallbackQueryHandler(callback_handler))

    logger.info("Admin commands registered successfully")


# Export managers
def get_admin_manager() -> AdminManager:
    return admin_manager

def get_settings_manager() -> SettingsManager:
    return settings_manager

def get_user_data_manager() -> UserDataManager:
    return user_data_manager

def get_blacklist_manager() -> BlacklistManager:
    return blacklist_manager
