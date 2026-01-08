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
            "link_ratios": self.link_ratios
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
    
    def extract_link_with_ratios(self, text: str) -> List[Dict[str, Any]]:
        """
        Extract X.com links with optional ratio prefixes.
        Format: likes:views:retweets:comments URL
        Example: 20:80:0:0 https://x.com/user/status/123
        
        Returns: List of dicts with 'url' and 'ratios' keys
        """
        if not text:
            return []
        
        results = []
        
        # Pattern for ratios + URL: "number:number:number:number URL"
        ratio_pattern = r'(\d+):(\d+):(\d+):(\d+)\s*(https?://(?:twitter\.com|x\.com)/\S+)'
        
        # Find all ratio + URL combinations
        ratio_matches = re.findall(ratio_pattern, text, re.IGNORECASE)
        processed_urls = set()
        
        for match in ratio_matches:
            like_ratio = int(match[0])
            view_ratio = int(match[1])
            retweet_ratio = int(match[2])
            comment_ratio = int(match[3])
            url = match[4]
            
            # Clean URL (remove trailing punctuation)
            url = re.sub(r'[.,!?;]+$', '', url)
            
            ratios = {}
            if view_ratio > 0:
                ratios['view'] = view_ratio
            if like_ratio > 0:
                ratios['like'] = like_ratio
            if retweet_ratio > 0:
                ratios['retweet'] = retweet_ratio
            if comment_ratio > 0:
                ratios['comment'] = comment_ratio
            
            results.append({
                'url': url,
                'ratios': ratios
            })
            processed_urls.add(url)
            
            logger.info(f"📊 Parsed ratios for {url}: like={like_ratio}%, view={view_ratio}%, retweet={retweet_ratio}%, comment={comment_ratio}%")
        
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
        await update.message.reply_text(
            "👋 Привіт! Я бот для моніторингу X.com посилань.\n\n"
            "📌 Додайте мене в групу або канал, щоб я міг відстежувати посилання.\n\n"
            "Команди:\n"
            "/ping - Встановити активну гілку для парсингу\n"
            "/status - Перевірити поточні налаштування\n"
            "/reset - Скинути фільтр гілки\n"
            "/chats - Список чатів де я є\n"
            "/help - Допомога"
        )
    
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
        
        await message.reply_text(response, parse_mode="Markdown")
    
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
        
        # Check if this chat has an active thread set (from /ping)
        if chat.id in self.active_thread_ids:
            active_thread = self.active_thread_ids[chat.id]
            # If active thread is set and current message is NOT from that thread, skip
            if active_thread is not None and thread_id != active_thread:
                logger.info(f"⏭ Skipping message from thread {thread_id} (not active thread {active_thread})")
                return
            elif active_thread is not None:
                logger.info(f"✓ Message from active thread {thread_id}")
        
        # Extract X.com links with ratios
        text = message.text or ""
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
        
        # Build ratios dict: {url: {action: ratio}}
        link_ratios = {}
        for item in links_with_ratios:
            link_ratios[item['url']] = item['ratios']
        
        tg_message = TelegramMessage(
            message_id=message.message_id,
            chat_id=chat.id,
            chat_title=self.chats[chat.id].title,
            sender_name=sender_name,
            text=text,
            date=message.date,
            x_links=x_links,
            thread_id=thread_id,
            link_ratios=link_ratios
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
            # Send immediate acknowledgment
            await self._send_link_acknowledgment(message, x_links)
    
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
                         parse_mode: str = "Markdown") -> Optional[int]:
        """
        Send a reply message to a chat.
        
        Args:
            chat_id: The chat ID to send to
            text: The message text
            reply_to_message_id: Optional message ID to reply to
            parse_mode: Parse mode for formatting (Markdown/HTML)
            
        Returns:
            Message ID if sent successfully, None otherwise
        """
        logger.info(f"send_reply called: chat={chat_id}, is_running={self.is_running}")
        
        if not self.bot or not self.is_running:
            logger.warning(f"Cannot send reply: bot={bool(self.bot)}, is_running={self.is_running}")
            return None
        
        try:
            msg = await self.bot.send_message(
                chat_id=chat_id,
                text=text,
                reply_to_message_id=reply_to_message_id,
                parse_mode=parse_mode
            )
            logger.info(f"Sent message to chat {chat_id}, got message_id={msg.message_id}")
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
    
    async def _send_link_acknowledgment(self, message, x_links: List[str]) -> None:
        """Send acknowledgment when X.com link is detected (only if NOT monitored)"""
        
        chat_id = message.chat.id
        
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
            
            # Not monitored - send "not configured" message
            links_count = len(x_links)
            links_text = x_links[0][:50] + "..." if len(x_links[0]) > 50 else x_links[0]
            if links_count > 1:
                links_text += f" (+{links_count - 1} more)"
            
            msg = f"🔗 *X.com посилання виявлено!*\n\n📎 `{links_text}`\n\n"
            msg += "ℹ️ Авто-виконання не налаштовано для цього чату.\n"
            msg += "Налаштуйте моніторинг в GUI → Telegram → ⚙️ Monitor"
            
            await self.send_reply(chat_id, msg, message.message_id)
            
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
