"""
Telegram Bot Integration Module
Uses python-telegram-bot library (simple Bot API, token only)
"""
import asyncio
import logging
import re
import json
import os
from typing import Optional, Callable, List, Dict, Any
from dataclasses import dataclass, field, asdict
from datetime import datetime

import aiohttp

# python-telegram-bot library
from telegram import Update, Bot, Message
from telegram.ext import (
    Application,
    CommandHandler,
    MessageHandler,
    filters,
    ContextTypes,
)

# Import admin commands (will register them on bot start)
try:
    from admin_commands import register_admin_commands, get_admin_manager
    ADMIN_COMMANDS_AVAILABLE = True
except ImportError:
    ADMIN_COMMANDS_AVAILABLE = False
    register_admin_commands = None
    get_admin_manager = None

logger = logging.getLogger(__name__)


@dataclass
class TelegramMessage:
    """Represents a Telegram message"""
    message_id: int
    chat_id: int
    chat_title: str
    sender_name: str
    text: str
    date: datetime
    x_links: List[str] = field(default_factory=list)
    link_ratios: Dict[str, Dict[str, int]] = field(default_factory=dict)  # URL -> {action: ratio%}
    link_overrides: Dict[str, Dict[str, Any]] = field(default_factory=dict)  # URL -> {accounts_override, actions_list, counts}
    thread_id: Optional[int] = None  # For topic/thread filtering
    
    def to_dict(self) -> Dict[str, Any]:
        return {
            "message_id": self.message_id,
            "chat_id": self.chat_id,
            "chat_title": self.chat_title,
            "sender_name": self.sender_name,
            "text": self.text,
            "date": self.date.isoformat() if self.date else None,
            "x_links": self.x_links,
            "thread_id": self.thread_id,
            "link_ratios": self.link_ratios,
            "link_overrides": self.link_overrides
        }


@dataclass
class ChatInfo:
    """Represents a Telegram chat/group"""
    chat_id: int
    title: str
    type: str  # 'private', 'group', 'supergroup', 'channel'
    unread_count: int = 0
    last_message: Optional[str] = None
    
    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

# Alias for backward compatibility
TelegramChat = ChatInfo


class TelegramBotManager:
    """
    Manages Telegram bot connection and message monitoring.
    Uses simple Bot API with token only (no phone number needed).
    
    IMPORTANT: Bot API limitations:
    - Bot can only receive messages from chats where it's a member
    - Bot needs to be added to groups/channels to monitor them
    - Bot cannot read history before it was added
    - Privacy mode: by default, bots only see messages with commands or @mentions
      (admin can disable privacy mode in group settings)
    """
    
    # Regex patterns for X.com/Twitter links
    X_LINK_PATTERNS = [
        r'https?://(?:www\.)?(?:twitter\.com|x\.com)/([a-zA-Z0-9_]+)(?:/status/(\d+))?',
        r'(?:twitter\.com|x\.com)/([a-zA-Z0-9_]+)(?:/status/(\d+))?',
    ]
    
    def __init__(self):
        self.bot_token: Optional[str] = None
        self.application: Optional[Application] = None
        self.bot: Optional[Bot] = None
        self.is_running = False
        self.event_loop = None  # Store event loop for thread-safe calls
        
        # Callbacks for GUI updates
        self.on_new_message: Optional[Callable[[TelegramMessage], None]] = None
        self.on_connection_status: Optional[Callable[[bool, str], None]] = None
        
        # API URL for saving to server
        self.api_url = "http://localhost:8000"
        
        # Store recent messages (limited buffer)
        self.messages: List[TelegramMessage] = []
        self.max_messages = 1000
        
        # Store known chats
        self.chats: Dict[int, ChatInfo] = {}
        
        # Monitored chat IDs (empty = all)
        self.monitored_chat_ids: List[int] = []
        
        # Active thread ID per chat (where /ping was called)
        self.active_thread_ids: Dict[int, Optional[int]] = {}
        
        # Load history on init
        self._load_history()
    
    def validate_ratio_format(self, text: str) -> Dict[str, Any]:
        """
        Validate ratio format and return detailed result.
        Format: view:like:retweet:comment URL
        Numbers are ABSOLUTE counts, not percentages!
        
        Example: 100:30:0:0 https://x.com/user/status/123
        - Opens 100 profiles (max of all numbers)
        - All 100 do VIEW
        - 30 of them do LIKE
        - 0 retweet, 0 comment
        
        Returns: {
            'valid': bool,
            'error': str or None,
            'help': str or None,
            'parsed': list of parsed items or None,
            'accounts_count': int (max number from format)
        }
        """
        if not text:
            return {
                'valid': False,
                'error': '❌ Пусте повідомлення',
                'help': None,
                'parsed': None
            }
        
        text = text.strip()
        
        # Check for X.com/Twitter URL
        url_pattern = r'https?://(?:twitter\.com|x\.com)/\S+'
        has_url = bool(re.search(url_pattern, text, re.IGNORECASE))
        
        if not has_url:
            return {
                'valid': False,
                'error': '❌ Не знайдено посилання на X.com/Twitter',
                'help': '💡 Формат: `view:like:retweet:comment URL`\nПриклад: `100:30:0:0 https://x.com/user/status/123`\n(100 переглядів, 30 лайків)',
                'parsed': None
            }
        
        # Check for ratio pattern: view:like:retweet:comment URL
        ratio_pattern = r'(\d+):(\d+):(\d+):(\d+)\s*(https?://(?:twitter\.com|x\.com)/\S+)'
        matches = re.findall(ratio_pattern, text, re.IGNORECASE)
        
        if not matches:
            # URL found but no ratios - check if partial ratio format
            partial_ratio = re.search(r'(\d+):(\d+)', text)
            if partial_ratio:
                return {
                    'valid': False,
                    'error': '❌ Неповний формат',
                    'help': '💡 Потрібно 4 числа через двокрапку:\n`view:like:retweet:comment`\n\nПриклад: `100:30:0:0 https://x.com/...`\n\n📊 Числа = кількість профілів:\n• 1-е = переглядів\n• 2-е = лайків\n• 3-е = ретвітів\n• 4-е = коментарів',
                    'parsed': None
                }
            else:
                # Just URL without ratios - use monitor settings
                urls = re.findall(url_pattern, text, re.IGNORECASE)
                return {
                    'valid': True,
                    'error': None,
                    'help': None,
                    'parsed': [{'url': url, 'ratios': {}, 'has_custom_ratios': False, 'accounts_override': None} for url in urls],
                    'accounts_override': None
                }
        
        # Validate each match
        parsed = []
        errors = []
        
        for match in matches:
            view_count = int(match[0])
            like_count = int(match[1])
            retweet_count = int(match[2])
            comment_count = int(match[3])
            url = match[4]
            
            # Clean URL
            url = re.sub(r'[.,!?;]+$', '', url)
            
            # Max number = total profiles to open
            max_count = max(view_count, like_count, retweet_count, comment_count)
            
            if max_count == 0:
                errors.append('❌ Всі числа = 0, нічого не буде виконано')
                continue
            
            if max_count > 500:
                errors.append(f'❌ Забагато профілів: {max_count} (макс 500)')
                continue
            
            # Calculate percentages based on max_count
            # These will be used to decide which accounts do which action
            ratios = {}
            actions = []
            actions_list = []
            
            if view_count > 0:
                ratio = int((view_count / max_count) * 100)
                ratios['view'] = ratio
                actions.append(f'👁 {view_count} переглядів')
                actions_list.append('view')
            if like_count > 0:
                ratio = int((like_count / max_count) * 100)
                ratios['like'] = ratio
                actions.append(f'❤️ {like_count} лайків')
                actions_list.append('like')
            if retweet_count > 0:
                ratio = int((retweet_count / max_count) * 100)
                ratios['retweet'] = ratio
                actions.append(f'🔄 {retweet_count} ретвітів')
                actions_list.append('retweet')
            if comment_count > 0:
                ratio = int((comment_count / max_count) * 100)
                ratios['comment'] = ratio
                actions.append(f'💬 {comment_count} коментів')
                actions_list.append('comment')
            
            parsed.append({
                'url': url,
                'ratios': ratios,
                'has_custom_ratios': True,
                'accounts_override': max_count,  # Override monitor's account count
                'actions_list': actions_list,
                'actions_summary': actions,
                'counts': {
                    'view': view_count,
                    'like': like_count,
                    'retweet': retweet_count,
                    'comment': comment_count,
                    'total': max_count
                }
            })
        
        if errors:
            return {
                'valid': False,
                'error': '\n'.join(errors),
                'help': '💡 Формат: `view:like:retweet:comment URL`\nЧисла = кількість профілів\n\nПриклад: `100:30:0:0 https://x.com/...`\n(100 переглядів, 30 лайків)',
                'parsed': None
            }
        
        return {
            'valid': True,
            'error': None,
            'help': None,
            'parsed': parsed
        }
    
    def extract_link_with_ratios(self, text: str) -> List[Dict[str, Any]]:
        """
        Extract X.com links with optional count prefixes.
        Format: view:like:retweet:comment URL
        Numbers are ABSOLUTE counts!
        
        Example: 100:30:0:0 https://x.com/user/status/123
        - Opens 100 profiles (max number)
        - All 100 view, 30 like
        
        Returns: List of dicts with 'url', 'ratios', 'accounts_override', 'actions_list'
        """
        if not text:
            return []
        
        results = []
        
        # Pattern for counts + URL: "number:number:number:number URL"
        ratio_pattern = r'(\d+):(\d+):(\d+):(\d+)\s*(https?://(?:twitter\.com|x\.com)/\S+)'
        
        # Find all count + URL combinations
        ratio_matches = re.findall(ratio_pattern, text, re.IGNORECASE)
        processed_urls = set()
        
        for match in ratio_matches:
            view_count = int(match[0])
            like_count = int(match[1])
            retweet_count = int(match[2])
            comment_count = int(match[3])
            url = match[4]
            
            # Clean URL (remove trailing punctuation)
            url = re.sub(r'[.,!?;]+$', '', url)
            
            # Max count = total profiles to use
            max_count = max(view_count, like_count, retweet_count, comment_count)
            
            if max_count == 0:
                continue
            
            # Calculate ratios (percentages) for each action
            ratios = {}
            actions_list = []
            
            if view_count > 0:
                ratios['view'] = int((view_count / max_count) * 100)
                actions_list.append('view')
            if like_count > 0:
                ratios['like'] = int((like_count / max_count) * 100)
                actions_list.append('like')
            if retweet_count > 0:
                ratios['retweet'] = int((retweet_count / max_count) * 100)
                actions_list.append('retweet')
            if comment_count > 0:
                ratios['comment'] = int((comment_count / max_count) * 100)
                actions_list.append('comment')
            
            results.append({
                'url': url,
                'ratios': ratios,
                'accounts_override': max_count,
                'actions_list': actions_list,
                'counts': {
                    'view': view_count,
                    'like': like_count,
                    'retweet': retweet_count,
                    'comment': comment_count
                }
            })
            processed_urls.add(url)
            
            logger.info(f"📊 Parsed counts for {url}: view={view_count}, like={like_count}, rt={retweet_count}, comment={comment_count} -> {max_count} profiles")
        
        # Also find regular URLs without ratios
        
        # Also find regular URLs without ratios
        regular_links = self.extract_x_links(text)
        for url in regular_links:
            if url not in processed_urls:
                results.append({
                    'url': url,
                    'ratios': {}  # No ratios = 100% for all actions
                })
        
        return results
        
    def extract_x_links(self, text: str) -> List[str]:
        """Extract X.com/Twitter links from text"""
        if not text:
            return []
        
        links = []
        for pattern in self.X_LINK_PATTERNS:
            matches = re.findall(pattern, text, re.IGNORECASE)
            for match in matches:
                if isinstance(match, tuple):
                    username = match[0]
                    status_id = match[1] if len(match) > 1 and match[1] else None
                    if status_id:
                        link = f"https://x.com/{username}/status/{status_id}"
                    else:
                        link = f"https://x.com/{username}"
                    links.append(link)
                else:
                    links.append(f"https://x.com/{match}")
        
        # Remove duplicates while preserving order
        seen = set()
        unique_links = []
        for link in links:
            if link not in seen:
                seen.add(link)
                unique_links.append(link)
        
        return unique_links
    
    def _load_history(self) -> None:
        """Load message and chat history from server (sync wrapper)"""
        # Run async load in sync context
        try:
            import requests
            # Load chats
            resp = requests.get(f"{self.api_url}/api/telegram/chats", timeout=15)
            if resp.ok:
                chats = resp.json()
                for chat in chats:
                    chat_id = chat.get("chat_id")
                    if chat_id:
                        self.chats[int(chat_id)] = ChatInfo(
                            chat_id=int(chat_id),
                            title=chat.get("title", f"Chat {chat_id}"),
                            type=chat.get("type", "private")
                        )
                        # Load active thread for this chat
                        active_thread = chat.get("active_thread_id")
                        if active_thread is not None:
                            self.active_thread_ids[int(chat_id)] = active_thread
                            logger.info(f"Restored thread filter for chat {chat_id}: thread {active_thread}")
                logger.info(f"Loaded {len(self.chats)} chats from history")
            
            # Load messages
            resp = requests.get(f"{self.api_url}/api/telegram/messages?limit=500", timeout=15)
            if resp.ok:
                messages = resp.json()
                for msg_data in messages:
                    try:
                        date = None
                        if msg_data.get("date"):
                            from datetime import datetime
                            try:
                                date = datetime.fromisoformat(msg_data["date"])
                            except:
                                pass
                        
                        msg = TelegramMessage(
                            message_id=msg_data.get("message_id", 0),
                            chat_id=msg_data.get("chat_id", 0),
                            chat_title=msg_data.get("chat_title", ""),
                            sender_name=msg_data.get("sender_name", ""),
                            text=msg_data.get("text", ""),
                            date=date,
                            x_links=msg_data.get("x_links", []),
                            thread_id=msg_data.get("thread_id")
                        )
                        self.messages.append(msg)
                    except Exception as e:
                        logger.warning(f"Failed to load message: {e}")
                logger.info(f"Loaded {len(self.messages)} messages from history")
                
        except Exception as e:
            logger.warning(f"Failed to load history: {e}")
    
    async def _async_save_message(self, message: TelegramMessage) -> None:
        """Save a message to server asynchronously"""
        try:
            timeout = aiohttp.ClientTimeout(total=5)
            async with aiohttp.ClientSession(timeout=timeout) as session:
                await session.post(
                    f"{self.api_url}/api/telegram/save-message",
                    json=message.to_dict()
                )
        except Exception as e:
            logger.debug(f"Failed to save message: {e}")
    
    def _save_message(self, message: TelegramMessage) -> None:
        """Save a message to server (fire and forget async)"""
        if self.event_loop and self.event_loop.is_running():
            asyncio.run_coroutine_threadsafe(
                self._async_save_message(message),
                self.event_loop
            )
        else:
            # Fallback to sync
            import requests
            try:
                requests.post(
                    f"{self.api_url}/api/telegram/save-message",
                    json=message.to_dict(),
                    timeout=5
                )
            except Exception as e:
                logger.debug(f"Failed to save message: {e}")
    
    async def _async_save_active_thread(self, chat_id: int, thread_id: Optional[int]) -> None:
        """Save active thread ID for a chat to server"""
        try:
            timeout = aiohttp.ClientTimeout(total=5)
            async with aiohttp.ClientSession(timeout=timeout) as session:
                await session.post(
                    f"{self.api_url}/api/telegram/chats/{chat_id}/active-thread",
                    json={"active_thread_id": thread_id}
                )
                logger.info(f"💾 Saved active thread {thread_id} for chat {chat_id}")
        except Exception as e:
            logger.error(f"Failed to save active thread: {e}")
    
    def _save_active_thread(self, chat_id: int, thread_id: Optional[int]) -> None:
        """Save active thread to server (fire and forget async)"""
        if self.event_loop and self.event_loop.is_running():
            asyncio.run_coroutine_threadsafe(
                self._async_save_active_thread(chat_id, thread_id),
                self.event_loop
            )
        else:
            # Fallback to sync
            import requests
            try:
                requests.post(
                    f"{self.api_url}/api/telegram/chats/{chat_id}/active-thread",
                    json={"active_thread_id": thread_id},
                    timeout=5
                )
                logger.info(f"💾 Saved active thread {thread_id} for chat {chat_id}")
            except Exception as e:
                logger.error(f"Failed to save active thread: {e}")
    
    async def _async_save_chat(self, chat: ChatInfo) -> None:
        """Save a chat to server asynchronously"""
        try:
            timeout = aiohttp.ClientTimeout(total=5)
            async with aiohttp.ClientSession(timeout=timeout) as session:
                await session.post(
                    f"{self.api_url}/api/telegram/save-chat",
                    json=chat.to_dict()
                )
        except Exception as e:
            logger.debug(f"Failed to save chat: {e}")
    
    def _save_chat(self, chat: ChatInfo) -> None:
        """Save a chat to server (fire and forget async)"""
        if self.event_loop and self.event_loop.is_running():
            asyncio.run_coroutine_threadsafe(
                self._async_save_chat(chat),
                self.event_loop
            )
        else:
            # Fallback to sync
            import requests
            try:
                requests.post(
                    f"{self.api_url}/api/telegram/save-chat",
                    json=chat.to_dict(),
                    timeout=5
                )
            except Exception as e:
                logger.debug(f"Failed to save chat: {e}")
    
    async def start(self, bot_token: str) -> bool:
        """
        Start the bot with the provided token.
        
        Args:
            bot_token: Telegram Bot API token from @BotFather
            
        Returns:
            True if started successfully, False otherwise
        """
        try:
            self.bot_token = bot_token
            
            # Create application with custom settings
            # Disable job_queue to avoid weak reference issues with Python 3.13
            builder = Application.builder().token(bot_token)
            builder = builder.concurrent_updates(False)
            builder = builder.job_queue(None)  # Disable job queue (fixes weak reference error)
            self.application = builder.build()
            self.bot = self.application.bot
            
            # Test connection by getting bot info
            bot_info = await self.bot.get_me()
            logger.info(f"Connected as bot: @{bot_info.username} ({bot_info.first_name})")
            
            # Register handlers BEFORE initialize
            self.application.add_handler(
                MessageHandler(filters.TEXT & ~filters.COMMAND, self._handle_message)
            )
            self.application.add_handler(
                MessageHandler(filters.PHOTO | filters.VIDEO | filters.Document.ALL, self._handle_media)
            )
            self.application.add_handler(
                CommandHandler("start", self._handle_start)
            )
            self.application.add_handler(
                CommandHandler("help", self._handle_help)
            )
            self.application.add_handler(
                CommandHandler("chats", self._handle_chats)
            )
            self.application.add_handler(
                CommandHandler("ping", self._handle_ping)
            )
            self.application.add_handler(
                CommandHandler("reset", self._handle_reset_thread)
            )
            self.application.add_handler(
                CommandHandler("status", self._handle_status)
            )
            self.application.add_handler(
                CommandHandler("help", self._handle_help)
            )

            # Register admin commands (from admin_commands.py)
            if ADMIN_COMMANDS_AVAILABLE and register_admin_commands:
                try:
                    register_admin_commands(self.application)
                    logger.info("Admin commands module loaded successfully")
                except Exception as e:
                    logger.warning(f"Failed to load admin commands: {e}")

            # Initialize and start application
            await self.application.initialize()
            await self.application.start()
            
            # Store the event loop for thread-safe calls
            self.event_loop = asyncio.get_running_loop()
            
            # Start polling - use run_polling approach via updater
            if self.application.updater:
                await self.application.updater.start_polling(
                    drop_pending_updates=True,
                    allowed_updates=["message", "channel_post"]
                )
            
            self.is_running = True
            
            if self.on_connection_status:
                self.on_connection_status(True, f"Підключено як @{bot_info.username}")
            
            return True
            
        except Exception as e:
            logger.error(f"Failed to start bot: {e}")
            import traceback
            traceback.print_exc()
            if self.on_connection_status:
                self.on_connection_status(False, f"Помилка: {str(e)}")
            return False
    
    async def stop(self):
        """Stop the bot"""
        try:
            if self.application:
                if self.application.updater and self.application.updater.running:
                    await self.application.updater.stop()
                await self.application.stop()
                await self.application.shutdown()
            
            self.is_running = False
            self.application = None
            self.bot = None
            
            if self.on_connection_status:
                self.on_connection_status(False, "Відключено")
                
        except Exception as e:
            logger.error(f"Error stopping bot: {e}")
    
    async def _handle_start(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Handle /start command"""
        base_text = (
            "👋 Привіт! Я бот для моніторингу X.com посилань.\n\n"
            "📌 Додайте мене в групу або канал, щоб я міг відстежувати посилання.\n\n"
            "📋 *Базові команди:*\n"
            "/ping - Встановити активну гілку для парсингу\n"
            "/status - Перевірити поточні налаштування\n"
            "/reset - Скинути фільтр гілки\n"
            "/chats - Список чатів де я є\n"
            "/help - Формат накрутки\n\n"
        )

        # Add admin commands info if available
        if ADMIN_COMMANDS_AVAILABLE:
            base_text += (
                "🔐 *Адмін-команди:*\n"
                "/iam\\_admin - Стати адміном (перший = власник)\n"
                "/bot\\_help - Всі команди керування\n"
                "/accounts - Список акаунтів\n"
                "/monitors - Налаштування моніторів\n"
                "/stats - Статистика\n"
            )

        await update.message.reply_text(base_text, parse_mode="Markdown")
    
    async def _handle_help(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Handle /help command"""
        await update.message.reply_text(
            "🔍 Я автоматично знаходжу посилання на X.com/Twitter у повідомленнях.\n\n"
            "📋 Команди:\n"
            "/ping - Встановити активну гілку (topic/thread) для парсингу посилань\n"
            "/status - Показати поточний статус фільтрації і активну гілку\n"
            "/reset - Скинути фільтр гілки і парсити з усіх гілок\n"
            "/chats - Список всіх відомих чатів\n"
            "/help - Ця допомога\n\n"
            "🧵 **Робота з гілками (topics):**\n"
            "• Напишіть `/ping` в потрібній гілці\n"
            "• Бот запам'ятає цю гілку\n"
            "• Тепер він буде парсити посилання ТІЛЬКИ з цієї гілки\n"
            "• Використайте `/status` щоб перевірити яка гілка активна\n"
            "• Щоб парсити з усіх гілок - напишіть `/reset`\n\n"
            "⚙️ Як налаштувати:\n"
            "1. Додайте мене в групу/канал як адміністратора\n"
            "2. Вимкніть Privacy Mode (Settings → Bot Settings)\n"
            "3. Я почну відстежувати всі повідомлення\n\n"
            "📊 Всі знайдені посилання відображаються в GUI додатку."
        )
    
    async def _handle_chats(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Handle /chats command"""
        if not self.chats:
            await update.message.reply_text("📭 Поки що немає відомих чатів.")
            return
        
        text = "📋 Відомі чати:\n\n"
        for chat_id, chat_info in self.chats.items():
            text += f"• {chat_info.title} ({chat_info.type})\n"
            text += f"  ID: `{chat_id}`\n"
        
        await update.message.reply_text(text, parse_mode="Markdown")
    
    async def _handle_ping(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Handle /ping command - returns chat ID for identification"""
        message = update.message or update.channel_post
        if not message:
            return
        
        chat = message.chat
        chat_type = chat.type
        chat_title = chat.title or chat.first_name or f"Chat {chat.id}"
        
        # Get thread ID if this is in a topic/thread
        thread_id = getattr(message, 'message_thread_id', None)
        
        # Store active thread for this chat
        self.active_thread_ids[chat.id] = thread_id
        
        # Save to server for persistence
        self._save_active_thread(chat.id, thread_id)
        
        # Update chat info
        if chat.id not in self.chats:
            self.chats[chat.id] = ChatInfo(
                chat_id=chat.id,
                title=chat_title,
                type=chat_type
            )
        
        # Build response
        response = (
            f"🏓 **Pong!**\n\n"
            f"📍 **Інформація про чат:**\n"
            f"• Назва: {chat_title}\n"
            f"• ID: `{chat.id}`\n"
            f"• Тип: {chat_type}\n"
        )
        
        if thread_id:
            response += f"• Thread ID: `{thread_id}`\n"
            response += f"\n🧵 **Активна гілка встановлена!**\n"
            response += f"Бот тепер буде парсити посилання тільки з цієї гілки.\n"
        else:
            response += f"\n💬 **Звичайний чат (без гілок)**\n"
            response += f"Бот буде парсити всі посилання в цьому чаті.\n"
        
        if message.from_user:
            user = message.from_user
            response += (
                f"\n👤 **Відправник:**\n"
                f"• Ім'я: {user.full_name}\n"
                f"• Username: @{user.username or 'немає'}\n"
                f"• User ID: `{user.id}`\n"
            )
        
        response += (
            f"\n💡 Використовуйте Chat ID `{chat.id}` в налаштуваннях GUI "
            f"для моніторингу цього чату."
        )
        
        logger.info(f"Ping from chat {chat.id}, thread {thread_id} - Active thread set")
        
        await message.reply_text(response, parse_mode="Markdown")
    
    async def _handle_reset_thread(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Handle /reset command - reset active thread filter"""
        message = update.message or update.channel_post
        if not message:
            return
        
        chat = message.chat
        
        # Check if there was an active thread
        had_active_thread = chat.id in self.active_thread_ids and self.active_thread_ids[chat.id] is not None
        
        # Remove active thread filter for this chat
        if chat.id in self.active_thread_ids:
            del self.active_thread_ids[chat.id]
            # Save to server
            self._save_active_thread(chat.id, None)
        
        response = "🔄 **Фільтр гілки скинуто!**\n\n"
        
        if had_active_thread:
            response += "Бот тепер буде парсити посилання з усіх гілок цього чату.\n"
        else:
            response += "Фільтр гілки не був активний.\n"
        
        response += "\n💡 Використайте `/ping` в потрібній гілці щоб встановити новий фільтр."
        
        logger.info(f"Thread filter reset for chat {chat.id}")
        
        await message.reply_text(response, parse_mode="Markdown")
    
    async def _handle_status(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Handle /status command - show current thread filter status"""
        message = update.message or update.channel_post
        if not message:
            return
        
        chat = message.chat
        thread_id = getattr(message, 'message_thread_id', None)
        
        response = "📊 **Статус фільтрації**\n\n"
        response += f"📍 **Поточний чат:**\n"
        response += f"• ID: `{chat.id}`\n"
        response += f"• Тип: {chat.type}\n"
        
        if thread_id:
            response += f"• Ви в гілці: `{thread_id}`\n"
        else:
            response += f"• Ви в основному чаті (без гілки)\n"
        
        response += f"\n🧵 **Активний фільтр:**\n"
        
        if chat.id in self.active_thread_ids:
            active_thread = self.active_thread_ids[chat.id]
            if active_thread is not None:
                if active_thread == thread_id:
                    response += f"✅ Активна гілка: `{active_thread}` (це поточна гілка!)\n"
                else:
                    response += f"⚠️ Активна гілка: `{active_thread}` (ви в іншій гілці!)\n"
                response += f"\n💡 Бот парсить посилання ТІЛЬКИ з гілки `{active_thread}`\n"
            else:
                response += f"ℹ️ Фільтр не встановлено\n"
                response += f"\n💡 Бот парсить посилання з усіх гілок\n"
        else:
            response += f"ℹ️ Фільтр не встановлено\n"
            response += f"\n💡 Бот парсить посилання з усіх гілок\n"
        
        response += f"\n**Команди:**\n"
        response += f"• `/ping` - встановити цю гілку активною\n"
        response += f"• `/reset` - скинути фільтр\n"
        response += f"• `/help` - формат накрутки\n"
        
        await message.reply_text(response, parse_mode="Markdown")
    
    async def _handle_help(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Handle /help command - explain ratio format"""
        message = update.message or update.channel_post
        if not message:
            return
        
        thread_id = getattr(message, 'message_thread_id', None)
        
        help_text = """📚 *Формат накрутки*

🔢 *Структура:* `view:like:retweet:comment URL`

📝 *Приклади:*
• `100:30:0:0 https://x.com/...`
  👁 100 переглядів, ❤️ 30 лайків
  _(відкриє 100 профілів, 30 з них лайкнуть)_

• `50:50:10:0 https://x.com/...`
  👁 50 переглядів, ❤️ 50 лайків, 🔄 10 ретвітів
  _(відкриє 50 профілів)_

• `200:0:0:0 https://x.com/...`
  👁 200 переглядів (без лайків)

📊 *Числа = кількість профілів:*
• 1-е = скільки переглянуть
• 2-е = скільки лайкнуть
• 3-е = скільки ретвітнуть
• 4-е = скільки прокоментують

⚙️ *Як це працює:*
• Найбільше число = скільки профілів відкриється
• Менші числа = скільки з них зроблять дію
• 0 = дія не виконується
• Без чисел = налаштування з монітора

❓ *Команди:*
• `/ping` - фільтр гілки
• `/reset` - скинути фільтр
• `/status` - статус
• `/help` - ця довідка"""

        await self.send_reply(
            chat_id=message.chat.id,
            text=help_text,
            reply_to_message_id=message.message_id,
            message_thread_id=thread_id
        )
    
    async def _handle_message(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Handle incoming text messages"""
        message = update.message or update.channel_post
        if not message:
            return
        
        # Update chat info
        chat = message.chat
        is_new_chat = chat.id not in self.chats
        if is_new_chat:
            self.chats[chat.id] = ChatInfo(
                chat_id=chat.id,
                title=chat.title or chat.first_name or f"Chat {chat.id}",
                type=chat.type
            )
            # Save new chat to history
            self._save_chat(self.chats[chat.id])
        
        # Check if we should monitor this chat
        if self.monitored_chat_ids and chat.id not in self.monitored_chat_ids:
            return
        
        # Get thread ID if this is a topic/reply message
        thread_id = getattr(message, 'message_thread_id', None)
        
        # CRITICAL: Check thread filter BEFORE any processing
        if chat.id in self.active_thread_ids:
            active_thread = self.active_thread_ids[chat.id]
            logger.info(f"🔍 Thread filter CHECK: chat={chat.id}, active={active_thread}, current={thread_id}")
            
            # If active thread is set and current message is NOT from that thread, SKIP IMMEDIATELY
            if active_thread is not None and thread_id != active_thread:
                logger.warning(f"⛔ BLOCKED: Message from thread {thread_id} (active thread is {active_thread})")
                return
            elif active_thread is not None:
                logger.info(f"✅ ALLOWED: Message from active thread {thread_id}")
        else:
            logger.info(f"⚠️ No thread filter for chat {chat.id}, processing ALL threads (current: {thread_id})")
        
        # First validate the ratio format if it looks like user is trying to use it
        text = message.text or ""
        
        # Detect if user is trying to use ratio format (has : and numbers)
        looks_like_ratio_format = bool(re.search(r'\d+:\d+', text))
        
        # Validate format
        validation = self.validate_ratio_format(text)
        
        # If user tried to use ratio format but it's invalid, send error
        if looks_like_ratio_format and not validation['valid']:
            error_msg = validation['error']
            help_msg = validation.get('help', '')
            
            response = f"{error_msg}\n\n{help_msg}" if help_msg else error_msg
            
            try:
                await self.send_reply(
                    chat_id=chat.id,
                    text=response,
                    reply_to_message_id=message.message_id,
                    message_thread_id=thread_id
                )
            except Exception as e:
                logger.warning(f"Failed to send validation error: {e}")
            return
        
        # Extract X.com links with ratios
        links_with_ratios = self.extract_link_with_ratios(text)
        
        # Legacy format for backward compatibility
        x_links = [item['url'] for item in links_with_ratios]
        
        # Log link detection with thread info
        if x_links:
            thread_info = f" (thread {thread_id})" if thread_id else " (main chat)"
            logger.info(f"🔗 Found {len(x_links)} links in chat {chat.id}{thread_info}")
        
        # Create message object
        sender_name = ""
        if message.from_user:
            sender_name = message.from_user.full_name or message.from_user.username or "Unknown"
        elif message.sender_chat:
            sender_name = message.sender_chat.title or "Channel"
        
        # Build ratios dict: {url: {action: ratio%}}
        link_ratios = {}
        # Build overrides dict: {url: {accounts_override, actions_list, counts}}
        link_overrides = {}
        
        for item in links_with_ratios:
            url = item['url']
            link_ratios[url] = item.get('ratios', {})
            
            # Store overrides if present (from custom format)
            if item.get('accounts_override') or item.get('actions_list') or item.get('counts'):
                link_overrides[url] = {
                    'accounts_override': item.get('accounts_override'),
                    'actions_list': item.get('actions_list', []),
                    'counts': item.get('counts', {})
                }
        
        tg_message = TelegramMessage(
            message_id=message.message_id,
            chat_id=chat.id,
            chat_title=self.chats[chat.id].title,
            sender_name=sender_name,
            text=text,
            date=message.date,
            x_links=x_links,
            thread_id=thread_id,
            link_ratios=link_ratios,
            link_overrides=link_overrides
        )
        
        # Store message
        self.messages.append(tg_message)
        if len(self.messages) > self.max_messages:
            self.messages = self.messages[-self.max_messages:]
        
        # Save to history
        self._save_message(tg_message)
        
        # Notify GUI
        if self.on_new_message:
            self.on_new_message(tg_message)
        
        # Log if has X links and send immediate acknowledgment
        if x_links:
            logger.info(f"Found {len(x_links)} X.com links in message from {sender_name}")
            # Send immediate acknowledgment with ratio info
            await self._send_link_acknowledgment(message, x_links, link_ratios)
    
    async def _handle_media(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Handle media messages (check captions for links)"""
        message = update.message or update.channel_post
        if not message:
            return
        
        # Get chat and thread info
        chat = message.chat
        thread_id = getattr(message, 'message_thread_id', None)
        
        # Check if we should monitor this chat
        if self.monitored_chat_ids and chat.id not in self.monitored_chat_ids:
            return
        
        # Check if this chat has an active thread set (from /ping)
        if chat.id in self.active_thread_ids:
            active_thread = self.active_thread_ids[chat.id]
            # If active thread is set and current message is NOT from that thread, skip
            if active_thread is not None and thread_id != active_thread:
                logger.debug(f"Skipping media from thread {thread_id}, active thread is {active_thread}")
                return
        
        # Check caption for links
        caption = message.caption or ""
        if caption:
            x_links = self.extract_x_links(caption)
            if x_links:
                # Update chat info
                is_new_chat = chat.id not in self.chats
                if is_new_chat:
                    self.chats[chat.id] = ChatInfo(
                        chat_id=chat.id,
                        title=chat.title or chat.first_name or f"Chat {chat.id}",
                        type=chat.type
                    )
                    self._save_chat(self.chats[chat.id])
                
                sender_name = ""
                if message.from_user:
                    sender_name = message.from_user.full_name or message.from_user.username or "Unknown"
                
                thread_id = getattr(message, 'message_thread_id', None)
                
                tg_message = TelegramMessage(
                    message_id=message.message_id,
                    chat_id=chat.id,
                    chat_title=self.chats[chat.id].title,
                    sender_name=sender_name,
                    text=f"[Media] {caption}",
                    date=message.date,
                    x_links=x_links,
                    thread_id=thread_id
                )
                
                self.messages.append(tg_message)
                if len(self.messages) > self.max_messages:
                    self.messages = self.messages[-self.max_messages:]
                
                # Save to history
                self._save_message(tg_message)
                
                if self.on_new_message:
                    self.on_new_message(tg_message)
                
                # Send immediate acknowledgment
                await self._send_link_acknowledgment(message, x_links)
    
    async def send_reply(self, chat_id: int, text: str, reply_to_message_id: int = None, 
                         parse_mode: str = "Markdown", message_thread_id: int = None) -> Optional[int]:
        """
        Send a reply message to a chat.
        
        Args:
            chat_id: The chat ID to send to
            text: The message text
            reply_to_message_id: Optional message ID to reply to
            parse_mode: Parse mode for formatting (Markdown/HTML)
            message_thread_id: Optional thread ID for topic-based chats
            
        Returns:
            Message ID if sent successfully, None otherwise
        """
        logger.info(f"send_reply called: chat={chat_id}, thread={message_thread_id}, is_running={self.is_running}")
        
        if not self.bot or not self.is_running:
            logger.warning(f"Cannot send reply: bot={bool(self.bot)}, is_running={self.is_running}")
            return None
        
        try:
            msg = await self.bot.send_message(
                chat_id=chat_id,
                text=text,
                reply_to_message_id=reply_to_message_id,
                parse_mode=parse_mode,
                message_thread_id=message_thread_id
            )
            logger.info(f"Sent message to chat {chat_id}, thread {message_thread_id}, got message_id={msg.message_id}")
            return msg.message_id
        except Exception as e:
            logger.error(f"Failed to send reply: {e}")
            return None
    
    async def edit_message(self, chat_id: int, message_id: int, text: str,
                           parse_mode: str = "Markdown") -> bool:
        """
        Edit an existing message.
        
        Args:
            chat_id: The chat ID
            message_id: The message ID to edit
            text: New message text
            parse_mode: Parse mode for formatting
            
        Returns:
            True if edited successfully
        """
        logger.info(f"edit_message called: chat={chat_id}, msg_id={message_id}, is_running={self.is_running}, bot={bool(self.bot)}")
        
        if not self.bot or not self.is_running:
            logger.warning(f"Cannot edit message: bot={bool(self.bot)}, is_running={self.is_running}")
            return False
        
        try:
            await self.bot.edit_message_text(
                chat_id=chat_id,
                message_id=message_id,
                text=text,
                parse_mode=parse_mode
            )
            logger.info(f"Successfully edited message {message_id}")
            return True
        except Exception as e:
            # Ignore "message is not modified" error
            if "message is not modified" not in str(e).lower():
                logger.error(f"Failed to edit message: {e}")
            else:
                logger.debug(f"Message {message_id} not modified (same content)")
            return False
    
    def send_reply_sync(self, chat_id: int, text: str, reply_to_message_id: int = None) -> bool:
        """
        Synchronous wrapper for send_reply.
        Creates a new event loop if needed.
        """
        try:
            loop = asyncio.get_event_loop()
            if loop.is_running():
                # Schedule in running loop
                asyncio.ensure_future(
                    self.send_reply(chat_id, text, reply_to_message_id)
                )
                return True
            else:
                return loop.run_until_complete(
                    self.send_reply(chat_id, text, reply_to_message_id)
                )
        except RuntimeError:
            # No event loop
            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)
            try:
                return loop.run_until_complete(
                    self.send_reply(chat_id, text, reply_to_message_id)
                )
            finally:
                loop.close()
    
    async def _send_link_acknowledgment(self, message, x_links: List[str], link_ratios: Dict = None) -> None:
        """Send acknowledgment when X.com link is detected (only if NOT monitored)"""
        
        chat_id = message.chat.id
        thread_id = getattr(message, 'message_thread_id', None)
        text = message.text or ""
        
        try:
            # Wait a bit for GUI to check and potentially create execution
            await asyncio.sleep(1.5)
            
            # Check if chat has active monitor settings using async HTTP
            has_active_monitor = None  # None = unknown (request failed)
            
            try:
                timeout = aiohttp.ClientTimeout(total=10)
                async with aiohttp.ClientSession(timeout=timeout) as session:
                    async with session.get(f"{self.api_url}/api/chat-monitor/{chat_id}") as resp:
                        if resp.status == 200:
                            data = await resp.json()
                            if data and isinstance(data, dict) and data.get("chat_id"):
                                has_active_monitor = data.get("enabled", False)
                            else:
                                has_active_monitor = False
            except asyncio.TimeoutError:
                logger.warning(f"Timeout checking monitor settings for chat {chat_id}")
            except Exception as e:
                logger.warning(f"Failed to check monitor settings: {e}")
            
            # If request failed (None), assume monitoring is active and don't send message
            # This prevents false "not configured" messages when server is busy
            if has_active_monitor is None:
                logger.info(f"Could not check monitor settings for chat {chat_id}, assuming active")
                return
            
            # If chat has active monitoring, GUI will send its own message with progress
            if has_active_monitor:
                logger.info(f"Link in monitored chat {chat_id}, GUI will handle response")
                return
            
            # Not monitored - send "not configured" message with ratio info if present
            links_count = len(x_links)
            links_text = x_links[0][:50] + "..." if len(x_links[0]) > 50 else x_links[0]
            if links_count > 1:
                links_text += f" (+{links_count - 1} more)"
            
            msg = f"🔗 *X.com посилання виявлено!*\n\n📎 `{links_text}`\n\n"
            
            # Add ratio info if custom ratios were specified
            if link_ratios:
                for url, ratios in link_ratios.items():
                    if ratios:
                        msg += "📊 *Налаштування накрутки:*\n"
                        if 'like' in ratios:
                            msg += f"  ❤️ Лайки: {ratios['like']}%\n"
                        if 'view' in ratios:
                            msg += f"  👁 Перегляди: {ratios['view']}%\n"
                        if 'retweet' in ratios:
                            msg += f"  🔄 Ретвіти: {ratios['retweet']}%\n"
                        if 'comment' in ratios:
                            msg += f"  💬 Коменти: {ratios['comment']}%\n"
                        msg += "\n"
                        break  # Show only first URL ratios
            
            msg += "ℹ️ Авто-виконання не налаштовано для цього чату.\n"
            msg += "Налаштуйте моніторинг в GUI → Telegram → ⚙️ Monitor"
            
            await self.send_reply(chat_id, msg, message.message_id, message_thread_id=thread_id)
            
        except Exception as e:
            logger.warning(f"Failed to send link acknowledgment: {e}")
    
    def get_messages_with_links(self, chat_id: Optional[int] = None) -> List[TelegramMessage]:
        """Get messages that contain X.com links"""
        messages = [m for m in self.messages if m.x_links]
        if chat_id is not None:
            messages = [m for m in messages if m.chat_id == chat_id]
        return messages
    
    def get_all_links(self, chat_id: Optional[int] = None) -> List[str]:
        """Get all unique X.com links from messages"""
        all_links = []
        for message in self.messages:
            if chat_id is not None and message.chat_id != chat_id:
                continue
            all_links.extend(message.x_links)
        
        # Remove duplicates
        seen = set()
        unique_links = []
        for link in all_links:
            if link not in seen:
                seen.add(link)
                unique_links.append(link)
        
        return unique_links
    
    def set_monitored_chats(self, chat_ids: List[int]):
        """Set which chats to monitor (empty = all)"""
        self.monitored_chat_ids = chat_ids
    
    def get_chats(self) -> List[ChatInfo]:
        """Get list of known chats"""
        return list(self.chats.values())
    
    async def send_message(self, chat_id: int, text: str) -> bool:
        """Send a message to a chat"""
        try:
            if not self.bot:
                return False
            await self.bot.send_message(chat_id=chat_id, text=text)
            return True
        except Exception as e:
            logger.error(f"Failed to send message: {e}")
            return False


# Global instance
_bot_manager: Optional[TelegramBotManager] = None


def get_bot_manager() -> TelegramBotManager:
    """Get or create the global bot manager instance"""
    global _bot_manager
    if _bot_manager is None:
        _bot_manager = TelegramBotManager()
    return _bot_manager


async def start_bot(bot_token: str) -> bool:
    """Start the Telegram bot"""
    manager = get_bot_manager()
    return await manager.start(bot_token)


async def stop_bot():
    """Stop the Telegram bot"""
    manager = get_bot_manager()
    await manager.stop()
