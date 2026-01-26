import asyncio
import logging
import threading
import uuid
import hashlib
import json
import os
from datetime import datetime, date
from pathlib import Path
from collections import deque
from contextlib import asynccontextmanager, suppress
from typing import Dict, Deque, List, Optional, Any

import requests
import aiohttp
import concurrent.futures
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from dotenv import load_dotenv

from adspower import AdsPowerClient

# Load environment variables
load_dotenv()

try:
    import tkinter as tk
    from tkinter import ttk, messagebox, scrolledtext
except Exception:
    tk = None  # headless environments

app = FastAPI()

# Configure logging to avoid duplicate messages
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    handlers=[logging.StreamHandler()]
)
# Disable propagation for specific loggers to prevent duplicates
for log_name in ["manager", "adspower", "telegram_bot"]:
    log = logging.getLogger(log_name)
    log.propagate = False
    if not log.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(logging.Formatter('%(asctime)s - %(name)s - %(levelname)s - %(message)s'))
        log.addHandler(handler)
        log.setLevel(logging.INFO)

logger = logging.getLogger("manager")

# AdsPower client
adspower_url = os.getenv("ADSPOWER_API_URL", "http://local.adspower.net:50325")
adspower_key = os.getenv("ADSPOWER_API_KEY", "")
# AdsPower local API works without key
ads_client = AdsPowerClient(adspower_url, adspower_key)

# Optional Chrome extension path to auto-load on start (unpacked)
extension_path = os.getenv("EXTENSION_PATH")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"]
    ,
    allow_headers=["*"]
)

# Models
class Account(BaseModel):
    account_hash: str
    nickname: Optional[str] = None
    status: str = "active"
    adspower_profile_id: Optional[str] = None  # AdsPower user_id
    profile_number: Optional[int] = None  # Profile serial number (1, 2, 3...)
    # Execution tracking
    last_used: Optional[str] = None  # ISO timestamp
    today_uses: int = 0  # Number of uses today
    total_uses: int = 0  # Total uses all time
    executed_links: List[str] = []  # Links this account has already processed (last 100)


class ExecutionSettings(BaseModel):
    """Global settings for task execution"""
    max_daily_uses_per_account: int = 15  # Max times an account can be used per day
    max_concurrent_browsers: int = 5  # Max browsers open at once (optimized for performance)
    delay_between_accounts_min: int = 3  # Seconds between account switches (reduced for speed)
    delay_between_accounts_max: int = 10
    delay_between_actions_min: int = 1  # Seconds between actions in same browser (reduced)
    delay_between_actions_max: int = 3
    close_browser_after_action: bool = True  # Close browser after each action
    one_account_one_link: bool = True  # Each account can only process a link once


class LinkExecution(BaseModel):
    """Tracks execution of actions on a specific link"""
    id: str
    link: str
    actions: List[str]  # ["view", "like", "follow", etc]
    action_ratios: Dict[str, int] = {}  # {"view": 100, "like": 50} = 100% view, 50% like
    source: str = "manual"  # "manual" | "telegram" | "preset"
    source_chat_id: Optional[int] = None
    source_message: Optional[str] = None
    preset_id: Optional[str] = None
    
    # Execution settings
    accounts_count: int = 5
    accounts_mode: str = "random"  # "random" | "sequential" | "all"
    delay_min: int = 5
    delay_max: int = 30
    
    # Status
    status: str = "pending"  # "pending" | "running" | "completed" | "failed"
    created_at: str = ""
    started_at: Optional[str] = None
    completed_at: Optional[str] = None
    
    # Results per account
    executed_accounts: List[str] = []  # account_hashes that completed
    failed_accounts: List[str] = []  # account_hashes that failed
    current_account: Optional[str] = None  # Currently processing account
    logs: List[str] = []
    error: Optional[str] = None
    
    # Telegram progress tracking
    progress_message_id: Optional[int] = None  # Message ID for progress updates (edit this message)


class ChatMonitorSettings(BaseModel):
    """Settings for auto-monitoring a Telegram chat"""
    chat_id: int
    chat_title: str = ""
    chat_type: str = "group"  # "group" | "channel" | "supergroup"
    
    # Monitoring settings
    enabled: bool = True
    
    # Actions to perform on X.com links with ratios (0-100%)
    actions: List[str] = ["like"]  # ["view", "like", "retweet", "follow"]
    action_ratios: Dict[str, int] = {"view": 100, "like": 100}  # % of accounts that do each action
    
    # How many accounts to use
    accounts_count: int = 5
    accounts_mode: str = "random"  # "random" | "sequential" | "all"
    
    # Delays
    delay_min: int = 5
    delay_max: int = 30
    
    # Filters
    filter_keywords: List[str] = []  # Only process if message contains these words
    filter_exclude: List[str] = []  # Skip if message contains these words
    filter_thread_ids: List[int] = []  # Only specific thread IDs (0 = main chat)
    filter_from_users: List[str] = []  # Only from specific users (usernames)
    
    # Limits
    max_links_per_hour: int = 10
    max_links_per_day: int = 50
    
    # Stats
    links_processed_today: int = 0
    links_processed_total: int = 0
    last_link_at: Optional[str] = None
    last_reset_date: Optional[str] = None
    error: Optional[str] = None


class TaskAction(BaseModel):
    type: str  # VIEW | LIKE | COMMENT
    count: int
    wait: Optional[List[int]] = None  # [min, max]
    selector: Optional[str] = None


class Task(BaseModel):
    id: str
    url: str
    actions: List[TaskAction]
    batch_size: int = 5
    status: str = "pending"
    assigned_accounts: Optional[List[str]] = None  # specific account_hashes or None for all


class Execution(BaseModel):
    id: str
    task_id: str
    action_type: str
    account_hash: Optional[str] = None
    status: str = "queued"  # queued | running | success | failed
    logs: List[str] = []
    error: Optional[str] = None


class CreateAccountRequest(BaseModel):
    account_hash: str
    nickname: Optional[str] = None
    adspower_profile_id: Optional[str] = None
    profile_number: Optional[int] = None
    status: Optional[str] = None  # "active" or "disabled"


class CreateTaskRequest(BaseModel):
    url: str
    actions: List[TaskAction]
    batch_size: Optional[int] = 5
    assigned_accounts: Optional[List[str]] = None  # specific account_hashes


# State
DATA_FILE = Path(__file__).parent / "data.json"


class State:
    def __init__(self) -> None:
        self.accounts: Dict[str, Account] = {}
        self.tasks: Dict[str, Task] = {}
        self.executions: Dict[str, Execution] = {}
        self.exec_queue: Deque[str] = deque()
        self.agent_connections: Dict[str, WebSocket] = {}
        self.round_robin: Deque[str] = deque()
        self.lock = asyncio.Lock()
        self.log_clients: List[WebSocket] = []  # For sync progress updates
        
        # New execution system
        self.link_executions: Dict[str, LinkExecution] = {}
        self.execution_settings: ExecutionSettings = ExecutionSettings()
        self.execution_queue: Deque[str] = deque()  # Queue of link_execution IDs
        
        # Telegram data persistence
        self.telegram_messages: List[Dict] = []
        self.telegram_chats: Dict[int, Dict] = {}
        
        # Chat monitoring settings (auto-execute on new X.com links)
        self.chat_monitor_settings: Dict[int, ChatMonitorSettings] = {}
        
        # Async save optimization: debounce saves to prevent UI blocking
        self._save_pending = False
        self._save_lock = threading.Lock()
        self._save_executor = concurrent.futures.ThreadPoolExecutor(max_workers=1, thread_name_prefix="state_save")
        self._last_save_time = 0
        self._save_debounce_ms = 500  # Min time between saves (ms)
        
        self._load()

    def _load(self) -> None:
        if not DATA_FILE.exists():
            return
        try:
            data = json.loads(DATA_FILE.read_text(encoding="utf-8"))
            for h, acc in data.get("accounts", {}).items():
                self.accounts[h] = Account(**acc)
            for tid, t in data.get("tasks", {}).items():
                self.tasks[tid] = Task(**t)
            for eid, ex in data.get("executions", {}).items():
                self.executions[eid] = Execution(**ex)
            # rebuild queue from queued executions
            for eid, ex in self.executions.items():
                if ex.status == "queued":
                    self.exec_queue.append(eid)
            
            # Load new execution system data
            for lid, le in data.get("link_executions", {}).items():
                self.link_executions[lid] = LinkExecution(**le)
            # Rebuild queue from pending/running link executions
            for lid, le in self.link_executions.items():
                if le.status in ("pending", "running"):
                    self.execution_queue.append(lid)
            
            # Load execution settings
            if data.get("execution_settings"):
                self.execution_settings = ExecutionSettings(**data.get("execution_settings"))
            
            # Load Telegram history
            self.telegram_messages = data.get("telegram_messages", [])
            self.telegram_chats = {int(k): v for k, v in data.get("telegram_chats", {}).items()}
            
            # Load chat monitor settings
            for chat_id, settings in data.get("chat_monitor_settings", {}).items():
                self.chat_monitor_settings[int(chat_id)] = ChatMonitorSettings(**settings)
            
        except Exception as e:
            print(f"Failed to load state: {e}")

    def _save(self, force: bool = False) -> None:
        """Schedule save with debounce - prevents UI blocking from frequent saves"""
        import time
        current_time = time.time() * 1000
        
        with self._save_lock:
            # Check if we should debounce
            if not force and (current_time - self._last_save_time) < self._save_debounce_ms:
                if not self._save_pending:
                    self._save_pending = True
                    # Schedule delayed save
                    threading.Timer(self._save_debounce_ms / 1000, self._do_save_async).start()
                return
            
            self._save_pending = False
            self._last_save_time = current_time
        
        # Execute save in background thread to not block UI
        self._save_executor.submit(self._do_save_sync)
    
    def _do_save_async(self) -> None:
        """Called after debounce timer - execute actual save"""
        with self._save_lock:
            self._save_pending = False
        self._save_executor.submit(self._do_save_sync)
    
    def _do_save_sync(self) -> None:
        """Actual sync save - runs in background thread"""
        try:
            data = {
                "accounts": {h: acc.model_dump() for h, acc in self.accounts.items()},
                "tasks": {tid: t.model_dump() for tid, t in self.tasks.items()},
                "executions": {eid: ex.model_dump() for eid, ex in self.executions.items()},
                "link_executions": {lid: le.model_dump() for lid, le in self.link_executions.items()},
                "execution_settings": self.execution_settings.model_dump(),
                "telegram_messages": self.telegram_messages[-1000:],  # Keep last 1000 messages
                "telegram_chats": {str(k): v for k, v in self.telegram_chats.items()},
                "chat_monitor_settings": {str(k): v.model_dump() for k, v in self.chat_monitor_settings.items()},
                "presets": {},  # Will be saved by presets code
            }
            # Preserve existing presets
            if DATA_FILE.exists():
                try:
                    existing = json.loads(DATA_FILE.read_text(encoding="utf-8"))
                    data["presets"] = existing.get("presets", {})
                except:
                    pass
            DATA_FILE.write_text(json.dumps(data, indent=2, default=str), encoding="utf-8")
        except Exception as e:
            logger.error(f"Failed to save state: {e}")

    def log_execution(self, execution_id: str, message: str) -> None:
        exe = self.executions.get(execution_id)
        if not exe:
            return
        exe.logs = exe.logs + [message]


state = State()

# Global GUI app reference for logging
_gui_app = None

# Active browsers tracker
active_browsers: Dict[str, str] = {}  # account_hash -> adspower_profile_id


# Helpers
def compute_hash(nickname: str) -> str:
    normalized = nickname.strip().lower()
    return hashlib.sha256(normalized.encode('utf-8')).hexdigest()


def get_today_date() -> str:
    """Get today's date as ISO string (for daily limit tracking)"""
    from datetime import date
    return date.today().isoformat()


def get_available_accounts(link: str, count: int, mode: str = "random") -> List[Account]:
    """
    Get available accounts for executing actions on a link.
    Filters out:
    - Disabled/banned accounts
    - Accounts that already processed this link (if one_account_one_link)
    - Accounts over daily limit
    """
    settings = state.execution_settings
    today = get_today_date()
    
    available = []
    skipped_reasons = {"no_profile": 0, "disabled": 0, "already_done": 0, "daily_limit": 0}
    
    for acc in state.accounts.values():
        # Skip disabled/banned
        if acc.status not in ("active",):
            skipped_reasons["disabled"] += 1
            continue
        
        # Skip if no AdsPower profile
        if not acc.adspower_profile_id:
            skipped_reasons["no_profile"] += 1
            continue
        
        # Check one_account_one_link
        if settings.one_account_one_link and link in acc.executed_links:
            skipped_reasons["already_done"] += 1
            continue
        
        # Check daily limit
        if acc.last_used and acc.last_used.startswith(today):
            if acc.today_uses >= settings.max_daily_uses_per_account:
                skipped_reasons["daily_limit"] += 1
                continue
        else:
            # Reset daily counter if new day
            acc.today_uses = 0
        
        available.append(acc)
    
    if not available:
        logger.warning(f"No available accounts! Skipped: {skipped_reasons}")
        return []
    
    logger.info(f"Available accounts: {len(available)}, skipped: {skipped_reasons}")
    
    # Apply selection mode
    if mode == "all":
        return available[:count] if count else available
    elif mode == "sequential":
        return available[:count]
    else:  # random
        import random
        return random.sample(available, min(count, len(available)))


async def execute_link_actions(execution_id: str) -> None:
    """
    Execute actions on a link using AdsPower profiles.
    This runs in the background and updates state as it progresses.
    """
    import time
    import random
    from datetime import datetime
    
    async with state.lock:
        execution = state.link_executions.get(execution_id)
        if not execution:
            return
        
        execution.status = "running"
        if not execution.started_at:
            execution.started_at = datetime.now().isoformat()
        execution.logs.append(f"Started execution for {execution.link}")
        state._save()
    
    # Check if this is a resume (already has some executed/failed accounts)
    is_resume = len(execution.executed_accounts) > 0 or len(execution.failed_accounts) > 0
    already_processed = set(execution.executed_accounts + execution.failed_accounts)
    
    if is_resume:
        await broadcast_log(f"🔄 Resuming execution: {execution.link} ({len(already_processed)} already processed)")
    else:
        await broadcast_log(f"🚀 Starting execution: {execution.link}")
    
    try:
        # Get available accounts
        accounts = get_available_accounts(
            execution.link, 
            execution.accounts_count, 
            execution.accounts_mode
        )
        
        # Filter out already processed accounts (for resume)
        if already_processed:
            accounts = [acc for acc in accounts if acc.account_hash not in already_processed]
            # Also need to get more accounts to fill the gap
            if len(accounts) < (execution.accounts_count - len(already_processed)):
                # Try to get additional accounts
                extra = get_available_accounts(
                    execution.link,
                    execution.accounts_count * 2,  # Get more to filter
                    execution.accounts_mode
                )
                extra = [acc for acc in extra if acc.account_hash not in already_processed and acc not in accounts]
                accounts.extend(extra[:execution.accounts_count - len(already_processed) - len(accounts)])
        
        if not accounts and not already_processed:
            async with state.lock:
                execution.status = "failed"
                execution.error = "No available accounts"
                execution.completed_at = datetime.now().isoformat()
                state._save()
            await broadcast_log(f"❌ No available accounts for {execution.link}")
            return
        
        total_accounts = len(accounts) + len(already_processed)
        await broadcast_log(f"📋 Found {len(accounts)} accounts for execution (total: {total_accounts})")
        
        settings = state.execution_settings
        today = get_today_date()
        
        # Start from where we left off
        start_idx = len(already_processed)

        # Pre-calculate deterministic action assignments for each account
        # Instead of random chance, we calculate exactly how many accounts do each action
        action_counts = {}  # action -> number of accounts that should do this action
        action_ratios = execution.action_ratios or {}

        for action in execution.actions:
            action_lower = action.lower()
            ratio = action_ratios.get(action_lower, 100)  # Default 100%
            # Calculate how many accounts should do this action (deterministic)
            action_counts[action_lower] = int(total_accounts * ratio / 100)
            logger.info(f"Action {action_lower}: {action_counts[action_lower]}/{total_accounts} accounts (ratio {ratio}%)")

        for idx, acc in enumerate(accounts, start_idx + 1):
            if not ads_client:
                await broadcast_log("❌ AdsPower not configured")
                break
            
            async with state.lock:
                execution.current_account = acc.account_hash
                execution.logs.append(f"Processing account {idx}/{total_accounts}: {acc.nickname}")
                state._save()
            
            await broadcast_log(f"▶ [{idx}/{total_accounts}] {acc.nickname} ({acc.adspower_profile_id})")
            
            # Send progress update to Telegram at the START of each account
            if execution.source == "telegram" and execution.source_chat_id:
                async with state.lock:
                    current_exec = state.link_executions.get(execution_id)
                if current_exec:
                    # Pass idx-1 as current because this account is not done yet
                    await send_telegram_progress(current_exec, idx - 1, total_accounts)
            
            # Check concurrent browser limit
            while len(active_browsers) >= settings.max_concurrent_browsers:
                await asyncio.sleep(2)
                await broadcast_log(f"⏳ Waiting for browser slot ({len(active_browsers)}/{settings.max_concurrent_browsers})")
            
            try:
                # Start browser
                await broadcast_log(f"  🌐 Opening browser...")
                
                start_result = None
                if extension_path:
                    try:
                        paths = [p.strip() for p in extension_path.replace(',', ';').split(';') if p.strip() and os.path.isdir(p.strip())]
                        if paths:
                            ext_arg = ",".join(paths)
                            launch_args = [f"--load-extension={ext_arg}"]
                            start_result = ads_client.start_profile_v2(acc.adspower_profile_id, launch_args=launch_args, open_tabs=1, visible=True)
                    except:
                        pass
                
                if not start_result:
                    start_result = ads_client.start_profile(acc.adspower_profile_id, open_tabs=1, visible=True)
                
                if not start_result:
                    await broadcast_log(f"  ❌ Failed to start browser")
                    async with state.lock:
                        execution.failed_accounts.append(acc.account_hash)
                        state._save()
                    continue
                
                active_browsers[acc.account_hash] = acc.adspower_profile_id
                
                # Wait for browser to be ready
                await asyncio.sleep(3)
                
                # Open the link
                await broadcast_log(f"  📂 Opening link: {execution.link}")
                
                # Use Selenium to navigate and perform actions
                # AdsPower returns: {"ws": {"puppeteer": "...", "selenium": "127.0.0.1:port"}, "webdriver": "path"}
                logger.info(f"AdsPower start_result: {start_result}")
                debug_port = start_result.get("debug_port") if isinstance(start_result, dict) else None
                ws_data = start_result.get("ws", {}) if isinstance(start_result, dict) else {}
                selenium_address = ws_data.get("selenium") if isinstance(ws_data, dict) else None
                webdriver_path = start_result.get("webdriver") if isinstance(start_result, dict) else None
                
                logger.info(f"selenium_address: {selenium_address}, webdriver_path: {webdriver_path}")
                
                # Fallback to debug_port if no selenium address
                if not selenium_address and debug_port:
                    selenium_address = f"127.0.0.1:{debug_port}"
                
                if selenium_address:
                    from selenium import webdriver
                    from selenium.webdriver.chrome.options import Options
                    from selenium.webdriver.common.by import By
                    from selenium.webdriver.support.ui import WebDriverWait
                    from selenium.webdriver.support import expected_conditions as EC
                    from selenium.webdriver.remote.webdriver import WebDriver as RemoteWebDriver
                    
                    try:
                        # Clean up the address - remove any protocol prefix
                        clean_address = selenium_address.replace("http://", "").replace("https://", "").replace("ws://", "")
                        await broadcast_log(f"  🔗 Connecting to browser at {clean_address}")
                        
                        # Use Remote WebDriver to connect to existing browser
                        # AdsPower provides ChromeDriver endpoint, not direct CDP
                        options = Options()
                        options.add_experimental_option("debuggerAddress", clean_address)
                        
                        # Try using service with the AdsPower's chromedriver
                        if webdriver_path:
                            from selenium.webdriver.chrome.service import Service
                            service = Service(executable_path=webdriver_path)
                            driver = webdriver.Chrome(service=service, options=options)
                        else:
                            # Fallback - let Selenium find chromedriver
                            driver = webdriver.Chrome(options=options)
                        
                        # Navigate to link
                        driver.get(execution.link)
                        # Wait for page to load properly
                        await asyncio.sleep(5)
                        
                        # Additional wait for Twitter to fully load
                        try:
                            WebDriverWait(driver, 10).until(
                                EC.presence_of_element_located((By.CSS_SELECTOR, '[data-testid="tweet"]'))
                            )
                        except:
                            await asyncio.sleep(3)  # Extra wait if tweet not found immediately
                        
                        # Perform actions based on DETERMINISTIC distribution
                        # action_counts was pre-calculated: {action: count_of_accounts}
                        # idx is the current account number (1-indexed)
                        # If idx <= action_counts[action], this account does the action

                        for action in execution.actions:
                            action_lower = action.lower()

                            # Deterministic check: only first N accounts do this action
                            accounts_for_action = action_counts.get(action_lower, total_accounts)
                            if idx > accounts_for_action:
                                await broadcast_log(f"  ⏭ Skipping {action} (account {idx} > {accounts_for_action})")
                                continue
                            
                            try:
                                if action_lower == "view":
                                    view_time = random.randint(settings.delay_between_actions_min, settings.delay_between_actions_max)
                                    await broadcast_log(f"  👁 Viewing for {view_time}s...")
                                    await asyncio.sleep(view_time)
                                    await broadcast_log(f"  ✅ View completed (page was open for {view_time}s)")
                                    
                                elif action_lower == "like":
                                    await broadcast_log(f"  ❤️ Liking...")
                                    max_retries = 3
                                    for attempt in range(max_retries):
                                        try:
                                            like_btn = WebDriverWait(driver, 8).until(
                                                EC.element_to_be_clickable((By.CSS_SELECTOR, '[data-testid="like"]'))
                                            )
                                            like_btn.click()
                                            await asyncio.sleep(1)
                                            break  # Success
                                        except Exception as e:
                                            if attempt < max_retries - 1:
                                                await broadcast_log(f"    ⏳ Retry {attempt + 1}/{max_retries}...")
                                                await asyncio.sleep(2)  # Wait for page to load
                                                driver.refresh()
                                                await asyncio.sleep(3)
                                            else:
                                                await broadcast_log(f"    ⚠ Like failed after {max_retries} attempts: {e}")
                                    
                                elif action_lower == "retweet":
                                    await broadcast_log(f"  🔄 Retweeting...")
                                    max_retries = 3
                                    for attempt in range(max_retries):
                                        try:
                                            rt_btn = WebDriverWait(driver, 8).until(
                                                EC.element_to_be_clickable((By.CSS_SELECTOR, '[data-testid="retweet"]'))
                                            )
                                            rt_btn.click()
                                            await asyncio.sleep(0.5)
                                            # Confirm retweet
                                            confirm = WebDriverWait(driver, 5).until(
                                                EC.element_to_be_clickable((By.CSS_SELECTOR, '[data-testid="retweetConfirm"]'))
                                            )
                                            confirm.click()
                                            await asyncio.sleep(1)
                                            break  # Success
                                        except Exception as e:
                                            if attempt < max_retries - 1:
                                                await broadcast_log(f"    ⏳ Retry {attempt + 1}/{max_retries}...")
                                                await asyncio.sleep(2)
                                                driver.refresh()
                                                await asyncio.sleep(3)
                                            else:
                                                await broadcast_log(f"    ⚠ Retweet failed after {max_retries} attempts: {e}")
                                    
                                elif action_lower == "follow":
                                    await broadcast_log(f"  ➕ Following...")
                                    max_retries = 3
                                    for attempt in range(max_retries):
                                        try:
                                            # Find follow button - multiple possible selectors
                                            follow_btn = None
                                            for selector in ['[data-testid*="follow"]', '[role="button"][data-testid*="follow"]']:
                                                try:
                                                    follow_btn = WebDriverWait(driver, 5).until(
                                                        EC.element_to_be_clickable((By.CSS_SELECTOR, selector))
                                                    )
                                                    break
                                                except:
                                                    continue
                                            if follow_btn:
                                                follow_btn.click()
                                                await asyncio.sleep(1)
                                                break  # Success
                                            else:
                                                raise Exception("Follow button not found")
                                        except Exception as e:
                                            if attempt < max_retries - 1:
                                                await broadcast_log(f"    ⏳ Retry {attempt + 1}/{max_retries}...")
                                                await asyncio.sleep(2)
                                                driver.refresh()
                                                await asyncio.sleep(3)
                                            else:
                                                await broadcast_log(f"    ⚠ Follow failed after {max_retries} attempts: {e}")
                                
                                await asyncio.sleep(random.randint(settings.delay_between_actions_min, settings.delay_between_actions_max))
                                
                            except Exception as e:
                                await broadcast_log(f"    ❌ Action {action} error: {e}")
                        
                        driver.quit()
                        
                    except Exception as e:
                        await broadcast_log(f"  ❌ Selenium error: {e}")
                else:
                    await broadcast_log(f"  ⚠ No selenium address found, waiting for plugin...")
                    # Wait for plugin to connect and do actions
                    await asyncio.sleep(10)
                
                # Update account stats
                async with state.lock:
                    acc.last_used = datetime.now().isoformat()
                    acc.today_uses += 1
                    acc.total_uses += 1
                    # Track executed link
                    if execution.link not in acc.executed_links:
                        acc.executed_links.append(execution.link)
                        # Keep only last 100 links
                        if len(acc.executed_links) > 100:
                            acc.executed_links = acc.executed_links[-100:]
                    
                    execution.executed_accounts.append(acc.account_hash)
                    state._save()
                
                await broadcast_log(f"  ✅ Completed")
                
            except Exception as e:
                await broadcast_log(f"  ❌ Error: {e}")
                async with state.lock:
                    execution.failed_accounts.append(acc.account_hash)
                    state._save()
            
            finally:
                # Close browser if setting enabled
                if settings.close_browser_after_action:
                    try:
                        if acc.adspower_profile_id:
                            ads_client.stop_profile(acc.adspower_profile_id)
                        active_browsers.pop(acc.account_hash, None)
                        await broadcast_log(f"  ◀ Browser closed")
                    except:
                        pass
                
                # Send progress update AFTER each account completes
                if execution.source == "telegram" and execution.source_chat_id:
                    async with state.lock:
                        current_exec = state.link_executions.get(execution_id)
                    if current_exec:
                        await send_telegram_progress(current_exec, idx, total_accounts)
                
                # Delay between accounts (not after last one)
                if idx < total_accounts:
                    delay = random.randint(settings.delay_between_accounts_min, settings.delay_between_accounts_max)
                    await broadcast_log(f"  ⏳ Waiting {delay}s before next account...")
                    await asyncio.sleep(delay)
        
        # Mark as completed
        async with state.lock:
            execution.status = "completed"
            execution.current_account = None
            execution.completed_at = datetime.now().isoformat()
            execution.logs.append(f"Completed: {len(execution.executed_accounts)} success, {len(execution.failed_accounts)} failed")
            state._save()
        
        await broadcast_log(f"✅ Execution completed: {len(execution.executed_accounts)} success, {len(execution.failed_accounts)} failed")
        
        # Send completion message to Telegram if source was telegram
        # Re-fetch to get updated progress_message_id
        if execution.source == "telegram" and execution.source_chat_id:
            async with state.lock:
                current_exec = state.link_executions.get(execution_id)
            if current_exec:
                await send_telegram_completion(current_exec)
        
    except Exception as e:
        async with state.lock:
            execution.status = "failed"
            execution.error = str(e)
            execution.completed_at = datetime.now().isoformat()
            state._save()
        await broadcast_log(f"❌ Execution failed: {e}")
        
        # Send failure message to Telegram
        # Re-fetch to get updated progress_message_id
        if execution.source == "telegram" and execution.source_chat_id:
            async with state.lock:
                current_exec = state.link_executions.get(execution_id)
            if current_exec:
                await send_telegram_failure(current_exec, str(e))


async def send_telegram_completion(execution: LinkExecution) -> None:
    """Send completion notification to Telegram (edit progress message).
    Only sends final message when ALL related executions are completed."""
    global _gui_app
    if not _gui_app or not _gui_app.tg_bot_manager:
        return
    
    if not execution.source_chat_id or not execution.progress_message_id:
        return
    
    # Find ALL executions that share this progress_message_id
    related_executions = []
    async with state.lock:
        for exec_id, exec_obj in state.link_executions.items():
            if exec_obj.progress_message_id == execution.progress_message_id:
                related_executions.append(exec_obj)
    
    # Check if ALL related executions are completed
    all_completed = all(e.status in ("completed", "failed", "cancelled") for e in related_executions)
    
    if not all_completed:
        # Some executions still running - don't send final message yet
        logger.info(f"Not all related executions completed yet for {execution.id}")
        return
    
    # Calculate totals - use ACTUAL processed accounts, not requested count
    total_success = sum(len(e.executed_accounts) for e in related_executions)
    total_failed = sum(len(e.failed_accounts) for e in related_executions)
    # Total is actual processed (success + failed), not requested count
    total_accounts = total_success + total_failed
    
    # Calculate time taken (use first started -> last completed)
    try:
        start_times = [datetime.fromisoformat(e.started_at) for e in related_executions if e.started_at]
        end_times = [datetime.fromisoformat(e.completed_at) for e in related_executions if e.completed_at]
        if start_times and end_times:
            start_dt = min(start_times)
            end_dt = max(end_times)
            duration = (end_dt - start_dt).total_seconds()
            duration_str = f"{int(duration // 60)}хв {int(duration % 60)}с" if duration >= 60 else f"{int(duration)}с"
        else:
            duration_str = "N/A"
    except:
        duration_str = "N/A"
    
    # Build message
    link_short = execution.link.split("/")[-1][:20] if "/" in execution.link else execution.link[:30]
    
    # Build actions summary with results
    action_emojis = {"like": "❤️", "view": "👁", "retweet": "🔄", "comment": "💬"}
    action_results = []
    for exec_obj in related_executions:
        for action in exec_obj.actions:
            emoji = action_emojis.get(action, "⚡")
            if exec_obj.status == "completed" and len(exec_obj.failed_accounts) == 0:
                action_results.append(f"{emoji} ✓")
            elif exec_obj.status == "completed":
                action_results.append(f"{emoji} ⚠️")
            else:
                action_results.append(f"{emoji} ✗")
    
    # Progress bar (100%)
    bar = "▓" * 10
    
    if total_failed == 0:
        emoji = "✅"
        status = "Успішно виконано"
    elif total_success > 0:
        emoji = "⚠️"
        status = "Частково виконано"
    else:
        emoji = "❌"
        status = "Не вдалося"
    
    # Build actions line
    actions_line = " ".join(action_results) if action_results else ""
    
    message = (
        f"{emoji} *{status}*\n\n"
        f"📎 `{link_short}...`\n"
        f"[{bar}] 100%\n"
        f"👥 {total_success}/{total_accounts} акаунтів\n"
        f"✅ {total_success} | ❌ {total_failed}\n"
        f"{actions_line}\n"
        f"⏱ Час: {duration_str}"
    )
    
    try:
        # Edit the progress message if we have one
        if execution.progress_message_id:
            await _gui_app.tg_bot_manager.edit_message(
                execution.source_chat_id,
                execution.progress_message_id,
                message
            )
        else:
            # Fallback: send new message
            await _gui_app.tg_bot_manager.send_reply(
                execution.source_chat_id,
                message
            )
    except Exception as e:
        logger.warning(f"Failed to send TG completion: {e}")


async def send_telegram_failure(execution: LinkExecution, error: str) -> None:
    """Send failure notification to Telegram (edit progress message).
    Similar to completion - only sends final message when all related done."""
    global _gui_app
    if not _gui_app or not _gui_app.tg_bot_manager:
        return
    
    if not execution.source_chat_id or not execution.progress_message_id:
        return
    
    # Find ALL executions that share this progress_message_id
    related_executions = []
    async with state.lock:
        for exec_id, exec_obj in state.link_executions.items():
            if exec_obj.progress_message_id == execution.progress_message_id:
                related_executions.append(exec_obj)
    
    # Check if ALL related executions are completed/failed
    all_done = all(e.status in ("completed", "failed", "cancelled") for e in related_executions)
    
    if not all_done:
        # Some executions still running - don't send failure message yet
        # The progress will continue to update
        return
    
    link_short = execution.link.split("/")[-1][:20] if "/" in execution.link else execution.link[:30]
    
    # Calculate totals - use ACTUAL processed accounts
    total_success = sum(len(e.executed_accounts) for e in related_executions)
    total_failed = sum(len(e.failed_accounts) for e in related_executions)
    done = total_success + total_failed
    # Use actual processed count for display, not requested count
    total_accounts = done if done > 0 else execution.accounts_count

    # Show partial progress - 100% if anything was processed
    progress_pct = 100 if done > 0 else 0
    filled = int(progress_pct / 10)
    bar = "▓" * filled + "░" * (10 - filled)
    
    message = (
        f"❌ *Помилка виконання*\n\n"
        f"📎 `{link_short}...`\n"
        f"[{bar}] {progress_pct}%\n"
        f"👥 {done}/{total_accounts} акаунтів\n"
        f"✅ {total_success} | ❌ {total_failed}\n"
        f"⚠️ {error[:100]}"
    )
    
    try:
        # Edit the progress message if we have one
        if execution.progress_message_id:
            await _gui_app.tg_bot_manager.edit_message(
                execution.source_chat_id,
                execution.progress_message_id,
                message
            )
        else:
            await _gui_app.tg_bot_manager.send_reply(
                execution.source_chat_id,
                message
            )
    except Exception as e:
        logger.warning(f"Failed to send TG failure: {e}")


async def send_telegram_progress(execution: LinkExecution, current: int, total: int) -> None:
    """Send progress update command via WebSocket to GUI which handles Telegram.
    Groups all executions with the same progress_message_id into one message."""
    if not execution.source_chat_id:
        return
    
    # Wait for progress_message_id to be set by GUI (max 5 seconds)
    if not execution.progress_message_id:
        for _ in range(10):
            await asyncio.sleep(0.5)
            async with state.lock:
                current_exec = state.link_executions.get(execution.id)
                if current_exec and current_exec.progress_message_id:
                    execution = current_exec
                    break
    
    # If still no progress_message_id, skip this update
    if not execution.progress_message_id:
        logger.warning(f"No progress_message_id for execution {execution.id}, skipping progress update")
        return
    
    # Find ALL executions that share this progress_message_id (same link, different actions)
    related_executions = []
    async with state.lock:
        for exec_id, exec_obj in state.link_executions.items():
            if exec_obj.progress_message_id == execution.progress_message_id:
                related_executions.append(exec_obj)
    
    # Calculate totals across all related executions
    total_accounts = 0
    total_success = 0
    total_failed = 0
    total_current = 0
    all_actions = []
    action_emojis = {"like": "❤️", "view": "👁", "retweet": "🔄", "comment": "💬"}
    
    for exec_obj in related_executions:
        total_accounts = exec_obj.accounts_count  # Same for all (same link)
        total_success += len(exec_obj.executed_accounts)
        total_failed += len(exec_obj.failed_accounts)
        total_current = max(total_current, len(exec_obj.executed_accounts) + len(exec_obj.failed_accounts))
        
        for action in exec_obj.actions:
            emoji = action_emojis.get(action, "⚡")
            # Check action status
            if exec_obj.status == "completed":
                all_actions.append(f"{emoji} ✓")
            elif exec_obj.status == "running":
                all_actions.append(f"{emoji} ⏳")
            else:
                all_actions.append(f"{emoji}")
    
    # Use the main execution's data for time calculation
    success = total_success
    failed = total_failed
    
    # Calculate remaining time based on current execution
    remaining_str = "розраховується..."
    if execution.started_at and current > 0:
        try:
            start_dt = datetime.fromisoformat(execution.started_at)
            elapsed = (datetime.now() - start_dt).total_seconds()
            time_per_account = elapsed / current
            remaining_accounts = total - current
            remaining_seconds = remaining_accounts * time_per_account
            if remaining_seconds >= 60:
                remaining_str = f"~{int(remaining_seconds // 60)}хв {int(remaining_seconds % 60)}с"
            else:
                remaining_str = f"~{int(remaining_seconds)}с"
        except Exception as e:
            logger.warning(f"Error calculating remaining time: {e}")
            remaining_str = "N/A"
    
    # Progress bar - use current execution's progress
    progress_pct = int((current / total) * 100) if total > 0 else 0
    filled = int(progress_pct / 10)
    bar = "▓" * filled + "░" * (10 - filled)
    
    link_short = execution.link.split("/")[-1][:15] if "/" in execution.link else execution.link[:20]
    
    # Build actions line
    actions_line = " ".join(all_actions) if all_actions else ""
    
    message = (
        f"⏳ *Виконання...*\n\n"
        f"📎 `{link_short}...`\n"
        f"[{bar}] {progress_pct}%\n"
        f"👥 {current}/{total} акаунтів\n"
        f"✅ {success} | ❌ {failed}\n"
        f"{actions_line}\n"
        f"⏱ Залишилось: {remaining_str}"
    )
    
    # Send command via WebSocket to GUI
    command = {
        "type": "telegram_progress",
        "execution_id": execution.id,
        "chat_id": execution.source_chat_id,
        "message_id": execution.progress_message_id,
        "message": message
    }
    
    # Send to all connected log clients (GUI)
    disconnected = []
    for client in state.log_clients:
        try:
            await client.send_json(command)
            logger.debug(f"Sent progress command to GUI for {execution.id}")
        except Exception as e:
            logger.warning(f"Failed to send progress to client: {e}")
            disconnected.append(client)
    
    # Clean up disconnected clients
    for client in disconnected:
        try:
            state.log_clients.remove(client)
        except ValueError:
            pass


async def send_telegram_resume(execution: LinkExecution) -> None:
    """Send message that execution is resuming after restart via WebSocket to GUI"""
    if not execution.source_chat_id:
        return
    
    completed = len(execution.executed_accounts)
    failed = len(execution.failed_accounts)
    total = execution.accounts_count
    remaining = total - completed - failed
    
    link_short = execution.link.split("/")[-1][:15] if "/" in execution.link else execution.link[:20]
    
    message = (
        f"🔄 *Відновлення виконання...*\n\n"
        f"📎 `{link_short}...`\n"
        f"👥 Виконано: {completed}/{total}\n"
        f"✅ {completed} | ❌ {failed}\n"
        f"⏳ Залишилось: {remaining} акаунтів"
    )
    
    # Send command via WebSocket to GUI
    command = {
        "type": "telegram_progress",
        "execution_id": execution.id,
        "chat_id": execution.source_chat_id,
        "message_id": execution.progress_message_id,
        "message": message
    }
    
    for client in state.log_clients:
        try:
            await client.send_json(command)
        except Exception as e:
            logger.warning(f"Failed to send resume to client: {e}")


async def link_execution_dispatcher() -> None:
    """Background task to process link execution queue"""
    logger.info("Link execution dispatcher started")
    
    # On startup, check for interrupted executions (status=running but no active task)
    # Reset them to pending so they get re-queued
    async with state.lock:
        for exec_id, execution in list(state.link_executions.items()):
            if execution.status == "running":
                # This was interrupted by restart - mark for resume
                execution.status = "pending"
                execution.logs.append(f"Resumed after restart (was at {len(execution.executed_accounts)}/{execution.accounts_count})")
                if exec_id not in state.execution_queue:
                    state.execution_queue.append(exec_id)
                state._save()
                logger.info(f"Queued interrupted execution for resume: {exec_id}")
    
    while True:
        # Faster loop for better UI responsiveness (was 1s, now 0.2s)
        await asyncio.sleep(0.2)
        
        execution_id_to_run = None
        is_resume = False
        
        async with state.lock:
            if not state.execution_queue:
                continue
            
            # Check if we can run more
            running_count = sum(1 for e in state.link_executions.values() if e.status == "running")
            if running_count >= state.execution_settings.max_concurrent_browsers:
                continue
            
            execution_id = state.execution_queue[0]
            execution = state.link_executions.get(execution_id)
            
            if not execution or execution.status not in ("pending",):
                state.execution_queue.popleft()
                continue
            
            # Check if this is a resume (has executed accounts already)
            is_resume = len(execution.executed_accounts) > 0 or len(execution.failed_accounts) > 0
            
            # Ready to start
            state.execution_queue.popleft()
            execution_id_to_run = execution_id
        
        # Run execution outside the lock
        if execution_id_to_run:
            try:
                logger.info(f"Starting link execution task: {execution_id_to_run}" + (" (resume)" if is_resume else ""))
                
                # Send resume notification if this is a resumed execution
                if is_resume:
                    async with state.lock:
                        exec_to_resume = state.link_executions.get(execution_id_to_run)
                    if exec_to_resume and exec_to_resume.source == "telegram":
                        await send_telegram_resume(exec_to_resume)
                
                asyncio.create_task(execute_link_actions(execution_id_to_run))
            except Exception as e:
                logger.error(f"Failed to create execution task: {e}")


async def build_commands(execution_id: str, url: str, action: TaskAction) -> List[Dict[str, Any]]:
    cmds: List[Dict[str, Any]] = []
    cmds.append({
        "type": "open_url",
        "command_id": str(uuid.uuid4()),
        "execution_id": execution_id,
        "params": {"url": url}
    })

    if action.wait:
        mins, maxs = action.wait
        cmds.append({
            "type": "wait",
            "command_id": str(uuid.uuid4()),
            "execution_id": execution_id,
            "params": {"seconds": mins}  # agent may randomize, but we send min to keep simple
        })

    if action.type in ("LIKE", "COMMENT"):
        cmds.append({
            "type": "click",
            "command_id": str(uuid.uuid4()),
            "execution_id": execution_id,
            "params": {"selector": action.selector or '[data-testid="like"]'}
        })

    cmds.append({
        "type": "close",
        "command_id": str(uuid.uuid4()),
        "execution_id": execution_id,
        "params": {}
    })
    return cmds


async def broadcast_log(message: str) -> None:
    """Broadcast log message to all connected log clients (GUI)"""
    # Also send to GUI app if available
    global _gui_app
    if _gui_app:
        _gui_app._console_log(message)

    # Fan-out to WebSocket log clients
    stale: List[WebSocket] = []
    for ws in list(state.log_clients):
        try:
            await ws.send_json({"type": "log", "message": message})
        except Exception:
            stale.append(ws)

    # Drop disconnected clients
    for ws in stale:
        with suppress(ValueError):
            state.log_clients.remove(ws)


def sort_profiles(profiles: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Sort AdsPower profiles by user_id/serial asc so scan goes 1..N."""
    def _key(p: Dict[str, Any]) -> Any:
        uid = p.get("user_id", "")
        serial = p.get("serial_number", "")
        for candidate in (uid, serial):
            s = str(candidate)
            if s.isdigit():
                try:
                    return int(s)
                except ValueError:
                    pass
        return str(uid)

    return sorted(profiles, key=_key)


async def dispatcher() -> None:
    while True:
        # Faster loop for better UI responsiveness (was 0.5s, now 0.15s)
        await asyncio.sleep(0.15)
        async with state.lock:
            if not state.exec_queue:
                continue

            # Get execution
            exec_id = state.exec_queue[0]
            execution = state.executions.get(exec_id)
            if not execution:
                state.exec_queue.popleft()
                continue

            # Find task
            task = state.tasks.get(execution.task_id)
            if not task:
                execution.status = "failed"
                execution.error = "Task missing"
                state.exec_queue.popleft()
                state._save()
                continue

            # Determine eligible accounts
            if task.assigned_accounts:
                eligible = [h for h in task.assigned_accounts if h in state.accounts and state.accounts[h].status == "active"]
            else:
                eligible = [h for h, acc in state.accounts.items() if acc.status == "active"]

            if not eligible:
                # no accounts available, skip this cycle
                continue

            # Prefer connected agents, fallback to any eligible
            connected_eligible = [h for h in eligible if h in state.agent_connections]
            if connected_eligible:
                agent_hash = connected_eligible[0]
            else:
                # no connected agent — keep in queue, wait
                continue

            # Pop from queue and assign
            state.exec_queue.popleft()
            execution.account_hash = agent_hash
            execution.status = "running"

            action = next((a for a in task.actions if a.type == execution.action_type), None)
            if not action:
                execution.status = "failed"
                execution.error = "Action missing"
                state._save()
                continue

            commands = await build_commands(exec_id, task.url, action)
            ws = state.agent_connections.get(agent_hash)
            if not ws:
                execution.status = "queued"
                state.exec_queue.appendleft(exec_id)
                continue

            try:
                await ws.send_json({
                    "type": "command",
                    "execution_id": exec_id,
                    "commands": commands
                })
                state.log_execution(exec_id, f"sent to {agent_hash}")
                state._save()
            except Exception as exc:
                execution.status = "queued"
                execution.error = str(exc)
                state.exec_queue.appendleft(exec_id)
                state.agent_connections.pop(agent_hash, None)
                try:
                    await ws.close()
                except Exception:
                    pass


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Restore pending/running executions to queue on startup
    await restore_pending_executions()
    
    dispatcher_task = asyncio.create_task(dispatcher())
    link_dispatcher_task = asyncio.create_task(link_execution_dispatcher())
    try:
        yield
    finally:
        dispatcher_task.cancel()
        link_dispatcher_task.cancel()
        with suppress(asyncio.CancelledError):
            await dispatcher_task
            await link_dispatcher_task


async def restore_pending_executions():
    """Restore pending and running executions after restart"""
    async with state.lock:
        restored_count = 0
        for exec_id, execution in state.link_executions.items():
            if execution.status in ("pending", "running"):
                # Reset running to pending (will restart)
                if execution.status == "running":
                    execution.status = "pending"
                    execution.current_account = None
                    execution.logs.append("Restored after restart - will resume")
                
                # Add to queue if not already there
                if exec_id not in state.execution_queue:
                    state.execution_queue.append(exec_id)
                    restored_count += 1
        
        if restored_count > 0:
            state._save()
            logger.info(f"Restored {restored_count} pending executions after restart")


app.router.lifespan_context = lifespan


# REST endpoints
@app.post("/api/accounts")
async def create_account(payload: CreateAccountRequest):
    async with state.lock:
        if payload.account_hash in state.accounts:
            # Update fields if provided (overwrite with new values, but don't clear existing)
            existing = state.accounts[payload.account_hash]
            # Update nickname if provided (always update if we have a value)
            if payload.nickname:
                existing.nickname = payload.nickname
            # Update adspower_profile_id if provided (always update if we have a value)
            if payload.adspower_profile_id:
                existing.adspower_profile_id = payload.adspower_profile_id
            # Update profile_number if provided (always update if we have a value)
            if payload.profile_number:
                existing.profile_number = payload.profile_number
            # Update status if provided
            if payload.status:
                # Allow setting to disabled from any state
                # But don't let extension reset disabled to active
                if payload.status == "disabled" or existing.status != "disabled":
                    existing.status = payload.status
            state._save()
            logger.info(f"Updated account {payload.account_hash[:8]}: nick={existing.nickname}, pid={existing.adspower_profile_id}, num={existing.profile_number}, status={existing.status}")
            return existing
        acc = Account(
            account_hash=payload.account_hash,
            nickname=payload.nickname,
            adspower_profile_id=payload.adspower_profile_id,
            profile_number=payload.profile_number,
            status=payload.status if payload.status else "active"
        )
        state.accounts[payload.account_hash] = acc
        state._save()
        logger.info(f"Created account {payload.account_hash[:8]}: nick={acc.nickname}, pid={acc.adspower_profile_id}, num={acc.profile_number}, status={acc.status}")
        return acc


@app.get("/api/accounts")
async def list_accounts():
    return list(state.accounts.values())


@app.get("/api/accounts/{account_hash}")
async def get_account(account_hash: str):
    if account_hash in state.accounts:
        return state.accounts[account_hash]
    return {"error": "Account not found"}, 404


@app.post("/api/tasks")
async def create_task(payload: CreateTaskRequest):
    task_id = str(uuid.uuid4())
    task = Task(
        id=task_id,
        url=payload.url,
        actions=payload.actions,
        batch_size=payload.batch_size or 5,
        assigned_accounts=payload.assigned_accounts
    )
    async with state.lock:
        state.tasks[task_id] = task
        # flatten into executions
        for action in payload.actions:
            for _ in range(action.count):
                exe_id = str(uuid.uuid4())
                exe = Execution(id=exe_id, task_id=task_id, action_type=action.type)
                state.executions[exe_id] = exe
                state.exec_queue.append(exe_id)
        state._save()
        return task


@app.get("/api/tasks")
async def list_tasks():
    return list(state.tasks.values())


@app.get("/api/tasks/{task_id}/executions")
async def task_executions(task_id: str):
    return [exe for exe in state.executions.values() if exe.task_id == task_id]


@app.get("/api/executions")
async def list_executions():
    return list(state.executions.values())


# WebSocket for agents
@app.websocket("/ws")
async def agent_ws(ws: WebSocket):
    await ws.accept()

    account_hash = ws.query_params.get("account_hash")
    if not account_hash:
        # Reject without 403 handshake errors
        await ws.close(code=4401)
        return

    # Log connection attempt
    logger.info(f"Agent connected handshake: {account_hash}")

    async with state.lock:
        # auto-create account if not present
        if account_hash not in state.accounts:
            state.accounts[account_hash] = Account(account_hash=account_hash)
            state._save()
        state.agent_connections[account_hash] = ws
        if account_hash not in state.round_robin:
            state.round_robin.append(account_hash)

    try:
        while True:
            msg = await ws.receive_json()
            msg_type = msg.get("type")
            if msg_type == "status":
                exe_id = msg.get("execution_id")
                status = msg.get("status")
                log = msg.get("log")
                error = msg.get("error")
                async with state.lock:
                    exe = state.executions.get(exe_id)
                    if exe:
                        exe.status = status or exe.status
                        exe.error = error
                        if log:
                            exe.logs = exe.logs + [log]
    except WebSocketDisconnect:
        async with state.lock:
            state.agent_connections.pop(account_hash, None)
            try:
                state.round_robin.remove(account_hash)
            except ValueError:
                pass


@app.websocket("/ws/logs")
async def gui_logs_ws(ws: WebSocket):
    """WebSocket for GUI console logs"""
    await ws.accept()
    logger.info("GUI console connected")
    
    async with state.lock:
        state.log_clients.append(ws)
    
    try:
        while True:
            # Keep connection alive, listen for close
            await ws.receive_text()
    except WebSocketDisconnect:
        logger.info("GUI console disconnected")
        try:
            state.log_clients.remove(ws)
        except ValueError:
            pass
    except Exception as e:
        logger.error(f"GUI log WS error: {e}")
        try:
            state.log_clients.remove(ws)
        except ValueError:
            pass


@app.get("/api/agents")
async def list_agents():
    return list(state.agent_connections.keys())


# AdsPower integration endpoints
@app.get("/api/adspower/profiles")
async def list_adspower_profiles():
    """Get all AdsPower profiles"""
    if not ads_client:
        return {"error": "AdsPower not configured"}
    profiles = sort_profiles(ads_client.list_profiles())
    logger.info(f"API returning {len(profiles)} profiles")
    return profiles


@app.post("/api/adspower/sync")
async def sync_adspower_profiles():
    """
    Start background sync task for all profiles
    Returns immediately with task started confirmation
    """
    if not ads_client:
        return {"error": "AdsPower not configured"}
    
    # Start sync in background
    asyncio.create_task(_sync_profiles_background())
    return {"status": "started", "message": "Sync started in background, check logs for progress"}


async def _sync_profiles_background():
    """Background task to sync all profiles"""
    try:
        msg = "=== Starting AdsPower profile sync ==="
        logger.info(msg)
        await broadcast_log(msg)
        
        profiles = sort_profiles(ads_client.list_profiles())
        msg = f"Found {len(profiles)} profiles to sync"
        logger.info(msg)
        await broadcast_log(msg)
        
        # Get already synced profiles (by adspower_profile_id)
        already_synced_ids = set()
        async with state.lock:
            for acc in state.accounts.values():
                pid = getattr(acc, 'adspower_profile_id', None) or (acc.get('adspower_profile_id') if isinstance(acc, dict) else None)
                if pid:
                    already_synced_ids.add(pid)
        
        msg = f"Already synced: {len(already_synced_ids)} profiles"
        logger.info(msg)
        await broadcast_log(msg)
        
        synced = []
        skipped = []
        
        for idx, prof in enumerate(profiles, 1):
            user_id = prof.get("user_id")
            name = prof.get("name", "")
            
            # Skip already synced profiles
            if user_id in already_synced_ids:
                msg = f"  ⏭ [{idx}/{len(profiles)}] Skipping (already synced): {name}"
                logger.info(msg)
                await broadcast_log(msg)
                skipped.append({"user_id": user_id, "name": name, "reason": "already_synced"})
                continue
            
            msg = f"[{idx}/{len(profiles)}] Processing profile: {name} ({user_id})"
            logger.info(msg)
            await broadcast_log(msg)
            
            # Start profile with visible browser
            msg = "  ▶ Opening browser (visible)..."
            logger.info(msg)
            await broadcast_log(msg)
            start_result = None
            # Try API v2 with --load-extension if configured
            if extension_path:
                try:
                    paths = []
                    for part in [p.strip() for p in extension_path.replace(',', ';').split(';') if p.strip()]:
                        if os.path.isdir(part):
                            paths.append(part)
                    ext_arg = ",".join(paths) if paths else None
                    launch_args = [f"--load-extension={ext_arg}"] if ext_arg else None
                    start_result = ads_client.start_profile_v2(user_id, launch_args=launch_args, open_tabs=1, visible=True)
                    if start_result and launch_args:
                        msg2 = f"  ✓ Started via API v2 with extension(s): {ext_arg}"
                        logger.info(msg2)
                        await broadcast_log(msg2)
                except Exception as _:
                    pass
            if not start_result:
                start_result = ads_client.start_profile(user_id, open_tabs=1, visible=True)
            if not start_result:
                msg = f"  ✗ Skipped - browser updating or unavailable"
                logger.warning(msg)
                await broadcast_log(msg)
                skipped.append({"user_id": user_id, "name": name, "reason": "browser_unavailable"})
                await asyncio.sleep(1)
                continue

            debug_port_raw = start_result.get("debug_port") if isinstance(start_result, dict) else None
            debug_port = int(debug_port_raw) if debug_port_raw else None
            
            # Wait for browser to be ready
            msg = "  ⏳ Waiting for browser to be ready (5s)..."
            logger.info(msg)
            await broadcast_log(msg)
            await asyncio.sleep(5)

            # Extract nickname using Selenium (navigates to x.com/settings/profile)
            # Use retry loop with max attempts to prevent infinite loops
            profile_number = prof.get("serial_number")
            nickname = None
            max_extraction_attempts = 2
            
            for attempt in range(1, max_extraction_attempts + 1):
                msg = f"  🔍 Extracting Twitter nickname via Selenium (attempt {attempt}/{max_extraction_attempts})..."
                logger.info(msg)
                await broadcast_log(msg)
                nickname = ads_client.extract_twitter_nickname_selenium(user_id, start_result)
                
                # Check if proxy was disabled and needs restart
                if nickname == "__PROXY_DISABLED__" and attempt < max_extraction_attempts:
                    msg = f"  🔄 Proxy disabled - restarting browser (attempt {attempt})..."
                    logger.info(msg)
                    await broadcast_log(msg)
                    await asyncio.sleep(5)  # Wait for browser to fully close
                    # Restart browser
                    start_result = ads_client.start_profile(user_id, open_tabs=1, visible=True)
                    if start_result:
                        msg = "  ⏳ Waiting for browser restart (7s)..."
                        logger.info(msg)
                        await broadcast_log(msg)
                        await asyncio.sleep(7)
                        continue  # Try again
                    else:
                        msg = "  ✗ Failed to restart browser"
                        logger.warning(msg)
                        await broadcast_log(msg)
                        nickname = None
                        break
                elif nickname and nickname not in ("__PROXY_DISABLED__", "__SUSPENDED__", "__NOT_LOGGED_IN__"):
                    # Successfully extracted nickname
                    break
                else:
                    # Got a definitive result (suspended, not logged in, or None) - don't retry
                    break
            
            # Check if account is suspended/locked
            if nickname == "__SUSPENDED__":
                msg = f"  🚫 Account SUSPENDED/LOCKED - marking as disabled"
                logger.warning(msg)
                await broadcast_log(msg)
                account_hash = hashlib.sha256(name.lower().encode()).hexdigest()
                async with state.lock:
                    state.accounts[account_hash] = Account(
                        account_hash=account_hash,
                        nickname=name,
                        status="disabled",
                        adspower_profile_id=user_id,
                        profile_number=profile_number
                    )
                    state._save()
                msg = f"  ⛔ Registered as DISABLED: {name} | №{profile_number}"
                logger.info(msg)
                await broadcast_log(msg)
                ads_client.stop_profile(user_id)
                skipped.append({"user_id": user_id, "name": name, "reason": "suspended"})
                await asyncio.sleep(1)
                continue
            
            # Check if account is not logged in
            if nickname == "__NOT_LOGGED_IN__":
                msg = f"  🔑 Account NOT LOGGED IN - marking as disabled"
                logger.warning(msg)
                await broadcast_log(msg)
                account_hash = hashlib.sha256(name.lower().encode()).hexdigest()
                async with state.lock:
                    state.accounts[account_hash] = Account(
                        account_hash=account_hash,
                        nickname=name,
                        status="disabled",
                        adspower_profile_id=user_id,
                        profile_number=profile_number
                    )
                    state._save()
                msg = f"  ⛔ Registered as DISABLED (not logged in): {name} | №{profile_number}"
                logger.info(msg)
                await broadcast_log(msg)
                ads_client.stop_profile(user_id)
                skipped.append({"user_id": user_id, "name": name, "reason": "not_logged_in"})
                await asyncio.sleep(1)
                continue
            
            if not nickname or nickname == "__PROXY_DISABLED__":
                msg = "  ⚠ Selenium failed, trying CDP..."
                logger.warning(msg)
                await broadcast_log(msg)
                nickname = ads_client.extract_twitter_nickname(user_id, debug_port=debug_port)
            if not nickname:
                msg = f"  🚫 Could not extract nickname - marking as disabled"
                logger.warning(msg)
                await broadcast_log(msg)
                account_hash = hashlib.sha256(name.lower().encode()).hexdigest()
                async with state.lock:
                    state.accounts[account_hash] = Account(
                        account_hash=account_hash,
                        nickname=name,
                        status="disabled",
                        adspower_profile_id=user_id,
                        profile_number=profile_number
                    )
                    state._save()
                msg = f"  ⛔ Registered as DISABLED: {name} | №{profile_number}"
                logger.info(msg)
                await broadcast_log(msg)
                ads_client.stop_profile(user_id)
                skipped.append({"user_id": user_id, "name": name, "reason": "no_nickname"})
                await asyncio.sleep(1)
                continue
            else:
                msg = f"  ✓ Found Twitter nickname: {nickname}"
                logger.info(msg)
                await broadcast_log(msg)
            account_hash = hashlib.sha256(nickname.lower().encode()).hexdigest()
            
            async with state.lock:
                if account_hash not in state.accounts:
                    state.accounts[account_hash] = Account(
                        account_hash=account_hash,
                        nickname=nickname,
                        status="active",
                        adspower_profile_id=user_id,
                        profile_number=profile_number
                    )
                    state._save()
                    synced.append({"nickname": nickname, "hash": account_hash, "profile_id": user_id, "profile_number": profile_number})
                    msg = f"  ✓ Registered: {nickname} | №{profile_number} (ID: {user_id})"
                    logger.info(msg)
                    await broadcast_log(msg)
                else:
                    msg = f"  → Already exists: {nickname}"
                    logger.info(msg)
                    await broadcast_log(msg)
            
            # Close profile
            msg = "  ◀ Closing browser..."
            logger.info(msg)
            await broadcast_log(msg)
            ads_client.stop_profile(user_id)
            await asyncio.sleep(1)
        
        final_msg = f"=== Sync complete: {len(synced)} synced, {len(skipped)} skipped ==="
        logger.info(final_msg)
        await broadcast_log(final_msg)
    except Exception as e:
        err_msg = f"Sync failed with error: {e}"
        logger.error(err_msg, exc_info=True)
        await broadcast_log(err_msg)


@app.get("/api/adspower/profiles/{user_id}/start")
async def start_adspower_profile(user_id: str):
    """Open AdsPower profile"""
    if not ads_client:
        return {"error": "AdsPower not configured"}
    result = ads_client.start_profile(user_id)
    return result or {"error": "failed"}


@app.get("/api/adspower/profiles/{user_id}/stop")
async def stop_adspower_profile(user_id: str):
    """Close AdsPower profile"""
    if not ads_client:
        return {"error": "AdsPower not configured"}
    success = ads_client.stop_profile(user_id)
    return {"success": success}


@app.delete("/api/accounts/{account_hash}")
async def delete_account(account_hash: str):
    async with state.lock:
        if account_hash in state.accounts:
            del state.accounts[account_hash]
            state._save()
            return {"deleted": account_hash}
    return {"error": "not found"}


@app.patch("/api/accounts/{account_hash}/status")
async def update_account_status(account_hash: str, body: dict):
    async with state.lock:
        acc = state.accounts.get(account_hash)
        if acc:
            acc.status = body.get("status", acc.status)
            state._save()
            return acc
    return {"error": "not found"}


class UpdateAccountRequest(BaseModel):
    nickname: Optional[str] = None
    status: Optional[str] = None
    adspower_profile_id: Optional[str] = None
    profile_number: Optional[int] = None


@app.put("/api/accounts/{account_hash}")
async def update_account_full(account_hash: str, payload: UpdateAccountRequest):
    """Update all fields of an account"""
    async with state.lock:
        acc = state.accounts.get(account_hash)
        if not acc:
            return {"error": "not found"}
        
        # Update all provided fields
        if payload.nickname is not None:
            acc.nickname = payload.nickname
        if payload.status is not None:
            acc.status = payload.status
        if payload.adspower_profile_id is not None:
            acc.adspower_profile_id = payload.adspower_profile_id
        if payload.profile_number is not None:
            acc.profile_number = payload.profile_number
        
        state._save()
        return acc


@app.delete("/api/tasks/{task_id}")
async def delete_task(task_id: str):
    async with state.lock:
        if task_id in state.tasks:
            del state.tasks[task_id]
            # remove executions
            to_del = [eid for eid, ex in state.executions.items() if ex.task_id == task_id]
            for eid in to_del:
                state.executions.pop(eid, None)
                try:
                    state.exec_queue.remove(eid)
                except ValueError:
                    pass
            state._save()
            return {"deleted": task_id}
    return {"error": "not found"}


@app.get("/")
async def root():
    return {"status": "ok", "accounts": len(state.accounts), "tasks": len(state.tasks), "queue": len(state.exec_queue), "agents_online": len(state.agent_connections)}


# ==================== NEW EXECUTION SYSTEM API ====================

class CreateLinkExecutionRequest(BaseModel):
    link: str
    actions: List[str]  # ["view", "like", "follow", "retweet", "comment"]
    action_ratios: Optional[Dict[str, int]] = None  # {"view": 100, "like": 50}
    accounts_count: int = 5
    accounts_mode: str = "random"  # "random" | "sequential" | "all"
    delay_min: int = 5
    delay_max: int = 30
    source: str = "manual"
    source_chat_id: Optional[int] = None
    source_message: Optional[str] = None
    preset_id: Optional[str] = None


@app.post("/api/link-executions")
async def create_link_execution(payload: CreateLinkExecutionRequest):
    """Create a new link execution task"""
    
    exec_id = str(uuid.uuid4())[:12]
    execution = LinkExecution(
        id=exec_id,
        link=payload.link,
        actions=payload.actions,
        action_ratios=payload.action_ratios or {},
        source=payload.source,
        source_chat_id=payload.source_chat_id,
        source_message=payload.source_message,
        preset_id=payload.preset_id,
        accounts_count=payload.accounts_count,
        accounts_mode=payload.accounts_mode,
        delay_min=payload.delay_min,
        delay_max=payload.delay_max,
        status="pending",
        created_at=datetime.now().isoformat()
    )
    
    async with state.lock:
        state.link_executions[exec_id] = execution
        state.execution_queue.append(exec_id)
        state._save()
    
    logger.info(f"Created link execution {exec_id}: {payload.link} with actions {payload.actions}")
    return execution


@app.get("/api/link-executions")
async def list_link_executions():
    """List all link executions"""
    return list(state.link_executions.values())


@app.get("/api/link-executions/{exec_id}")
async def get_link_execution(exec_id: str):
    """Get a specific link execution"""
    if exec_id in state.link_executions:
        return state.link_executions[exec_id]
    return {"error": "not found"}


@app.patch("/api/link-executions/{exec_id}/progress-message")
async def patch_link_execution_progress_message(exec_id: str, payload: dict):
    """Update progress_message_id for a link execution"""
    async with state.lock:
        if exec_id in state.link_executions:
            le = state.link_executions[exec_id]
            pmid = payload.get("progress_message_id")
            if pmid:
                le.progress_message_id = pmid
                state._save()
                return {"ok": True}
    return {"error": "not found"}


@app.delete("/api/link-executions/{exec_id}")
async def delete_link_execution(exec_id: str):
    """Delete a link execution"""
    async with state.lock:
        if exec_id in state.link_executions:
            del state.link_executions[exec_id]
            try:
                state.execution_queue.remove(exec_id)
            except ValueError:
                pass
            state._save()
            return {"deleted": exec_id}
    return {"error": "not found"}


@app.get("/api/execution-settings")
async def get_execution_settings():
    """Get execution settings"""
    return state.execution_settings


@app.put("/api/execution-settings")
async def update_execution_settings(settings: ExecutionSettings):
    """Update execution settings"""
    async with state.lock:
        state.execution_settings = settings
        state._save()
    return settings


@app.get("/api/available-accounts")
async def get_available_accounts_api(link: str = "", count: int = 10, mode: str = "random"):
    """Get available accounts for a link"""
    accounts = get_available_accounts(link, count, mode)
    return [acc.model_dump() for acc in accounts]


# Telegram data persistence endpoints
@app.post("/api/telegram/save-message")
async def save_telegram_message(message: dict):
    """Save a Telegram message to history"""
    async with state.lock:
        state.telegram_messages.append(message)
        # Keep last 1000
        if len(state.telegram_messages) > 1000:
            state.telegram_messages = state.telegram_messages[-1000:]
        state._save()
    return {"saved": True}


@app.post("/api/telegram/save-chat")
async def save_telegram_chat(chat: dict):
    """Save/update a Telegram chat"""
    chat_id = chat.get("chat_id")
    if chat_id:
        async with state.lock:
            state.telegram_chats[int(chat_id)] = chat
            state._save()
    return {"saved": True}


@app.post("/api/telegram/chats/{chat_id}/active-thread")
async def save_active_thread(chat_id: int, data: dict):
    """Save active thread ID for a chat"""
    thread_id = data.get("active_thread_id")
    async with state.lock:
        if int(chat_id) not in state.telegram_chats:
            state.telegram_chats[int(chat_id)] = {"chat_id": chat_id}
        state.telegram_chats[int(chat_id)]["active_thread_id"] = thread_id
        state._save()
    return {"saved": True, "chat_id": chat_id, "active_thread_id": thread_id}


@app.get("/api/telegram/messages")
async def get_telegram_messages(chat_id: Optional[int] = None, limit: int = 100):
    """Get saved Telegram messages"""
    messages = state.telegram_messages
    if chat_id:
        messages = [m for m in messages if m.get("chat_id") == chat_id]
    return messages[-limit:]


@app.get("/api/telegram/chats")
async def get_telegram_chats():
    """Get saved Telegram chats - from telegram_chats and chat_monitor_settings"""
    # Combine chats from both sources
    all_chats = {}
    
    # Add from telegram_chats
    for chat_id, chat in state.telegram_chats.items():
        all_chats[int(chat_id)] = chat
    
    # Add from chat_monitor_settings (if not already present)
    for chat_id, settings in state.chat_monitor_settings.items():
        if int(chat_id) not in all_chats:
            all_chats[int(chat_id)] = {
                "chat_id": settings.chat_id,
                "title": settings.chat_title,
                "type": settings.chat_type
            }
    
    return list(all_chats.values())


# ==================== CHAT MONITOR SETTINGS API ====================

@app.get("/api/chat-monitor")
async def get_chat_monitor_settings():
    """Get all chat monitor settings"""
    return [s.model_dump() for s in state.chat_monitor_settings.values()]


@app.get("/api/chat-monitor/{chat_id}")
async def get_chat_monitor_setting(chat_id: int):
    """Get monitor settings for a specific chat"""
    if chat_id in state.chat_monitor_settings:
        return state.chat_monitor_settings[chat_id].model_dump()
    return None


class ChatMonitorSettingsUpdate(BaseModel):
    chat_title: Optional[str] = None
    chat_type: Optional[str] = None
    enabled: Optional[bool] = None
    actions: Optional[List[str]] = None
    action_ratios: Optional[Dict[str, int]] = None  # {"view": 100, "like": 50}
    accounts_count: Optional[int] = None
    accounts_mode: Optional[str] = None
    delay_min: Optional[int] = None
    delay_max: Optional[int] = None
    filter_keywords: Optional[List[str]] = None
    filter_exclude: Optional[List[str]] = None
    filter_thread_ids: Optional[List[int]] = None
    filter_from_users: Optional[List[str]] = None
    max_links_per_hour: Optional[int] = None
    max_links_per_day: Optional[int] = None


@app.post("/api/chat-monitor/{chat_id}")
async def create_or_update_chat_monitor(chat_id: int, settings: ChatMonitorSettingsUpdate):
    """Create or update monitor settings for a chat"""
    async with state.lock:
        if chat_id in state.chat_monitor_settings:
            # Update existing
            existing = state.chat_monitor_settings[chat_id]
            update_data = settings.model_dump(exclude_unset=True)
            for key, value in update_data.items():
                setattr(existing, key, value)
        else:
            # Create new
            new_settings = ChatMonitorSettings(
                chat_id=chat_id,
                chat_title=settings.chat_title or f"Chat {chat_id}",
                chat_type=settings.chat_type or "group",
                enabled=settings.enabled if settings.enabled is not None else True,
                actions=settings.actions or ["like"],
                action_ratios=settings.action_ratios or {"view": 100, "like": 100},
                accounts_count=settings.accounts_count or 5,
                accounts_mode=settings.accounts_mode or "random",
                delay_min=settings.delay_min or 5,
                delay_max=settings.delay_max or 30,
                filter_keywords=settings.filter_keywords or [],
                filter_exclude=settings.filter_exclude or [],
                filter_thread_ids=settings.filter_thread_ids or [],
                filter_from_users=settings.filter_from_users or [],
                max_links_per_hour=settings.max_links_per_hour or 10,
                max_links_per_day=settings.max_links_per_day or 50,
            )
            state.chat_monitor_settings[chat_id] = new_settings
        state._save()
    return state.chat_monitor_settings[chat_id].model_dump()


@app.delete("/api/chat-monitor/{chat_id}")
async def delete_chat_monitor(chat_id: int):
    """Delete monitor settings for a chat"""
    async with state.lock:
        if chat_id in state.chat_monitor_settings:
            del state.chat_monitor_settings[chat_id]
            state._save()
            return {"status": "deleted"}
    return {"status": "not_found"}


@app.post("/api/chat-monitor/{chat_id}/toggle")
async def toggle_chat_monitor(chat_id: int):
    """Toggle monitoring on/off for a chat"""
    async with state.lock:
        if chat_id in state.chat_monitor_settings:
            state.chat_monitor_settings[chat_id].enabled = not state.chat_monitor_settings[chat_id].enabled
            state._save()
            return {"enabled": state.chat_monitor_settings[chat_id].enabled}
    return {"error": "Chat not found"}


@app.post("/api/chat-monitor/{chat_id}/increment-counter")
async def increment_chat_monitor_counter(chat_id: int):
    """Increment the links processed counter for a chat"""
    from datetime import date
    async with state.lock:
        if chat_id in state.chat_monitor_settings:
            settings = state.chat_monitor_settings[chat_id]
            today = date.today().isoformat()
            
            # Reset daily counter if new day
            if settings.last_reset_date != today:
                settings.links_processed_today = 0
                settings.last_reset_date = today
            
            settings.links_processed_today += 1
            settings.links_processed_total += 1
            settings.last_link_at = datetime.now().isoformat()
            state._save()
            return {
                "links_processed_today": settings.links_processed_today,
                "links_processed_total": settings.links_processed_total
            }
    return {"error": "Chat not found"}


# ==================== END CHAT MONITOR SETTINGS API ====================


# ==================== END NEW EXECUTION SYSTEM API ====================


# Custom logging handler for GUI console
class GuiLoggingHandler(logging.Handler):
    """Send logs to GUI console"""
    def __init__(self, gui_app):
        super().__init__()
        self.gui_app = gui_app
    
    def emit(self, record):
        try:
            msg = self.format(record)
            if self.gui_app and self.gui_app.console_text:
                self.gui_app._console_log(msg)
        except Exception:
            pass


class GuiApp:
    def __init__(self, root: "tk.Tk", server_url: str = "http://localhost:8000") -> None:
        self.root = root
        self.root.title("Plagin Farm X - Python Manager")
        self.server_url = tk.StringVar(value=server_url)
        self.nickname = tk.StringVar(value="@agent-001")
        self.account_hash = tk.StringVar(value=compute_hash("@agent-001"))
        self.url = tk.StringVar(value="https://x.com/post/123")
        self.view_count = tk.IntVar(value=5)
        self.like_count = tk.IntVar(value=0)
        self.wait_min = tk.IntVar(value=3)
        self.wait_max = tk.IntVar(value=7)
        self.batch_size = tk.IntVar(value=5)
        self.status_label = tk.StringVar(value="status: idle")
        
        # Set global GUI app reference for logging
        global _gui_app
        _gui_app = self
        
        # Console widget (embedded tab)
        self.console_text = None
        self.executor = concurrent.futures.ThreadPoolExecutor(max_workers=4)
        
        # Async event loop for non-blocking API calls
        self._async_loop = asyncio.new_event_loop()
        self._async_thread = threading.Thread(target=self._run_async_loop, daemon=True)
        self._async_thread.start()
        self._aiohttp_session: Optional[aiohttp.ClientSession] = None

        self._build_ui()
        self._connect_log_ws()
        self._schedule_status()
    
    def _run_async_loop(self):
        """Run async event loop in background thread"""
        asyncio.set_event_loop(self._async_loop)
        self._async_loop.run_forever()
    
    def _get_aiohttp_session(self) -> aiohttp.ClientSession:
        """Get or create aiohttp session (must be called from async context)"""
        if self._aiohttp_session is None or self._aiohttp_session.closed:
            timeout = aiohttp.ClientTimeout(total=30)
            self._aiohttp_session = aiohttp.ClientSession(timeout=timeout)
        return self._aiohttp_session
    
    async def _async_get(self, url: str, timeout: int = 15) -> Optional[dict]:
        """Async GET request"""
        try:
            session = self._get_aiohttp_session()
            async with session.get(url, timeout=aiohttp.ClientTimeout(total=timeout)) as resp:
                if resp.status == 200:
                    return await resp.json()
        except asyncio.TimeoutError:
            self._log(f"Async GET timeout: {url}")
        except Exception as e:
            self._log(f"Async GET error {url}: {e}")
        return None
    
    async def _async_post(self, url: str, data: dict = None, timeout: int = 15) -> Optional[dict]:
        """Async POST request"""
        try:
            session = self._get_aiohttp_session()
            async with session.post(url, json=data, timeout=aiohttp.ClientTimeout(total=timeout)) as resp:
                if resp.status == 200:
                    return await resp.json()
                else:
                    text = await resp.text()
                    self._log(f"Async POST failed {resp.status}: {text[:100]}")
        except asyncio.TimeoutError:
            self._log(f"Async POST timeout: {url}")
        except Exception as e:
            self._log(f"Async POST error {url}: {e}")
        return None
    
    async def _async_patch(self, url: str, data: dict = None, timeout: int = 15) -> Optional[dict]:
        """Async PATCH request"""
        try:
            session = self._get_aiohttp_session()
            async with session.patch(url, json=data, timeout=aiohttp.ClientTimeout(total=timeout)) as resp:
                if resp.status == 200:
                    return await resp.json()
        except asyncio.TimeoutError:
            self._log(f"Async PATCH timeout: {url}")
        except Exception as e:
            self._log(f"Async PATCH error {url}: {e}")
        return None
    
    async def _async_delete(self, url: str, timeout: int = 15) -> bool:
        """Async DELETE request"""
        try:
            session = self._get_aiohttp_session()
            async with session.delete(url, timeout=aiohttp.ClientTimeout(total=timeout)) as resp:
                return resp.status == 200
        except asyncio.TimeoutError:
            self._log(f"Async DELETE timeout: {url}")
        except Exception as e:
            self._log(f"Async DELETE error {url}: {e}")
        return False
    
    def _run_async(self, coro, callback=None):
        """Run async coroutine in background thread and optionally call callback with result on main thread"""
        def done_callback(future):
            try:
                result = future.result()
                if callback:
                    self.root.after(0, lambda: callback(result))
            except Exception as e:
                self._log(f"Async task error: {e}")
        
        future = asyncio.run_coroutine_threadsafe(coro, self._async_loop)
        if callback:
            future.add_done_callback(done_callback)
        return future

    def _build_ui(self) -> None:
        notebook = ttk.Notebook(self.root)
        notebook.grid(row=0, column=0, sticky="nsew")
        self.root.columnconfigure(0, weight=1)
        self.root.rowconfigure(0, weight=1)

        # Accounts tab
        acc_tab = ttk.Frame(notebook, padding=10)
        notebook.add(acc_tab, text="Accounts")

        ttk.Label(acc_tab, text="Server URL").grid(row=0, column=0, sticky="w")
        ttk.Entry(acc_tab, textvariable=self.server_url, width=40).grid(row=0, column=1, sticky="we", pady=2)

        ttk.Label(acc_tab, text="Nickname or Hash").grid(row=1, column=0, sticky="w")
        nick_entry = ttk.Entry(acc_tab, textvariable=self.nickname, width=64)
        nick_entry.grid(row=1, column=1, sticky="we", pady=2)
        nick_entry.bind("<KeyRelease>", lambda _: self._update_hash())

        ttk.Label(acc_tab, text="Account Hash").grid(row=2, column=0, sticky="w")
        hash_entry = ttk.Entry(acc_tab, textvariable=self.account_hash, width=64)
        hash_entry.grid(row=2, column=1, sticky="we", pady=2)

        ttk.Button(acc_tab, text="Register Account", command=self.register_account).grid(row=3, column=1, sticky="w", pady=4)

        ttk.Button(acc_tab, text="Refresh Accounts", command=self.refresh_accounts).grid(row=3, column=0, sticky="w", pady=4)

        acc_btn_frame = ttk.Frame(acc_tab)
        acc_btn_frame.grid(row=4, column=0, columnspan=2, sticky="w", pady=2)
        ttk.Button(acc_btn_frame, text="Delete Selected", command=self.delete_account).grid(row=0, column=0, padx=2)
        ttk.Button(acc_btn_frame, text="Set Active", command=lambda: self.set_account_status("active")).grid(row=0, column=1, padx=2)
        ttk.Button(acc_btn_frame, text="Set Banned", command=lambda: self.set_account_status("banned")).grid(row=0, column=2, padx=2)

        self.accounts_list = tk.Listbox(acc_tab, height=8) if tk else None
        if self.accounts_list:
            self.accounts_list.grid(row=5, column=0, columnspan=2, sticky="nsew", pady=4)
            self.accounts_list.bind("<Double-1>", self._on_account_double_click)
            acc_tab.rowconfigure(5, weight=1)

        # Tasks tab
        task_tab = ttk.Frame(notebook, padding=10)
        notebook.add(task_tab, text="Tasks")

        ttk.Label(task_tab, text="Target URL").grid(row=0, column=0, sticky="w")
        ttk.Entry(task_tab, textvariable=self.url, width=60).grid(row=0, column=1, sticky="we", pady=2)

        row = 1
        ttk.Label(task_tab, text="VIEW count").grid(row=row, column=0, sticky="w")
        ttk.Entry(task_tab, textvariable=self.view_count, width=10).grid(row=row, column=1, sticky="w", pady=2)
        row += 1

        ttk.Label(task_tab, text="LIKE count").grid(row=row, column=0, sticky="w")
        ttk.Entry(task_tab, textvariable=self.like_count, width=10).grid(row=row, column=1, sticky="w", pady=2)
        row += 1

        ttk.Label(task_tab, text="Wait min-max (sec)").grid(row=row, column=0, sticky="w")
        wait_frame = ttk.Frame(task_tab)
        wait_frame.grid(row=row, column=1, sticky="w", pady=2)
        ttk.Entry(wait_frame, textvariable=self.wait_min, width=6).grid(row=0, column=0)
        ttk.Label(wait_frame, text="-").grid(row=0, column=1)
        ttk.Entry(wait_frame, textvariable=self.wait_max, width=6).grid(row=0, column=2)
        row += 1

        ttk.Label(task_tab, text="Batch size").grid(row=row, column=0, sticky="w")
        ttk.Entry(task_tab, textvariable=self.batch_size, width=10).grid(row=row, column=1, sticky="w", pady=2)
        row += 1

        # Account selection for targeting specific agents
        ttk.Label(task_tab, text="Assign to accounts (Ctrl+click)").grid(row=row, column=0, sticky="nw")
        acc_frame = ttk.Frame(task_tab)
        acc_frame.grid(row=row, column=1, sticky="we", pady=2)
        self.task_accounts_list = tk.Listbox(acc_frame, height=4, selectmode="multiple", exportselection=False) if tk else None
        if self.task_accounts_list:
            self.task_accounts_list.pack(side="left", fill="x", expand=True)
        ttk.Button(acc_frame, text="Refresh", command=self._refresh_task_accounts).pack(side="left", padx=4)
        row += 1

        ttk.Button(task_tab, text="Create Task", command=self.create_task).grid(row=row, column=1, sticky="w", pady=6)
        ttk.Button(task_tab, text="Refresh Tasks", command=self.refresh_tasks).grid(row=row, column=0, sticky="w", pady=6)
        row += 1

        self.tasks_list = tk.Listbox(task_tab, height=8) if tk else None
        if self.tasks_list:
            self.tasks_list.grid(row=row, column=0, columnspan=2, sticky="nsew", pady=4)
            task_tab.rowconfigure(row, weight=1)
        row += 1
        ttk.Button(task_tab, text="Delete Selected Task", command=self.delete_task).grid(row=row, column=0, sticky="w", pady=4)

        # Executions tab
        exec_tab = ttk.Frame(notebook, padding=10)
        notebook.add(exec_tab, text="Executions")
        ttk.Button(exec_tab, text="Refresh Executions", command=self.refresh_executions).grid(row=0, column=0, sticky="w", pady=4)
        self.exec_list = tk.Listbox(exec_tab, height=12, width=100) if tk else None
        if self.exec_list:
            self.exec_list.grid(row=1, column=0, sticky="nsew", pady=4)
            exec_tab.rowconfigure(1, weight=1)
            exec_tab.columnconfigure(0, weight=1)

        # Agents tab (connected)
        agents_tab = ttk.Frame(notebook, padding=10)
        notebook.add(agents_tab, text="Agents")
        ttk.Button(agents_tab, text="Refresh Connected", command=self.refresh_agents).grid(row=0, column=0, sticky="w", pady=4)
        self.agents_online_list = tk.Listbox(agents_tab, height=10) if tk else None
        if self.agents_online_list:
            self.agents_online_list.grid(row=1, column=0, sticky="nsew", pady=4)
            agents_tab.rowconfigure(1, weight=1)
            agents_tab.columnconfigure(0, weight=1)

        # Logs tab (manager logs)
        log_tab = ttk.Frame(notebook, padding=10)
        notebook.add(log_tab, text="Logs")
        self.log_box = tk.Text(
            log_tab,
            height=18,
            width=90,
            bg="#0b0b0b",
            fg="#00ff66",
            insertbackground="#00ff66",
            font=("Courier New", 9),
            cursor="arrow"
        ) if tk else None
        if self.log_box:
            self.log_box.grid(row=0, column=0, sticky="nsew")
            # Allow copy but prevent editing
            self.log_box.bind("<Key>", lambda e: "break" if e.keysym not in ("c", "C", "Control_L", "Control_R") and not (e.state & 4) else None)
            # Add scrollbar
            log_scroll = ttk.Scrollbar(log_tab, command=self.log_box.yview)
            log_scroll.grid(row=0, column=1, sticky="ns")
            self.log_box.config(yscrollcommand=log_scroll.set)
            log_tab.rowconfigure(0, weight=1)
            log_tab.columnconfigure(0, weight=1)

        # Console tab (server stream via WS)
        console_tab = ttk.Frame(notebook, padding=10)
        notebook.add(console_tab, text="Console")
        self.console_text = scrolledtext.ScrolledText(
            console_tab,
            height=18,
            width=100,
            bg="#0b0b0b",
            fg="#00ff66",
            insertbackground="#00ff66",
            font=("Courier New", 9),
            cursor="arrow"
        ) if tk else None
        if self.console_text:
            self.console_text.grid(row=0, column=0, sticky="nsew")
            # Allow copy (Ctrl+C) but prevent editing
            self.console_text.bind("<Key>", lambda e: "break" if e.keysym not in ("c", "C", "Control_L", "Control_R") and not (e.state & 4) else None)
            console_tab.rowconfigure(0, weight=1)
            console_tab.columnconfigure(0, weight=1)

        # AdsPower Profiles tab
        ads_tab = ttk.Frame(notebook, padding=10)
        notebook.add(ads_tab, text="AdsPower")
        
        ttk.Label(ads_tab, text="AdsPower Profile Sync", font=("", 12, "bold")).grid(row=0, column=0, columnspan=2, sticky="w", pady=4)
        
        btn_frame = ttk.Frame(ads_tab)
        btn_frame.grid(row=1, column=0, columnspan=2, sticky="w", pady=4)
        ttk.Button(btn_frame, text="List Profiles", command=self.list_adspower_profiles).grid(row=0, column=0, padx=2)
        self.sync_btn = ttk.Button(btn_frame, text="Sync All", command=lambda: self.sync_adspower_profiles(skip_disabled=False))
        self.sync_btn.grid(row=0, column=1, padx=2)
        self.sync_active_btn = ttk.Button(btn_frame, text="Sync Active Only", command=lambda: self.sync_adspower_profiles(skip_disabled=True))
        self.sync_active_btn.grid(row=0, column=2, padx=2)
        
        # Progress bar
        self.sync_progress = ttk.Progressbar(ads_tab, mode='determinate', length=400) if tk else None
        if self.sync_progress:
            self.sync_progress.grid(row=2, column=0, columnspan=2, sticky="we", pady=4)
        
        # Status label for sync
        self.sync_status_label = tk.StringVar(value="Ready")
        ttk.Label(ads_tab, textvariable=self.sync_status_label).grid(row=3, column=0, columnspan=2, sticky="w", pady=2)
        
        self.ads_profiles_list = tk.Listbox(ads_tab, height=8, width=100) if tk else None
        if self.ads_profiles_list:
            self.ads_profiles_list.grid(row=4, column=0, columnspan=2, sticky="nsew", pady=4)
            ads_tab.rowconfigure(4, weight=1)
            ads_tab.columnconfigure(0, weight=1)

        # === Bulk Proxy Update Section ===
        ttk.Separator(ads_tab, orient="horizontal").grid(row=5, column=0, columnspan=2, sticky="ew", pady=10)
        
        ttk.Label(ads_tab, text="🔄 Bulk Proxy Update", font=("", 12, "bold")).grid(row=6, column=0, columnspan=2, sticky="w", pady=4)
        ttk.Label(ads_tab, text="Paste proxies below (one per line). Profile 1 → Line 1, Profile 2 → Line 2, etc.", foreground="gray").grid(row=7, column=0, columnspan=2, sticky="w")
        ttk.Label(ads_tab, text="Formats: host:port:user:pass | socks5://user:pass@host:port | host:port", foreground="gray").grid(row=8, column=0, columnspan=2, sticky="w")
        
        # Proxy text area
        proxy_frame = ttk.Frame(ads_tab)
        proxy_frame.grid(row=9, column=0, columnspan=2, sticky="nsew", pady=4)
        
        self.proxy_text = tk.Text(proxy_frame, height=8, width=80) if tk else None
        proxy_scrollbar = ttk.Scrollbar(proxy_frame, orient="vertical")
        if self.proxy_text:
            self.proxy_text.grid(row=0, column=0, sticky="nsew")
            proxy_scrollbar.grid(row=0, column=1, sticky="ns")
            self.proxy_text.config(yscrollcommand=proxy_scrollbar.set)
            proxy_scrollbar.config(command=self.proxy_text.yview)
            proxy_frame.rowconfigure(0, weight=1)
            proxy_frame.columnconfigure(0, weight=1)
        
        # Proxy update buttons
        proxy_btn_frame = ttk.Frame(ads_tab)
        proxy_btn_frame.grid(row=10, column=0, columnspan=2, sticky="w", pady=4)
        
        self.proxy_update_btn = ttk.Button(proxy_btn_frame, text="📤 Apply Proxies to All Profiles", command=self._bulk_update_proxies)
        self.proxy_update_btn.grid(row=0, column=0, padx=2)
        
        ttk.Button(proxy_btn_frame, text="📋 Load from File", command=self._load_proxies_from_file).grid(row=0, column=1, padx=2)
        ttk.Button(proxy_btn_frame, text="🚫 Clear All Proxies", command=self._clear_all_proxies).grid(row=0, column=2, padx=2)
        
        # Proxy update progress
        self.proxy_progress = ttk.Progressbar(ads_tab, mode='determinate', length=400) if tk else None
        if self.proxy_progress:
            self.proxy_progress.grid(row=11, column=0, columnspan=2, sticky="we", pady=4)
        
        self.proxy_status_label = tk.StringVar(value="")
        ttk.Label(ads_tab, textvariable=self.proxy_status_label).grid(row=12, column=0, columnspan=2, sticky="w", pady=2)
        
        # Make rows expandable
        ads_tab.rowconfigure(9, weight=1)

        # Telegram tab
        self._build_telegram_tab(notebook)

        # Presets tab
        self._build_presets_tab(notebook)
        
        # Link Executions tab
        self._build_executions_tab(notebook)
        
        # Settings tab
        self._build_settings_tab(notebook)

        # Status line
        status_frame = ttk.Frame(self.root, padding=6)
        status_frame.grid(row=1, column=0, sticky="we")
        ttk.Label(status_frame, textvariable=self.status_label).grid(row=0, column=0, sticky="w")
        self.root.rowconfigure(1, weight=0)
        
        # Add context menus for copy (done after all widgets created)
        self._setup_copy_menus()

    def _update_hash(self) -> None:
        """If nickname looks like SHA-256 hash (64 hex), use as-is. Otherwise compute."""
        val = self.nickname.get().strip()
        # Check if it's already a 64-char hex string (SHA-256)
        if len(val) == 64:
            try:
                int(val, 16)  # valid hex?
                self.account_hash.set(val)
                return
            except ValueError:
                pass
        self.account_hash.set(compute_hash(val))

    def _add_copy_menu(self, widget) -> None:
        """Add right-click context menu with Copy option to a text widget"""
        menu = tk.Menu(widget, tearoff=0)
        menu.add_command(label="Copy", command=lambda: self._copy_selection(widget))
        menu.add_command(label="Select All", command=lambda: widget.tag_add("sel", "1.0", "end"))
        menu.add_separator()
        menu.add_command(label="Clear", command=lambda: self._clear_text_widget(widget))
        
        def show_menu(event):
            try:
                menu.tk_popup(event.x_root, event.y_root)
            finally:
                menu.grab_release()
        
        widget.bind("<Button-3>", show_menu)
    
    def _setup_copy_menus(self) -> None:
        """Setup copy context menus for text widgets after they're created"""
        if self.log_box:
            self._add_copy_menu(self.log_box)
        if self.console_text:
            self._add_copy_menu(self.console_text)
    
    def _copy_selection(self, widget) -> None:
        """Copy selected text from widget to clipboard"""
        try:
            selected = widget.get("sel.first", "sel.last")
            self.root.clipboard_clear()
            self.root.clipboard_append(selected)
        except tk.TclError:
            pass  # No selection
    
    def _clear_text_widget(self, widget) -> None:
        """Clear text widget content"""
        widget.delete("1.0", "end")

    def _log(self, msg: str) -> None:
        """Log to log window with batching for UI performance"""
        if not self.log_box:
            return
        
        # Batch multiple log messages to reduce UI updates
        if not hasattr(self, '_log_buffer'):
            self._log_buffer = []
            self._log_flush_scheduled = False
        
        self._log_buffer.append(msg)
        
        # Schedule flush if not already scheduled
        if not self._log_flush_scheduled:
            self._log_flush_scheduled = True
            self.root.after(50, self._flush_log_buffer)  # 50ms batching
    
    def _flush_log_buffer(self) -> None:
        """Flush log buffer to UI"""
        if not self.log_box or not hasattr(self, '_log_buffer'):
            return
        
        self._log_flush_scheduled = False
        
        if not self._log_buffer:
            return
        
        # Join all buffered messages
        text = "\n".join(self._log_buffer) + "\n"
        self._log_buffer.clear()
        
        # Insert and scroll in one operation
        self.log_box.insert("end", text)
        self.log_box.see("end")

    def _run_bg(self, fn, *args, **kwargs):
        self.executor.submit(fn, *args, **kwargs)

    def _safe_request_sync(self, method: str, path: str, json: Optional[dict] = None) -> Optional[requests.Response]:
        try:
            resp = requests.request(method, self.server_url.get().rstrip("/") + path, json=json, timeout=15)
            return resp
        except Exception as exc:  # noqa: BLE001
            self._set_status(f"status: error {exc}")
            self._log(f"ERR {method} {path}: {exc}")
            return None

    def _set_status(self, text: str) -> None:
        self.root.after(0, lambda: self.status_label.set(text))

    def register_account(self) -> None:
        # If nickname is 64 hex chars, use as hash directly (skip nickname field in payload)
        nick_val = self.nickname.get().strip()
        hash_val = self.account_hash.get().strip()
        
        # Determine nickname to send
        if len(nick_val) == 64:
            try:
                int(nick_val, 16)
                # It's a raw hash, don't send nickname
                payload = {"account_hash": hash_val, "nickname": None}
            except ValueError:
                payload = {"account_hash": hash_val, "nickname": nick_val}
        else:
            payload = {"account_hash": hash_val, "nickname": nick_val}

        def job():
            resp = self._safe_request_sync("POST", "/api/accounts", json=payload)
            if not resp:
                return
            if resp.ok:
                self._set_status("status: account registered")
                self._log(f"Account registered: {payload['account_hash'][:16]}...")
                # Auto-refresh lists
                self.refresh_accounts()
                self._refresh_task_accounts()
            else:
                self._set_status(f"status: account error {resp.status_code}")
                self._log(f"Account error: {resp.text}")

        self._run_bg(job)

    def refresh_accounts(self) -> None:
        def job():
            resp = self._safe_request_sync("GET", "/api/accounts")
            if resp and resp.ok and self.accounts_list:
                data = resp.json()
                self.root.after(0, lambda: self._fill_accounts(data))
        self._run_bg(job)

    def _fill_accounts(self, data: List[dict]) -> None:
        if not self.accounts_list:
            return
        self.accounts_list.delete(0, "end")
        for acc in data:
            status = acc.get('status', '')
            text = f"{acc.get('nickname') or ''} {acc.get('account_hash')} ({status})"
            self.accounts_list.insert("end", text)
            # Color disabled/banned accounts red
            if status in ("disabled", "banned"):
                idx = self.accounts_list.size() - 1
                self.accounts_list.itemconfig(idx, fg="red")

    def _refresh_task_accounts(self) -> None:
        """Refresh account list in Tasks tab for task assignment."""
        def job():
            resp = self._safe_request_sync("GET", "/api/accounts")
            if resp and resp.ok and self.task_accounts_list:
                data = resp.json()
                self.root.after(0, lambda: self._fill_task_accounts(data))
        self._run_bg(job)

    def _fill_task_accounts(self, data: List[dict]) -> None:
        if not self.task_accounts_list:
            return
        self.task_accounts_list.delete(0, "end")
        for acc in data:
            nick = acc.get("nickname") or ""
            h = acc.get("account_hash", "")[:8]
            status = acc.get("status", "")
            self.task_accounts_list.insert("end", f"{nick} | {h} | {status}")
            # Color disabled/banned accounts red
            if status in ("disabled", "banned"):
                idx = self.task_accounts_list.size() - 1
                self.task_accounts_list.itemconfig(idx, fg="red")

    def _get_selected_account_hash(self) -> Optional[str]:
        if not self.accounts_list:
            return None
        sel = self.accounts_list.curselection()
        if not sel:
            return None
        line = self.accounts_list.get(sel[0])
        parts = line.split()
        if len(parts) >= 2:
            return parts[1]  # hash is second token
        return None

    def delete_account(self) -> None:
        h = self._get_selected_account_hash()
        if not h:
            messagebox.showwarning("Select", "Select account first")
            return
        def job():
            resp = self._safe_request_sync("DELETE", f"/api/accounts/{h}")
            if resp and resp.ok:
                self._log(f"Deleted account {h}")
                self.refresh_accounts()
        self._run_bg(job)

    def set_account_status(self, status: str) -> None:
        h = self._get_selected_account_hash()
        if not h:
            messagebox.showwarning("Select", "Select account first")
            return
        def job():
            resp = self._safe_request_sync("PATCH", f"/api/accounts/{h}/status", json={"status": status})
            if resp and resp.ok:
                self._log(f"Account {h} set to {status}")
                self.refresh_accounts()
        self._run_bg(job)

    def _on_account_double_click(self, event) -> None:
        """Handle double-click on account to open edit dialog"""
        h = self._get_selected_account_hash()
        if not h:
            return
        self._open_edit_account_dialog(h)

    def _open_edit_account_dialog(self, account_hash: str) -> None:
        """Open dialog to edit account details"""
        # Fetch account data via API
        try:
            resp = requests.get(f"{self.server_url.get().rstrip('/')}/api/accounts/{account_hash}", timeout=15)
            if not resp.ok:
                messagebox.showerror("Error", f"Account not found: {account_hash[:8]}")
                return
            acc_data = resp.json()
            if isinstance(acc_data, tuple) or acc_data.get("error"):
                messagebox.showerror("Error", f"Account not found: {account_hash[:8]}")
                return
        except Exception as e:
            messagebox.showerror("Error", f"Failed to fetch account: {e}")
            return
        
        # Create edit dialog
        dialog = tk.Toplevel(self.root)
        dialog.title(f"Edit Account: {acc_data.get('nickname', account_hash[:8])}")
        dialog.geometry("450x350")
        dialog.transient(self.root)
        dialog.grab_set()
        
        # Variables for fields
        var_nickname = tk.StringVar(value=acc_data.get("nickname") or "")
        var_status = tk.StringVar(value=acc_data.get("status") or "active")
        var_adspower_id = tk.StringVar(value=acc_data.get("adspower_profile_id") or "")
        var_profile_num = tk.StringVar(value=str(acc_data.get("profile_number") or ""))
        
        # Form fields
        frame = ttk.Frame(dialog, padding=15)
        frame.pack(fill="both", expand=True)
        
        row = 0
        ttk.Label(frame, text="Account Hash:").grid(row=row, column=0, sticky="w", pady=3)
        hash_entry = ttk.Entry(frame, width=50)
        hash_entry.insert(0, account_hash)
        hash_entry.config(state="readonly")
        hash_entry.grid(row=row, column=1, sticky="we", pady=3)
        row += 1
        
        ttk.Label(frame, text="Nickname:").grid(row=row, column=0, sticky="w", pady=3)
        ttk.Entry(frame, textvariable=var_nickname, width=50).grid(row=row, column=1, sticky="we", pady=3)
        row += 1
        
        ttk.Label(frame, text="Status:").grid(row=row, column=0, sticky="w", pady=3)
        status_combo = ttk.Combobox(frame, textvariable=var_status, values=["active", "disabled", "banned", "suspended"], width=47)
        status_combo.grid(row=row, column=1, sticky="we", pady=3)
        row += 1
        
        ttk.Label(frame, text="AdsPower Profile ID:").grid(row=row, column=0, sticky="w", pady=3)
        ttk.Entry(frame, textvariable=var_adspower_id, width=50).grid(row=row, column=1, sticky="we", pady=3)
        row += 1
        
        ttk.Label(frame, text="Profile Number:").grid(row=row, column=0, sticky="w", pady=3)
        ttk.Entry(frame, textvariable=var_profile_num, width=50).grid(row=row, column=1, sticky="we", pady=3)
        row += 1
        
        # Buttons
        btn_frame = ttk.Frame(frame)
        btn_frame.grid(row=row, column=0, columnspan=2, pady=20)
        
        def save_changes():
            # Prepare update payload
            profile_num = None
            try:
                if var_profile_num.get().strip():
                    profile_num = int(var_profile_num.get().strip())
            except ValueError:
                messagebox.showerror("Error", "Profile Number must be a number")
                return
            
            payload = {
                "nickname": var_nickname.get().strip() or None,
                "status": var_status.get(),
                "adspower_profile_id": var_adspower_id.get().strip() or None,
                "profile_number": profile_num
            }
            
            def job():
                resp = self._safe_request_sync("PUT", f"/api/accounts/{account_hash}", json=payload)
                if resp and resp.ok:
                    self._log(f"Account updated: {var_nickname.get()}")
                    self.refresh_accounts()
                    dialog.destroy()
                else:
                    err = resp.text if resp else "Request failed"
                    self.root.after(0, lambda: messagebox.showerror("Error", f"Failed to update: {err}"))
            
            self._run_bg(job)
        
        def delete_account():
            if messagebox.askyesno("Confirm Delete", f"Delete account {var_nickname.get()}?"):
                def job():
                    resp = self._safe_request_sync("DELETE", f"/api/accounts/{account_hash}")
                    if resp and resp.ok:
                        self._log(f"Account deleted: {var_nickname.get()}")
                        self.refresh_accounts()
                        dialog.destroy()
                self._run_bg(job)
        
        ttk.Button(btn_frame, text="💾 Save", command=save_changes).pack(side="left", padx=5)
        ttk.Button(btn_frame, text="🗑 Delete", command=delete_account).pack(side="left", padx=5)
        ttk.Button(btn_frame, text="Cancel", command=dialog.destroy).pack(side="left", padx=5)
        
        # Open AdsPower profile button
        row += 1
        def open_profile():
            pid = var_adspower_id.get().strip()
            if not pid:
                messagebox.showwarning("Warning", "No AdsPower Profile ID set")
                return
            def job():
                result = ads_client.start_profile(pid, open_tabs=1, visible=True)
                if result:
                    self._log(f"Opened AdsPower profile: {pid}")
                else:
                    self._log(f"Failed to open profile: {pid}")
            self._run_bg(job)
        
        ttk.Button(frame, text="🌐 Open in AdsPower", command=open_profile).grid(row=row, column=0, columnspan=2, pady=5)

    def create_task(self) -> None:
        actions: List[dict] = []
        if self.view_count.get() > 0:
            wait = [self.wait_min.get(), self.wait_max.get()] if self.wait_min.get() and self.wait_max.get() else None
            actions.append({"type": "VIEW", "count": self.view_count.get(), "wait": wait})
        if self.like_count.get() > 0:
            actions.append({"type": "LIKE", "count": self.like_count.get(), "selector": '[data-testid="like"]'})
        if not actions:
            messagebox.showwarning("Validation", "Set VIEW or LIKE count")
            return

        # Get selected account hashes
        assigned: List[str] = []
        if self.task_accounts_list:
            for idx in self.task_accounts_list.curselection():
                line = self.task_accounts_list.get(idx)
                # format: "nickname | hash[:8] | status"
                parts = line.split("|")
                if len(parts) >= 2:
                    h = parts[1].strip()
                    # find full hash from state
                    for acc in state.accounts.values():
                        if isinstance(acc, dict):
                            ah = acc.get("account_hash", "")
                        else:
                            ah = getattr(acc, "account_hash", "")
                        if ah.startswith(h):
                            assigned.append(ah)
                            break

        payload = {
            "url": self.url.get().strip(),
            "actions": actions,
            "batch_size": self.batch_size.get() or 5,
        }
        if assigned:
            payload["assigned_accounts"] = assigned

        def job():
            resp = self._safe_request_sync("POST", "/api/tasks", json=payload)
            if not resp:
                return
            if resp.ok:
                self._set_status("status: task created")
                self._log(f"Task created for {payload['url']}")
            else:
                self._set_status(f"status: task error {resp.status_code}")
                self._log(f"Task error: {resp.text}")

        self._run_bg(job)

    def refresh_tasks(self) -> None:
        def job():
            resp = self._safe_request_sync("GET", "/api/tasks")
            if resp and resp.ok and self.tasks_list:
                data = resp.json()
                self.root.after(0, lambda: self._fill_tasks(data))
        self._run_bg(job)

    def _get_selected_task_id(self) -> Optional[str]:
        if not self.tasks_list:
            return None
        sel = self.tasks_list.curselection()
        if not sel:
            return None
        line = self.tasks_list.get(sel[0])
        return line.split("|")[0].strip()  # id[:6]

    def delete_task(self) -> None:
        tid = self._get_selected_task_id()
        if not tid:
            messagebox.showwarning("Select", "Select task first")
            return
        # tid is truncated; we need full id — fetch from server
        def job():
            resp = self._safe_request_sync("GET", "/api/tasks")
            if not resp or not resp.ok:
                return
            tasks = resp.json()
            full_id = next((t["id"] for t in tasks if t["id"].startswith(tid)), None)
            if not full_id:
                self._log(f"Task {tid} not found")
                return
            resp2 = self._safe_request_sync("DELETE", f"/api/tasks/{full_id}")
            if resp2 and resp2.ok:
                self._log(f"Deleted task {full_id}")
                self.refresh_tasks()
        self._run_bg(job)

    def _fill_tasks(self, data: List[dict]) -> None:
        if not self.tasks_list:
            return
        self.tasks_list.delete(0, "end")
        for task in data:
            assigned = task.get("assigned_accounts") or []
            assigned_str = f" [{len(assigned)} acc]" if assigned else " [all]"
            self.tasks_list.insert("end", f"{task.get('id')[:6]} | {task.get('status')}{assigned_str} | {task.get('url')}")

    def refresh_executions(self) -> None:
        def job():
            resp = self._safe_request_sync("GET", "/api/executions")
            if resp and resp.ok and self.exec_list:
                data = resp.json()
                self.root.after(0, lambda: self._fill_executions(data))
        self._run_bg(job)

    def _fill_executions(self, data: List[dict]) -> None:
        if not self.exec_list:
            return
        self.exec_list.delete(0, "end")
        for exe in data:
            line = f"{exe.get('id')[:6]} | {exe.get('status')} | {exe.get('action_type')} | agent:{(exe.get('account_hash') or '-')[:8]}"
            if exe.get('error'):
                line += f" | ERR: {exe.get('error')}"
            self.exec_list.insert("end", line)

    def refresh_agents(self) -> None:
        def job():
            resp = self._safe_request_sync("GET", "/api/agents")
            if resp and resp.ok and self.agents_online_list:
                data = resp.json()
                self.root.after(0, lambda: self._fill_agents_online(data))
        self._run_bg(job)

    def _fill_agents_online(self, data: List[str]) -> None:
        if not self.agents_online_list:
            return
        self.agents_online_list.delete(0, "end")
        for h in data:
            self.agents_online_list.insert("end", h)

    def _schedule_status(self) -> None:
        # Initial refresh on startup only (no periodic refresh)
        self.root.after(500, self._initial_refresh)
        self.root.after(1500, self._refresh_status_once)

    def _initial_refresh(self) -> None:
        """Load accounts and task accounts on startup."""
        self.refresh_accounts()
        self._refresh_task_accounts()
        self.refresh_agents()
        self.refresh_tasks()

    def _refresh_status_once(self) -> None:
        """Refresh status bar once (no auto-repeat)."""
        def job():
            resp = self._safe_request_sync("GET", "/")
            if resp and resp.ok:
                data = resp.json()
                self._set_status(
                    f"status: ok | accounts {data.get('accounts')} | tasks {data.get('tasks')} | queue {data.get('queue')} | agents {data.get('agents_online', 0)}"
                )
        self._run_bg(job)

    def list_adspower_profiles(self) -> None:
        """List all AdsPower profiles"""
        def job():
            resp = self._safe_request_sync("GET", "/api/adspower/profiles")
            if resp and resp.ok:
                profiles = resp.json()
                self.root.after(0, lambda: self._fill_adspower_profiles(profiles))
            else:
                self._log("Failed to list AdsPower profiles")
        self._run_bg(job)

    def _fill_adspower_profiles(self, profiles: List[dict]) -> None:
        if not self.ads_profiles_list:
            return
        self.ads_profiles_list.delete(0, "end")
        self._log(f"GUI received and displaying {len(profiles)} profiles")
        for prof in profiles:
            user_id = prof.get("user_id", "")
            name = prof.get("name", "")
            serial = prof.get("serial_number", "")
            self.ads_profiles_list.insert("end", f"{user_id} | {name} | Serial: {serial}")

    def _bulk_update_proxies(self) -> None:
        """Apply proxies from text area to AdsPower profiles in order"""
        def job():
            # Get proxy text
            proxy_text = self.proxy_text.get("1.0", "end").strip()
            if not proxy_text:
                self._log("⚠ No proxies entered. Paste proxy list first.")
                self.proxy_status_label.set("No proxies entered")
                return
            
            # Parse proxy lines
            proxy_lines = [line.strip() for line in proxy_text.split("\n") if line.strip()]
            if not proxy_lines:
                self._log("⚠ No valid proxy lines found")
                self.proxy_status_label.set("No valid proxies")
                return
            
            self._log(f"🔒 Starting proxy update for {len(proxy_lines)} proxies...")
            self.proxy_status_label.set("Fetching profiles...")
            self.root.update()
            
            try:
                # Get profiles using global client
                profiles = ads_client.list_profiles()
                if not profiles:
                    self._log("✗ Failed to fetch AdsPower profiles")
                    self.proxy_status_label.set("Failed to fetch profiles")
                    return
                
                # Sort profiles by serial_number
                profiles = sort_profiles(profiles)
                self._log(f"Found {len(profiles)} profiles")
                
                # Setup progress bar
                total_proxies = min(len(proxy_lines), len(profiles))
                if self.proxy_progress:
                    self.proxy_progress['maximum'] = total_proxies
                    self.proxy_progress['value'] = 0
                
                # Callback to update progress
                def progress_callback(current, total, name, success, message):
                    if self.proxy_progress:
                        self.proxy_progress['value'] = current
                    self.proxy_status_label.set(f"[{current}/{total}] {name}")
                    self.root.update()
                
                # Apply proxies using client method
                result = ads_client.bulk_update_proxies(profiles, proxy_lines, callback=progress_callback)
                
                # Update progress to 100%
                if self.proxy_progress:
                    self.proxy_progress['value'] = total_proxies
                
                # Log results
                success_count = result.get("success", 0)
                failed_count = result.get("failed", 0)
                skipped_count = result.get("skipped", 0)
                
                self._log(f"✓ Proxy update complete:")
                self._log(f"  • Updated: {success_count}")
                self._log(f"  • Failed: {failed_count}")
                self._log(f"  • Skipped: {skipped_count}")
                
                # Show failed details
                for detail in result.get("details", []):
                    if detail.get("status") == "failed":
                        self._log(f"  ✗ #{detail.get('serial')} {detail.get('name')}: {detail.get('message')}")
                
                status = f"Done: {success_count} updated, {failed_count} failed, {skipped_count} skipped"
                self.proxy_status_label.set(status)
                
            except Exception as e:
                self._log(f"✗ Error applying proxies: {e}")
                self.proxy_status_label.set(f"Error: {e}")
        
        self._run_bg(job)

    def _load_proxies_from_file(self) -> None:
        """Load proxies from a text file"""
        from tkinter import filedialog
        filepath = filedialog.askopenfilename(
            title="Select Proxy File",
            filetypes=[("Text files", "*.txt"), ("All files", "*.*")]
        )
        if filepath:
            try:
                with open(filepath, "r", encoding="utf-8") as f:
                    content = f.read()
                self.proxy_text.delete("1.0", "end")
                self.proxy_text.insert("1.0", content)
                lines = [l for l in content.split("\n") if l.strip()]
                self._log(f"✓ Loaded {len(lines)} proxies from {filepath}")
                self.proxy_status_label.set(f"Loaded {len(lines)} proxies")
            except Exception as e:
                self._log(f"✗ Failed to load proxies: {e}")
                self.proxy_status_label.set(f"Error loading file")

    def _clear_all_proxies(self) -> None:
        """Clear proxies from all AdsPower profiles"""
        from tkinter import messagebox
        if not messagebox.askyesno("Confirm", "This will remove proxies from ALL AdsPower profiles. Continue?"):
            return
        
        def job():
            self._log("🚫 Clearing all proxies from profiles...")
            self.proxy_status_label.set("Clearing proxies...")
            self.root.update()
            
            try:
                # Get profiles using global client
                profiles = ads_client.list_profiles()
                if not profiles:
                    self._log("✗ Failed to fetch profiles")
                    return
                
                profiles = sort_profiles(profiles)
                total = len(profiles)
                
                if self.proxy_progress:
                    self.proxy_progress['maximum'] = total
                    self.proxy_progress['value'] = 0
                
                cleared = 0
                failed = 0
                
                for i, profile in enumerate(profiles):
                    user_id = profile.get("user_id")
                    name = profile.get("name", user_id)
                    
                    self.proxy_status_label.set(f"[{i+1}/{total}] {name}")
                    if self.proxy_progress:
                        self.proxy_progress['value'] = i + 1
                    self.root.update()
                    
                    # Clear proxy by setting empty config
                    success = ads_client.update_profile_proxy(user_id, "")
                    if success:
                        cleared += 1
                    else:
                        failed += 1
                
                self._log(f"✓ Proxy clear complete: {cleared} cleared, {failed} failed")
                self.proxy_status_label.set(f"Cleared {cleared} profiles")
                
            except Exception as e:
                self._log(f"✗ Error clearing proxies: {e}")
                self.proxy_status_label.set(f"Error: {e}")
        
        self._run_bg(job)

    def sync_adspower_profiles(self, skip_disabled: bool = False) -> None:
        """Sync all AdsPower profiles synchronously with progress bar
        
        Args:
            skip_disabled: If True, skip profiles that are already marked as disabled in database
        """
        def job():
            mode_text = "ACTIVE ONLY" if skip_disabled else "ALL"
            self._log(f"=== Starting AdsPower profile sync ({mode_text}) ===")
            self.sync_btn.configure(state="disabled")
            self.sync_active_btn.configure(state="disabled")
            self.sync_status_label.set("Fetching profiles...")
            self.root.update()
            
            try:
                # Get profiles
                resp = self._safe_request_sync("GET", "/api/adspower/profiles")
                if not resp or not resp.ok:
                    self._log("✗ Failed to fetch profiles")
                    return
                
                profiles = sort_profiles(resp.json())
                total = len(profiles)
                self._log(f"Found {total} profiles to sync")
                
                # Get already synced profiles (by adspower_profile_id) and disabled profiles
                already_synced_ids = set()
                disabled_profile_ids = set()
                for acc in state.accounts.values():
                    pid = getattr(acc, 'adspower_profile_id', None) or (acc.get('adspower_profile_id') if isinstance(acc, dict) else None)
                    status = getattr(acc, 'status', None) or (acc.get('status') if isinstance(acc, dict) else None)
                    if pid:
                        already_synced_ids.add(pid)
                        if status == "disabled":
                            disabled_profile_ids.add(pid)
                
                self._log(f"Already synced: {len(already_synced_ids)} profiles")
                self._log(f"Disabled profiles: {len(disabled_profile_ids)}")
                
                # Setup progress bar
                if self.sync_progress:
                    self.sync_progress['maximum'] = total
                    self.sync_progress['value'] = 0
                
                synced = []
                skipped = []
                
                windows_ua = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/114.0.0.0 Safari/537.36"

                for idx, prof in enumerate(profiles, 1):
                    user_id = prof.get("user_id")
                    name = prof.get("name", "")
                    
                    # Update UI
                    status_text = f"[{idx}/{total}] {name}"
                    self.sync_status_label.set(status_text)
                    if self.sync_progress:
                        self.sync_progress['value'] = idx
                    self.root.update()
                    
                    # Skip disabled profiles if skip_disabled mode
                    if skip_disabled and user_id in disabled_profile_ids:
                        self._log(f"  ⏭ [{idx}/{total}] Skipping (DISABLED): {name}")
                        skipped.append({"user_id": user_id, "name": name, "reason": "disabled"})
                        continue
                    
                    # Skip already synced ACTIVE profiles (not disabled ones - they should be rescanned in Sync All mode)
                    if user_id in already_synced_ids and user_id not in disabled_profile_ids:
                        self._log(f"  ⏭ [{idx}/{total}] Skipping (already synced): {name}")
                        skipped.append({"user_id": user_id, "name": name, "reason": "already_synced"})
                        continue
                    
                    self._log(f"\n▶ [{idx}/{total}] Processing: {name} ({user_id})")
                    
                    # Force Windows OS and user-agent before start
                    try:
                        ads_client.update_profile(user_id, os="win", user_agent=windows_ua)
                        self._log("  ✓ Set OS=Windows and UA=Windows Chrome")
                    except Exception:
                        self._log("  ⚠ Failed to set OS/UA; continuing")
                    
                    # Start profile with visible browser
                    self._log("  ▶ Opening browser (visible)...")
                    self.root.update()
                    
                    start_result = None
                    if extension_path:
                        try:
                            paths = []
                            for part in [p.strip() for p in extension_path.replace(',', ';').split(';') if p.strip()]:
                                if os.path.isdir(part):
                                    paths.append(part)
                            ext_arg = ",".join(paths) if paths else None
                            launch_args = [f"--load-extension={ext_arg}"] if ext_arg else None
                            start_result = ads_client.start_profile_v2(user_id, launch_args=launch_args, open_tabs=1, visible=True)
                            if start_result and launch_args:
                                self._log(f"  ✓ Started via API v2 with extension(s): {ext_arg}")
                        except Exception as _:
                            pass
                    if not start_result:
                        start_result = ads_client.start_profile(user_id, open_tabs=1, visible=True)
                    if not start_result:
                        self._log("  ✗ Skipped - browser unavailable")
                        skipped.append({"user_id": user_id, "name": name, "reason": "browser_unavailable"})
                        continue

                    debug_port_raw = start_result.get("debug_port") if isinstance(start_result, dict) else None
                    debug_port = int(debug_port_raw) if debug_port_raw else None
                    
                    # Wait for browser
                    self._log("  ⏳ Waiting for browser (5s)...")
                    for i in range(5):
                        self.root.update()
                        import time
                        time.sleep(1)

                    # Extract Twitter nickname via Selenium (navigates to x.com/settings/profile)
                    # Use retry loop with max attempts to prevent infinite loops
                    profile_number = prof.get("serial_number")
                    nickname = None
                    max_extraction_attempts = 2
                    
                    for attempt in range(1, max_extraction_attempts + 1):
                        self._log(f"  🔍 Extracting Twitter nickname via Selenium (attempt {attempt}/{max_extraction_attempts})...")
                        self.root.update()
                        nickname = ads_client.extract_twitter_nickname_selenium(user_id, start_result)
                        
                        # Check if proxy was disabled and needs restart
                        if nickname == "__PROXY_DISABLED__" and attempt < max_extraction_attempts:
                            self._log(f"  🔄 Proxy disabled - restarting browser (attempt {attempt})...")
                            import time
                            time.sleep(5)  # Wait for browser to fully close
                            # Restart browser
                            start_result = ads_client.start_profile(user_id, open_tabs=1, visible=True)
                            if start_result:
                                self._log("  ⏳ Waiting for browser restart (7s)...")
                                for i in range(7):
                                    self.root.update()
                                    time.sleep(1)
                                continue  # Try again
                            else:
                                self._log("  ✗ Failed to restart browser")
                                nickname = None
                                break
                        elif nickname and nickname not in ("__PROXY_DISABLED__", "__SUSPENDED__", "__NOT_LOGGED_IN__"):
                            # Successfully extracted nickname
                            break
                        else:
                            # Got a definitive result (suspended, not logged in, or None) - don't retry
                            break
                    
                    # Check if account is suspended/locked
                    if nickname == "__SUSPENDED__":
                        self._log(f"  🚫 Account SUSPENDED/LOCKED - marking as disabled")
                        # Use user_id for hash (name might be empty)
                        account_hash = hashlib.sha256(user_id.lower().encode()).hexdigest()
                        profile_number = prof.get("serial_number")
                        # Register as disabled account
                        display_name = name if name else user_id
                        payload = {"account_hash": account_hash, "nickname": display_name, 
                                  "adspower_profile_id": user_id, "profile_number": profile_number,
                                  "status": "disabled"}
                        resp_create = self._safe_request_sync("POST", "/api/accounts", json=payload)
                        if resp_create and resp_create.ok:
                            self._log(f"  ⛔ Registered as DISABLED: {display_name} | №{profile_number} | hash={account_hash[:8]}")
                        else:
                            self._log(f"  ❌ FAILED to register disabled account: {display_name} | resp={resp_create}")
                        ads_client.stop_profile(user_id)
                        import time
                        time.sleep(1)
                        continue
                    
                    # Check if account is not logged in
                    if nickname == "__NOT_LOGGED_IN__":
                        self._log(f"  🔑 Account NOT LOGGED IN - marking as disabled")
                        # Use user_id for hash (name might be empty)
                        account_hash = hashlib.sha256(user_id.lower().encode()).hexdigest()
                        profile_number = prof.get("serial_number")
                        # Register as disabled account (not logged in)
                        display_name = name if name else user_id
                        payload = {"account_hash": account_hash, "nickname": display_name, 
                                  "adspower_profile_id": user_id, "profile_number": profile_number,
                                  "status": "disabled"}
                        resp_create = self._safe_request_sync("POST", "/api/accounts", json=payload)
                        if resp_create and resp_create.ok:
                            self._log(f"  ⛔ Registered as DISABLED (not logged in): {display_name} | №{profile_number} | hash={account_hash[:8]}")
                        else:
                            self._log(f"  ❌ FAILED to register disabled account: {display_name} | resp={resp_create}")
                        ads_client.stop_profile(user_id)
                        import time
                        time.sleep(1)
                        continue
                    
                    if not nickname or nickname == "__PROXY_DISABLED__":
                        self._log("  ⚠ Selenium failed, trying CDP...")
                        nickname = ads_client.extract_twitter_nickname(user_id, debug_port=debug_port)
                    
                    if not nickname:
                        self._log(f"  🚫 Could not extract nickname - marking as disabled")
                        # Use user_id for hash (name might be empty)
                        account_hash = hashlib.sha256(user_id.lower().encode()).hexdigest()
                        profile_number = prof.get("serial_number")
                        # Register as disabled (no nickname = problem with account)
                        display_name = name if name else user_id
                        payload = {"account_hash": account_hash, "nickname": display_name, 
                                  "adspower_profile_id": user_id, "profile_number": profile_number,
                                  "status": "disabled"}
                        resp_create = self._safe_request_sync("POST", "/api/accounts", json=payload)
                        if resp_create and resp_create.ok:
                            self._log(f"  ⛔ Registered as DISABLED: {display_name} | №{profile_number} | hash={account_hash[:8]}")
                        else:
                            self._log(f"  ❌ FAILED to register disabled account: {display_name} | resp={resp_create}")
                        ads_client.stop_profile(user_id)
                        import time
                        time.sleep(1)
                        continue
                    else:
                        self._log(f"  ✓ Found Twitter nickname: {nickname}")
                    
                    # Create account with extracted nickname
                    account_hash = hashlib.sha256(nickname.lower().encode()).hexdigest()
                    
                    # Get profile serial_number
                    profile_number = prof.get("serial_number")
                    
                    # Register account with adspower_profile_id and profile_number
                    resp_create = self._safe_request_sync("POST", "/api/accounts", 
                        json={"account_hash": account_hash, "nickname": nickname, 
                              "adspower_profile_id": user_id, "profile_number": profile_number})
                    if resp_create and resp_create.ok:
                        result = resp_create.json()
                        self._log(f"  ✓ Registered: {nickname} | №{profile_number} (ID: {user_id})")
                        synced.append({"nickname": nickname, "hash": account_hash, "profile_id": user_id})
                    else:
                        self._log(f"  ✗ Failed to register: {nickname}")
                    
                    # Close browser
                    self._log("  ◀ Closing browser...")
                    ads_client.stop_profile(user_id)
                    import time
                    time.sleep(1)
                
                # Done
                if self.sync_progress:
                    self.sync_progress['value'] = total
                
                final_msg = f"\n=== Sync complete: {len(synced)} synced, {len(skipped)} skipped ==="
                self._log(final_msg)
                self.sync_status_label.set(final_msg)
                self.root.update()
                
            except Exception as e:
                self._log(f"✗ Sync error: {e}")
                self.sync_status_label.set(f"Error: {e}")
            finally:
                self.sync_btn.configure(state="normal")
                self.sync_active_btn.configure(state="normal")
                self.refresh_accounts()
                self._refresh_task_accounts()
        
        # Run sync in background thread (non-blocking)
        thread = threading.Thread(target=job, daemon=False)
        thread.start()
    
    def _connect_log_ws(self) -> None:
        """Connect to server logs WebSocket using websockets client with auto-reconnect."""
        def run_ws():
            import asyncio
            import json
            import time
            import websockets

            async def listen_once():
                uri = "ws://localhost:8000/ws/logs"
                async with websockets.connect(uri, ping_interval=None) as ws:
                    self._console_log("✓ Connected to server logs")
                    while True:
                        msg = await ws.recv()
                        try:
                            data = json.loads(msg)
                            if isinstance(data, dict):
                                msg_type = data.get("type")
                                if msg_type == "log":
                                    self._console_log(data.get("message", ""))
                                elif msg_type == "telegram_progress":
                                    # Handle Telegram progress update from server
                                    self._handle_telegram_progress(data)
                        except Exception:
                            # fallback: raw text
                            self._console_log(str(msg))

            while True:
                try:
                    asyncio.run(listen_once())
                except Exception as e:
                    self._console_log(f"✗ Log WS error: {e}, retrying...")
                    time.sleep(2)

        threading.Thread(target=run_ws, daemon=True).start()
    
    def _handle_telegram_progress(self, data: dict) -> None:
        """Handle telegram_progress command from server - ONLY edit existing messages, never create new"""
        if not self.tg_bot_manager or not self.tg_bot_manager.is_running:
            return
        
        chat_id = data.get("chat_id")
        message_id = data.get("message_id")
        message = data.get("message")
        execution_id = data.get("execution_id")
        
        if not chat_id or not message:
            return
        
        # CRITICAL: Only edit if we have message_id, never create new messages here
        # New messages are created by _send_initial_progress
        if not message_id:
            self._log(f"⚠ No message_id for progress update, skipping (exec: {execution_id[:8] if execution_id else 'N/A'})")
            return
        
        def do_telegram_update():
            import asyncio
            try:
                loop = asyncio.new_event_loop()
                asyncio.set_event_loop(loop)
                
                # Edit existing message
                result = loop.run_until_complete(
                    self.tg_bot_manager.edit_message(chat_id, message_id, message)
                )
                if result:
                    self._log(f"📊 Progress updated for {execution_id[:8] if execution_id else 'N/A'}")
            except Exception as e:
                if "message is not modified" not in str(e).lower():
                    self._log(f"TG progress error: {e}")
        
        # Run in background thread to not block
        threading.Thread(target=do_telegram_update, daemon=True).start()
    
    def _save_progress_message_id(self, execution_id: str, message_id: int) -> None:
        """Save progress_message_id via API"""
        try:
            resp = requests.patch(
                f"http://localhost:8000/api/link-executions/{execution_id}/progress-message",
                json={"progress_message_id": message_id},
                timeout=5
            )
            if resp.ok:
                self._log(f"Saved progress message ID {message_id} for execution {execution_id[:8]}")
        except Exception as e:
            self._log(f"Failed to save progress message ID: {e}")
    
    def _copy_console(self) -> None:
        """Copy all console text to clipboard"""
        if not self.console_text:
            return
        self.console_text.tag_add("sel", "1.0", "end")
        self.root.clipboard_clear()
        self.root.clipboard_append(self.console_text.get("sel.first", "sel.last"))
        self._console_log("✓ Console copied to clipboard")
    
    def _clear_console(self) -> None:
        """Clear console text"""
        if not self.console_text:
            return
        self.console_text.configure(state="normal")
        self.console_text.delete("1.0", "end")
        self.console_text.configure(state="disabled")
    
    def _save_console(self) -> None:
        """Save console text to file"""
        if not self.console_text:
            return
        filename = f"console_log_{int(__import__('time').time())}.txt"
        content = self.console_text.get("1.0", "end")
        Path(filename).write_text(content, encoding="utf-8")
        self._console_log(f"✓ Console saved to {filename}")

    # ==================== TELEGRAM INTEGRATION ====================
    
    def _build_telegram_tab(self, notebook) -> None:
        """Build Telegram monitoring tab with chat-like UI"""
        tg_tab = ttk.Frame(notebook, padding=5)
        notebook.add(tg_tab, text="📱 Telegram")
        
        # Top panel - Connection settings (simplified for Bot API)
        conn_frame = ttk.LabelFrame(tg_tab, text="Telegram Bot", padding=5)
        conn_frame.grid(row=0, column=0, columnspan=2, sticky="ew", pady=2)
        
        # Bot token only
        ttk.Label(conn_frame, text="Bot Token:").grid(row=0, column=0, sticky="w", padx=2)
        self.tg_bot_token = tk.StringVar(value=os.getenv("TELEGRAM_BOT_TOKEN", ""))
        token_entry = ttk.Entry(conn_frame, textvariable=self.tg_bot_token, width=50, show="*")
        token_entry.grid(row=0, column=1, sticky="we", padx=2)
        
        self.tg_connect_btn = ttk.Button(conn_frame, text="▶ Start Bot", command=self._tg_connect)
        self.tg_connect_btn.grid(row=0, column=2, padx=5)
        
        self.tg_status = tk.StringVar(value="⚪ Not started")
        ttk.Label(conn_frame, textvariable=self.tg_status).grid(row=0, column=3, padx=5)
        
        # Info label
        info_text = "Get token from @BotFather. Add bot to groups/channels to monitor X.com links."
        ttk.Label(conn_frame, text=info_text, foreground="gray").grid(row=1, column=0, columnspan=4, sticky="w", pady=2)
        
        # Main content - Split into chats list and messages
        content_frame = ttk.Frame(tg_tab)
        content_frame.grid(row=1, column=0, columnspan=2, sticky="nsew", pady=5)
        tg_tab.rowconfigure(1, weight=1)
        tg_tab.columnconfigure(0, weight=1)
        
        # Left panel - Chats list
        chats_frame = ttk.LabelFrame(content_frame, text="Chats", padding=3)
        chats_frame.grid(row=0, column=0, sticky="nsew", padx=2)
        content_frame.columnconfigure(0, weight=0)
        content_frame.columnconfigure(1, weight=1)
        content_frame.rowconfigure(0, weight=1)
        
        # Filter for chats
        filter_frame = ttk.Frame(chats_frame)
        filter_frame.pack(fill="x", pady=2)
        self.tg_chat_filter = tk.StringVar()
        ttk.Entry(filter_frame, textvariable=self.tg_chat_filter, width=25).pack(side="left", fill="x", expand=True)
        ttk.Button(filter_frame, text="🔍", width=3, command=self._tg_filter_chats).pack(side="right")
        
        # Chats listbox with scrollbar
        chats_scroll = ttk.Scrollbar(chats_frame)
        chats_scroll.pack(side="right", fill="y")
        self.tg_chats_list = tk.Listbox(chats_frame, width=30, height=20, yscrollcommand=chats_scroll.set,
                                         bg="#1e1e1e", fg="#ffffff", selectbackground="#0078d4",
                                         font=("Segoe UI", 9))
        self.tg_chats_list.pack(fill="both", expand=True)
        chats_scroll.config(command=self.tg_chats_list.yview)
        self.tg_chats_list.bind("<<ListboxSelect>>", self._tg_on_chat_select)
        
        # Chat actions buttons
        chat_btn_frame = ttk.Frame(chats_frame)
        chat_btn_frame.pack(fill="x", pady=2)
        ttk.Button(chat_btn_frame, text="⚙️ Monitor", command=self._tg_open_chat_monitor_settings).pack(side="left", padx=2)
        ttk.Button(chat_btn_frame, text="🔄 Refresh", command=self._tg_populate_chats).pack(side="left", padx=2)
        
        # Right panel - Messages (Telegram-style)
        msg_frame = ttk.LabelFrame(content_frame, text="Messages", padding=3)
        msg_frame.grid(row=0, column=1, sticky="nsew", padx=2)
        
        # Messages display (Text widget styled like Telegram)
        msg_scroll = ttk.Scrollbar(msg_frame)
        msg_scroll.pack(side="right", fill="y")
        self.tg_messages = tk.Text(msg_frame, wrap="word", height=20,
                                    bg="#0e1621", fg="#ffffff", 
                                    insertbackground="#ffffff",
                                    font=("Segoe UI", 10),
                                    state="disabled",
                                    yscrollcommand=msg_scroll.set)
        self.tg_messages.pack(fill="both", expand=True)
        msg_scroll.config(command=self.tg_messages.yview)
        
        # Configure tags for message styling
        self.tg_messages.tag_configure("sender", foreground="#6ab7ff", font=("Segoe UI", 10, "bold"))
        self.tg_messages.tag_configure("time", foreground="#8b8b8b", font=("Segoe UI", 8))
        self.tg_messages.tag_configure("text", foreground="#ffffff")
        self.tg_messages.tag_configure("link", foreground="#64b5f6", underline=True)
        self.tg_messages.tag_configure("twitter_link", foreground="#1da1f2", underline=True, font=("Segoe UI", 10, "bold"))
        self.tg_messages.tag_configure("action_hint", foreground="#4caf50", font=("Segoe UI", 9, "italic"))
        
        # Bottom panel - Actions for selected link
        action_frame = ttk.LabelFrame(tg_tab, text="Quick Actions", padding=5)
        action_frame.grid(row=2, column=0, columnspan=2, sticky="ew", pady=2)
        
        ttk.Label(action_frame, text="Selected Link:").grid(row=0, column=0, sticky="w", padx=2)
        self.tg_selected_link = tk.StringVar()
        link_entry = ttk.Entry(action_frame, textvariable=self.tg_selected_link, width=60)
        link_entry.grid(row=0, column=1, sticky="we", padx=2)
        
        # Action buttons
        btn_frame = ttk.Frame(action_frame)
        btn_frame.grid(row=0, column=2, sticky="e", padx=5)
        
        ttk.Button(btn_frame, text="👁 View", command=lambda: self._tg_execute_action("view")).pack(side="left", padx=2)
        ttk.Button(btn_frame, text="❤️ Like", command=lambda: self._tg_execute_action("like")).pack(side="left", padx=2)
        ttk.Button(btn_frame, text="🔄 Retweet", command=lambda: self._tg_execute_action("retweet")).pack(side="left", padx=2)
        ttk.Button(btn_frame, text="➕ Follow", command=lambda: self._tg_execute_action("follow")).pack(side="left", padx=2)
        ttk.Button(btn_frame, text="💬 Comment", command=lambda: self._tg_execute_action("comment")).pack(side="left", padx=2)
        ttk.Button(btn_frame, text="🎯 Use Preset", command=self._tg_use_preset).pack(side="left", padx=2)
        
        # Settings row
        settings_frame = ttk.Frame(action_frame)
        settings_frame.grid(row=1, column=0, columnspan=3, sticky="w", pady=2)
        
        ttk.Label(settings_frame, text="Accounts:").pack(side="left", padx=2)
        self.tg_accounts_count = tk.IntVar(value=5)
        ttk.Spinbox(settings_frame, from_=1, to=100, textvariable=self.tg_accounts_count, width=5).pack(side="left", padx=2)
        
        ttk.Label(settings_frame, text="Mode:").pack(side="left", padx=10)
        self.tg_accounts_mode = tk.StringVar(value="random")
        ttk.Combobox(settings_frame, textvariable=self.tg_accounts_mode, 
                     values=["random", "sequential", "all"], width=10, state="readonly").pack(side="left", padx=2)
        
        ttk.Label(settings_frame, text="Delay (sec):").pack(side="left", padx=10)
        self.tg_delay_min = tk.IntVar(value=5)
        ttk.Spinbox(settings_frame, from_=1, to=60, textvariable=self.tg_delay_min, width=4).pack(side="left")
        ttk.Label(settings_frame, text="-").pack(side="left")
        self.tg_delay_max = tk.IntVar(value=30)
        ttk.Spinbox(settings_frame, from_=1, to=120, textvariable=self.tg_delay_max, width=4).pack(side="left")
        
        # Store Telegram bot reference
        self.tg_bot_manager = None
        self.tg_current_chat_id = None
        self.tg_messages_data: List = []
        
        # Cache for chats and messages (for offline viewing)
        self.tg_cached_chats: List = []
        self.tg_cached_messages: List = []
        
        # Load history from API on startup
        self.root.after(100, self._tg_load_history_from_server)
        
        # Auto-start Telegram bot if token is saved
        self.root.after(500, self._tg_auto_start)
    
    def _build_presets_tab(self, notebook) -> None:
        """Build presets/templates tab for automated actions"""
        preset_tab = ttk.Frame(notebook, padding=10)
        notebook.add(preset_tab, text="⚙️ Presets")
        
        # Left - Presets list
        left_frame = ttk.LabelFrame(preset_tab, text="Action Presets", padding=5)
        left_frame.grid(row=0, column=0, sticky="nsew", padx=5)
        preset_tab.columnconfigure(0, weight=0)
        preset_tab.columnconfigure(1, weight=1)
        preset_tab.rowconfigure(0, weight=1)
        
        # Presets listbox
        self.presets_list = tk.Listbox(left_frame, width=30, height=15, bg="#1e1e1e", fg="#ffffff")
        self.presets_list.pack(fill="both", expand=True, pady=2)
        self.presets_list.bind("<<ListboxSelect>>", self._on_preset_select)
        
        # Preset buttons
        preset_btn_frame = ttk.Frame(left_frame)
        preset_btn_frame.pack(fill="x", pady=2)
        ttk.Button(preset_btn_frame, text="➕ New", command=self._new_preset).pack(side="left", padx=2)
        ttk.Button(preset_btn_frame, text="📋 Duplicate", command=self._duplicate_preset).pack(side="left", padx=2)
        ttk.Button(preset_btn_frame, text="🗑 Delete", command=self._delete_preset).pack(side="left", padx=2)
        
        # Right - Preset editor
        right_frame = ttk.LabelFrame(preset_tab, text="Preset Settings", padding=10)
        right_frame.grid(row=0, column=1, sticky="nsew", padx=5)
        
        row = 0
        ttk.Label(right_frame, text="Name:").grid(row=row, column=0, sticky="w", pady=2)
        self.preset_name = tk.StringVar()
        ttk.Entry(right_frame, textvariable=self.preset_name, width=40).grid(row=row, column=1, sticky="we", pady=2)
        
        row += 1
        self.preset_enabled = tk.BooleanVar(value=True)
        ttk.Checkbutton(right_frame, text="Enabled", variable=self.preset_enabled).grid(row=row, column=0, columnspan=2, sticky="w", pady=2)
        
        row += 1
        ttk.Label(right_frame, text="Link Pattern (regex):").grid(row=row, column=0, sticky="w", pady=2)
        self.preset_pattern = tk.StringVar(value=r"(twitter\.com|x\.com)")
        ttk.Entry(right_frame, textvariable=self.preset_pattern, width=40).grid(row=row, column=1, sticky="we", pady=2)
        
        row += 1
        ttk.Label(right_frame, text="Keywords (comma-sep):").grid(row=row, column=0, sticky="w", pady=2)
        self.preset_keywords = tk.StringVar()
        ttk.Entry(right_frame, textvariable=self.preset_keywords, width=40).grid(row=row, column=1, sticky="we", pady=2)
        
        row += 1
        ttk.Label(right_frame, text="Actions:").grid(row=row, column=0, sticky="nw", pady=2)
        actions_frame = ttk.Frame(right_frame)
        actions_frame.grid(row=row, column=1, sticky="w", pady=2)
        
        self.preset_action_view = tk.BooleanVar()
        self.preset_action_like = tk.BooleanVar(value=True)
        self.preset_action_retweet = tk.BooleanVar()
        self.preset_action_follow = tk.BooleanVar()
        self.preset_action_comment = tk.BooleanVar()
        
        ttk.Checkbutton(actions_frame, text="View", variable=self.preset_action_view).pack(side="left", padx=3)
        ttk.Checkbutton(actions_frame, text="Like", variable=self.preset_action_like).pack(side="left", padx=3)
        ttk.Checkbutton(actions_frame, text="Retweet", variable=self.preset_action_retweet).pack(side="left", padx=3)
        ttk.Checkbutton(actions_frame, text="Follow", variable=self.preset_action_follow).pack(side="left", padx=3)
        ttk.Checkbutton(actions_frame, text="Comment", variable=self.preset_action_comment).pack(side="left", padx=3)
        
        row += 1
        ttk.Label(right_frame, text="Comment Templates:").grid(row=row, column=0, sticky="nw", pady=2)
        self.preset_comments = tk.Text(right_frame, height=4, width=40)
        self.preset_comments.grid(row=row, column=1, sticky="we", pady=2)
        
        row += 1
        ttk.Label(right_frame, text="Accounts Count:").grid(row=row, column=0, sticky="w", pady=2)
        self.preset_accounts = tk.IntVar(value=5)
        ttk.Spinbox(right_frame, from_=1, to=100, textvariable=self.preset_accounts, width=10).grid(row=row, column=1, sticky="w", pady=2)
        
        row += 1
        ttk.Label(right_frame, text="Accounts Mode:").grid(row=row, column=0, sticky="w", pady=2)
        self.preset_mode = tk.StringVar(value="random")
        ttk.Combobox(right_frame, textvariable=self.preset_mode, 
                     values=["random", "sequential", "all"], width=15, state="readonly").grid(row=row, column=1, sticky="w", pady=2)
        
        row += 1
        ttk.Label(right_frame, text="Delay (sec):").grid(row=row, column=0, sticky="w", pady=2)
        delay_frame = ttk.Frame(right_frame)
        delay_frame.grid(row=row, column=1, sticky="w", pady=2)
        self.preset_delay_min = tk.IntVar(value=5)
        self.preset_delay_max = tk.IntVar(value=30)
        ttk.Spinbox(delay_frame, from_=1, to=60, textvariable=self.preset_delay_min, width=5).pack(side="left")
        ttk.Label(delay_frame, text=" - ").pack(side="left")
        ttk.Spinbox(delay_frame, from_=1, to=120, textvariable=self.preset_delay_max, width=5).pack(side="left")
        
        row += 1
        ttk.Label(right_frame, text="Delay Between Accounts:").grid(row=row, column=0, sticky="w", pady=2)
        self.preset_account_delay = tk.IntVar(value=2)
        ttk.Spinbox(right_frame, from_=0, to=60, textvariable=self.preset_account_delay, width=10).grid(row=row, column=1, sticky="w", pady=2)
        
        row += 1
        self.preset_auto_execute = tk.BooleanVar()
        ttk.Checkbutton(right_frame, text="Auto-execute when link detected", 
                        variable=self.preset_auto_execute).grid(row=row, column=0, columnspan=2, sticky="w", pady=5)
        
        row += 1
        ttk.Label(right_frame, text="Execute After (sec):").grid(row=row, column=0, sticky="w", pady=2)
        self.preset_execute_delay = tk.IntVar(value=0)
        ttk.Spinbox(right_frame, from_=0, to=300, textvariable=self.preset_execute_delay, width=10).grid(row=row, column=1, sticky="w", pady=2)
        
        row += 1
        ttk.Button(right_frame, text="💾 Save Preset", command=self._save_preset).grid(row=row, column=0, columnspan=2, pady=10)
        
        # Storage for presets
        self.action_presets: Dict[str, dict] = {}
        self._load_presets()
    
    def _build_executions_tab(self, notebook) -> None:
        """Build Link Executions tab to monitor and manage executions"""
        exec_tab = ttk.Frame(notebook, padding=10)
        notebook.add(exec_tab, text="🚀 Executions")
        
        # Header with refresh button
        header_frame = ttk.Frame(exec_tab)
        header_frame.pack(fill="x", pady=5)
        
        ttk.Label(header_frame, text="Link Executions", font=("", 12, "bold")).pack(side="left")
        ttk.Button(header_frame, text="🔄 Refresh", command=self._refresh_executions).pack(side="right", padx=5)
        ttk.Button(header_frame, text="🗑 Clear Completed", command=self._clear_completed_executions).pack(side="right", padx=5)
        
        # Executions list with scrollbar
        list_frame = ttk.Frame(exec_tab)
        list_frame.pack(fill="both", expand=True, pady=5)
        
        scroll = ttk.Scrollbar(list_frame)
        scroll.pack(side="right", fill="y")
        
        self.link_executions_list = tk.Listbox(
            list_frame, height=15, width=120,
            bg="#1e1e1e", fg="#ffffff", selectbackground="#0078d4",
            font=("Consolas", 9),
            yscrollcommand=scroll.set
        )
        self.link_executions_list.pack(fill="both", expand=True)
        scroll.config(command=self.link_executions_list.yview)
        
        self.link_executions_list.bind("<<ListboxSelect>>", self._on_execution_select)
        
        # Execution details panel
        details_frame = ttk.LabelFrame(exec_tab, text="Execution Details", padding=10)
        details_frame.pack(fill="x", pady=5)
        
        # Left side - Info
        info_frame = ttk.Frame(details_frame)
        info_frame.pack(side="left", fill="both", expand=True)
        
        self.exec_detail_link = tk.StringVar(value="")
        self.exec_detail_status = tk.StringVar(value="")
        self.exec_detail_progress = tk.StringVar(value="")
        
        ttk.Label(info_frame, text="Link:").grid(row=0, column=0, sticky="w", pady=2)
        ttk.Entry(info_frame, textvariable=self.exec_detail_link, width=60, state="readonly").grid(row=0, column=1, sticky="we", pady=2)
        
        ttk.Label(info_frame, text="Status:").grid(row=1, column=0, sticky="w", pady=2)
        ttk.Label(info_frame, textvariable=self.exec_detail_status, font=("", 10, "bold")).grid(row=1, column=1, sticky="w", pady=2)
        
        ttk.Label(info_frame, text="Progress:").grid(row=2, column=0, sticky="w", pady=2)
        ttk.Label(info_frame, textvariable=self.exec_detail_progress).grid(row=2, column=1, sticky="w", pady=2)
        
        # Right side - Actions
        action_frame = ttk.Frame(details_frame)
        action_frame.pack(side="right", padx=10)
        
        ttk.Button(action_frame, text="❌ Cancel", command=self._cancel_execution).pack(pady=2)
        ttk.Button(action_frame, text="🗑 Delete", command=self._delete_execution).pack(pady=2)
        
        # Store selected execution ID
        self.selected_execution_id = None
    
    def _build_settings_tab(self, notebook) -> None:
        """Build Settings tab for execution configuration"""
        settings_tab = ttk.Frame(notebook, padding=10)
        notebook.add(settings_tab, text="⚙️ Settings")
        
        # Execution Settings
        exec_frame = ttk.LabelFrame(settings_tab, text="Execution Settings", padding=10)
        exec_frame.pack(fill="x", pady=5)
        
        row = 0
        ttk.Label(exec_frame, text="Max daily uses per account:").grid(row=row, column=0, sticky="w", pady=3)
        self.setting_max_daily = tk.IntVar(value=10)
        ttk.Spinbox(exec_frame, from_=1, to=100, textvariable=self.setting_max_daily, width=10).grid(row=row, column=1, sticky="w", pady=3)
        
        row += 1
        ttk.Label(exec_frame, text="Max concurrent browsers:").grid(row=row, column=0, sticky="w", pady=3)
        self.setting_max_browsers = tk.IntVar(value=3)
        ttk.Spinbox(exec_frame, from_=1, to=10, textvariable=self.setting_max_browsers, width=10).grid(row=row, column=1, sticky="w", pady=3)
        
        row += 1
        ttk.Label(exec_frame, text="Delay between accounts (sec):").grid(row=row, column=0, sticky="w", pady=3)
        delay_frame = ttk.Frame(exec_frame)
        delay_frame.grid(row=row, column=1, sticky="w", pady=3)
        self.setting_acc_delay_min = tk.IntVar(value=5)
        self.setting_acc_delay_max = tk.IntVar(value=15)
        ttk.Spinbox(delay_frame, from_=0, to=60, textvariable=self.setting_acc_delay_min, width=5).pack(side="left")
        ttk.Label(delay_frame, text=" - ").pack(side="left")
        ttk.Spinbox(delay_frame, from_=0, to=120, textvariable=self.setting_acc_delay_max, width=5).pack(side="left")
        
        row += 1
        ttk.Label(exec_frame, text="Delay between actions (sec):").grid(row=row, column=0, sticky="w", pady=3)
        action_delay_frame = ttk.Frame(exec_frame)
        action_delay_frame.grid(row=row, column=1, sticky="w", pady=3)
        self.setting_action_delay_min = tk.IntVar(value=2)
        self.setting_action_delay_max = tk.IntVar(value=5)
        ttk.Spinbox(action_delay_frame, from_=0, to=30, textvariable=self.setting_action_delay_min, width=5).pack(side="left")
        ttk.Label(action_delay_frame, text=" - ").pack(side="left")
        ttk.Spinbox(action_delay_frame, from_=0, to=60, textvariable=self.setting_action_delay_max, width=5).pack(side="left")
        
        row += 1
        self.setting_close_browser = tk.BooleanVar(value=True)
        ttk.Checkbutton(exec_frame, text="Close browser after action", 
                        variable=self.setting_close_browser).grid(row=row, column=0, columnspan=2, sticky="w", pady=3)
        
        row += 1
        self.setting_one_account_one_link = tk.BooleanVar(value=True)
        ttk.Checkbutton(exec_frame, text="One account = One link (prevent duplicates)", 
                        variable=self.setting_one_account_one_link).grid(row=row, column=0, columnspan=2, sticky="w", pady=3)
        
        # Save button
        ttk.Button(exec_frame, text="💾 Save Settings", command=self._save_settings).grid(row=row+1, column=0, columnspan=2, pady=10)
        
        # Load settings on init
        self._load_settings()
        
        # Stats frame
        stats_frame = ttk.LabelFrame(settings_tab, text="Statistics", padding=10)
        stats_frame.pack(fill="x", pady=5)
        
        self.stat_total_accounts = tk.StringVar(value="Total accounts: 0")
        self.stat_active_accounts = tk.StringVar(value="Active accounts: 0")
        self.stat_available_today = tk.StringVar(value="Available today: 0")
        self.stat_total_executions = tk.StringVar(value="Total executions: 0")
        
        ttk.Label(stats_frame, textvariable=self.stat_total_accounts).grid(row=0, column=0, sticky="w", padx=10)
        ttk.Label(stats_frame, textvariable=self.stat_active_accounts).grid(row=0, column=1, sticky="w", padx=10)
        ttk.Label(stats_frame, textvariable=self.stat_available_today).grid(row=0, column=2, sticky="w", padx=10)
        ttk.Label(stats_frame, textvariable=self.stat_total_executions).grid(row=0, column=3, sticky="w", padx=10)
        
        ttk.Button(stats_frame, text="🔄 Refresh Stats", command=self._refresh_stats).grid(row=1, column=0, columnspan=4, pady=5)
        
        # Start auto-refresh for executions
        self._start_execution_auto_refresh()
    
    def _start_execution_auto_refresh(self) -> None:
        """Auto-refresh executions list every 3 seconds if there are running executions"""
        def check_and_refresh():
            if hasattr(self, '_executions_data'):
                has_running = any(e.get("status") == "running" for e in self._executions_data)
                if has_running:
                    self._refresh_executions()
            # Schedule next check
            self.root.after(3000, check_and_refresh)
        
        # Start the loop
        self.root.after(3000, check_and_refresh)
    
    def _refresh_executions(self) -> None:
        """Refresh link executions list"""
        def job():
            resp = self._safe_request_sync("GET", "/api/link-executions")
            if resp and resp.ok:
                data = resp.json()
                self.root.after(0, lambda: self._fill_executions_list(data))
        self._run_bg(job)
    
    def _fill_executions_list(self, data: List[dict]) -> None:
        """Fill executions list with data"""
        if not self.link_executions_list:
            return
        self.link_executions_list.delete(0, "end")
        
        # Sort by created_at descending
        sorted_data = sorted(data, key=lambda x: x.get("created_at", ""), reverse=True)
        
        for ex in sorted_data:
            status = ex.get("status", "unknown")
            status_icon = {"pending": "⏳", "running": "🔄", "completed": "✅", "failed": "❌"}.get(status, "❓")
            
            executed = len(ex.get("executed_accounts", []))
            failed = len(ex.get("failed_accounts", []))
            total = ex.get("accounts_count", 0)
            
            link = ex.get("link", "")[:50]
            actions = ", ".join(ex.get("actions", []))
            
            line = f"{status_icon} {ex.get('id', '')[:8]} | {status:10} | {executed}/{total} done | {actions} | {link}"
            self.link_executions_list.insert("end", line)
            
            # Color by status
            idx = self.link_executions_list.size() - 1
            if status == "completed":
                self.link_executions_list.itemconfig(idx, fg="#4caf50")
            elif status == "failed":
                self.link_executions_list.itemconfig(idx, fg="#f44336")
            elif status == "running":
                self.link_executions_list.itemconfig(idx, fg="#2196f3")
        
        # Store data for selection
        self._executions_data = sorted_data
    
    def _on_execution_select(self, event) -> None:
        """Handle execution selection"""
        sel = self.link_executions_list.curselection()
        if not sel:
            return
        
        idx = sel[0]
        if hasattr(self, '_executions_data') and idx < len(self._executions_data):
            ex = self._executions_data[idx]
            self.selected_execution_id = ex.get("id")
            
            self.exec_detail_link.set(ex.get("link", ""))
            self.exec_detail_status.set(f"{ex.get('status', '')} - {', '.join(ex.get('actions', []))}")
            
            executed = len(ex.get("executed_accounts", []))
            failed = len(ex.get("failed_accounts", []))
            total = ex.get("accounts_count", 0)
            self.exec_detail_progress.set(f"{executed}/{total} completed, {failed} failed")
    
    def _cancel_execution(self) -> None:
        """Cancel selected execution"""
        if not self.selected_execution_id:
            messagebox.showwarning("Warning", "Select an execution first")
            return
        # For now just delete it
        self._delete_execution()
    
    def _delete_execution(self) -> None:
        """Delete selected execution"""
        if not self.selected_execution_id:
            messagebox.showwarning("Warning", "Select an execution first")
            return
        
        def job():
            resp = self._safe_request_sync("DELETE", f"/api/link-executions/{self.selected_execution_id}")
            if resp and resp.ok:
                self._log(f"Deleted execution: {self.selected_execution_id}")
                self._refresh_executions()
        self._run_bg(job)
    
    def _clear_completed_executions(self) -> None:
        """Clear all completed executions"""
        if not hasattr(self, '_executions_data'):
            return
        
        def job():
            for ex in self._executions_data:
                if ex.get("status") in ("completed", "failed"):
                    self._safe_request_sync("DELETE", f"/api/link-executions/{ex.get('id')}")
            self._refresh_executions()
        
        self._run_bg(job)
    
    def _load_settings(self) -> None:
        """Load execution settings"""
        def job():
            resp = self._safe_request_sync("GET", "/api/execution-settings")
            if resp and resp.ok:
                data = resp.json()
                self.root.after(0, lambda: self._apply_settings(data))
        self._run_bg(job)
    
    def _apply_settings(self, data: dict) -> None:
        """Apply loaded settings to UI"""
        self.setting_max_daily.set(data.get("max_daily_uses_per_account", 10))
        self.setting_max_browsers.set(data.get("max_concurrent_browsers", 3))
        self.setting_acc_delay_min.set(data.get("delay_between_accounts_min", 5))
        self.setting_acc_delay_max.set(data.get("delay_between_accounts_max", 15))
        self.setting_action_delay_min.set(data.get("delay_between_actions_min", 2))
        self.setting_action_delay_max.set(data.get("delay_between_actions_max", 5))
        self.setting_close_browser.set(data.get("close_browser_after_action", True))
        self.setting_one_account_one_link.set(data.get("one_account_one_link", True))
    
    def _save_settings(self) -> None:
        """Save execution settings"""
        payload = {
            "max_daily_uses_per_account": self.setting_max_daily.get(),
            "max_concurrent_browsers": self.setting_max_browsers.get(),
            "delay_between_accounts_min": self.setting_acc_delay_min.get(),
            "delay_between_accounts_max": self.setting_acc_delay_max.get(),
            "delay_between_actions_min": self.setting_action_delay_min.get(),
            "delay_between_actions_max": self.setting_action_delay_max.get(),
            "close_browser_after_action": self.setting_close_browser.get(),
            "one_account_one_link": self.setting_one_account_one_link.get()
        }
        
        def job():
            resp = self._safe_request_sync("PUT", "/api/execution-settings", json=payload)
            if resp and resp.ok:
                self._log("✓ Settings saved")
            else:
                self._log("✗ Failed to save settings")
        self._run_bg(job)
    
    def _refresh_stats(self) -> None:
        """Refresh statistics"""
        def job():
            # Get accounts
            resp = self._safe_request_sync("GET", "/api/accounts")
            if resp and resp.ok:
                accounts = resp.json()
                total = len(accounts)
                active = len([a for a in accounts if a.get("status") == "active"])
                # For available today, we'd need to check last_used and today_uses
                available = len([a for a in accounts if a.get("status") == "active" and a.get("adspower_profile_id")])
                
                self.root.after(0, lambda: self.stat_total_accounts.set(f"Total accounts: {total}"))
                self.root.after(0, lambda: self.stat_active_accounts.set(f"Active accounts: {active}"))
                self.root.after(0, lambda: self.stat_available_today.set(f"With AdsPower: {available}"))
            
            # Get executions
            resp = self._safe_request_sync("GET", "/api/link-executions")
            if resp and resp.ok:
                executions = resp.json()
                self.root.after(0, lambda: self.stat_total_executions.set(f"Total executions: {len(executions)}"))
        
        self._run_bg(job)
    
    def _tg_auto_start(self) -> None:
        """Auto-start Telegram bot if token is available"""
        bot_token = self.tg_bot_token.get().strip()
        if bot_token:
            self._log("🤖 Auto-starting Telegram bot...")
            self._tg_connect()

    def _tg_connect(self) -> None:
        """Start/Stop Telegram bot"""
        if self.tg_bot_manager and self.tg_bot_manager.is_running:
            # Stop bot
            self._tg_stop_bot()
            return
        
        bot_token = self.tg_bot_token.get().strip()
        
        if not bot_token:
            messagebox.showerror("Error", "Bot Token required.\nGet it from @BotFather in Telegram")
            return
        
        self.tg_status.set("🟡 Starting...")
        self._log("Starting Telegram bot...")
        
        def connect_job():
            try:
                import asyncio
                from telegram_bot import get_bot_manager
                
                # Create new event loop for this thread
                loop = asyncio.new_event_loop()
                asyncio.set_event_loop(loop)
                
                self.tg_bot_manager = get_bot_manager()
                
                # Set callbacks
                self.tg_bot_manager.on_new_message = self._tg_on_new_message
                self.tg_bot_manager.on_connection_status = self._tg_on_status_change
                
                # Start bot
                success = loop.run_until_complete(self.tg_bot_manager.start(bot_token))
                
                if success:
                    self.root.after(0, lambda: self._tg_on_connected())
                    # Keep loop running for polling
                    loop.run_forever()
                else:
                    self.root.after(0, lambda: self.tg_status.set("🔴 Failed to start"))
                    
            except Exception as e:
                self._log(f"Telegram bot error: {e}")
                error_msg = str(e)[:30]
                self.root.after(0, lambda msg=error_msg: self.tg_status.set(f"🔴 Error: {msg}"))
        
        self.tg_bot_thread = threading.Thread(target=connect_job, daemon=True)
        self.tg_bot_thread.start()
    
    def _tg_stop_bot(self) -> None:
        """Stop the Telegram bot"""
        if self.tg_bot_manager:
            def stop_job():
                try:
                    import asyncio
                    loop = asyncio.new_event_loop()
                    asyncio.set_event_loop(loop)
                    loop.run_until_complete(self.tg_bot_manager.stop())
                except Exception as e:
                    self._log(f"Stop bot error: {e}")
            
            threading.Thread(target=stop_job, daemon=True).start()
        
        self.tg_status.set("⚪ Not started")
        self.tg_connect_btn.configure(text="▶ Start Bot")
        self._log("Telegram bot stopped")
    
    def _tg_on_status_change(self, connected: bool, message: str) -> None:
        """Handle bot status change"""
        def update():
            if connected:
                self.tg_status.set(f"🟢 {message}")
                self.tg_connect_btn.configure(text="⏹ Stop Bot")
            else:
                self.tg_status.set(f"🔴 {message}")
                self.tg_connect_btn.configure(text="▶ Start Bot")
        self.root.after(0, update)
    
    def _tg_on_connected(self) -> None:
        """Handle successful bot start"""
        self.tg_status.set("🟢 Bot running")
        self.tg_connect_btn.configure(text="⏹ Stop Bot")
        self._log("✓ Telegram bot started successfully")
        self._log("ℹ️ Add this bot to groups/channels to monitor X.com links")
        # Populate chats list after connection
        self._tg_populate_chats()
    
    def _tg_load_history_from_server(self) -> None:
        """Load chat history from server (without bot running)"""
        def job():
            try:
                # Load chats
                resp = self._safe_request_sync("GET", "/api/telegram/chats")
                if resp and resp.ok:
                    chats = resp.json()
                    self.root.after(0, lambda: self._tg_fill_chats_from_data(chats))
                
                # Load messages
                resp = self._safe_request_sync("GET", "/api/telegram/messages?limit=500")
                if resp and resp.ok:
                    messages_data = resp.json()
                    # Convert to TelegramMessage objects for cache
                    from telegram_bot import TelegramMessage
                    converted = []
                    for m in messages_data:
                        msg = TelegramMessage(
                            message_id=m.get("message_id", 0),
                            chat_id=m.get("chat_id", 0),
                            chat_title=m.get("chat_title", ""),
                            sender_name=m.get("sender_name", ""),
                            text=m.get("text", ""),
                            x_links=m.get("x_links", []),
                            date=None,
                            thread_id=m.get("thread_id")
                        )
                        converted.append(msg)
                    self.tg_cached_messages = converted
                    self._log(f"📥 Loaded {len(converted)} messages from history")
            except Exception as e:
                self._log(f"Failed to load Telegram history: {e}")
        
        self._run_bg(job)
    
    def _tg_fill_chats_from_data(self, chats: List[dict]) -> None:
        """Fill chats list from server data"""
        from telegram_bot import TelegramChat
        
        # Convert to TelegramChat objects for cache
        converted = []
        for chat in chats:
            chat_obj = TelegramChat(
                chat_id=chat.get("chat_id", 0),
                title=chat.get("title", f"Chat {chat.get('chat_id', 0)}"),
                type=chat.get("type", "private")
            )
            converted.append(chat_obj)
        self.tg_cached_chats = converted
        
        self._log(f"📥 Loaded {len(converted)} chats from history")
        
        # Load monitor settings and update display asynchronously
        async def load_monitor_settings():
            return await self._async_get(
                f"{self.server_url.get()}/api/chat-monitor",
                timeout=10
            )
        
        def on_settings_loaded(settings_list):
            monitor_settings = {}
            if settings_list and isinstance(settings_list, list):
                for s in settings_list:
                    monitor_settings[s.get("chat_id")] = s.get("enabled", False)
            
            self.tg_chats_list.delete(0, "end")
            for chat in converted:
                type_icon = "📢" if chat.type == "channel" else "👥" if chat.type in ["group", "supergroup"] else "👤"
                monitor_enabled = monitor_settings.get(chat.chat_id, False)
                status_icon = "🟢" if monitor_enabled else ""
                name = chat.title[:22] if monitor_enabled else chat.title[:25]
                self.tg_chats_list.insert("end", f"{type_icon} {status_icon}{name}")
        
        # Show chats immediately
        self.tg_chats_list.delete(0, "end")
        for chat in converted:
            icon = "📢" if chat.type == "channel" else "👥" if chat.type in ["group", "supergroup"] else "👤"
            name = chat.title[:25] if chat.title else f"Chat {chat.chat_id}"
            self.tg_chats_list.insert("end", f"{icon} {name}")
        
        # Then update with monitor status asynchronously
        self._run_async(load_monitor_settings(), on_settings_loaded)
    
    def _tg_populate_chats(self) -> None:
        """Populate chats list from bot manager or cache"""
        self.tg_chats_list.delete(0, "end")
        
        # Get chats from bot or use cache
        if self.tg_bot_manager:
            chats = self.tg_bot_manager.get_chats()
            # Update cache
            self.tg_cached_chats = chats
            self.tg_cached_messages = self.tg_bot_manager.messages.copy()
        else:
            chats = self.tg_cached_chats
        
        # Load monitor settings to show status asynchronously
        async def load_monitor_settings():
            return await self._async_get(
                f"{self.server_url.get()}/api/chat-monitor",
                timeout=10
            )
        
        def on_settings_loaded(settings_list):
            monitor_settings = {}
            if settings_list and isinstance(settings_list, list):
                for s in settings_list:
                    monitor_settings[s.get("chat_id")] = s.get("enabled", False)
            
            self.tg_chats_list.delete(0, "end")
            for chat in chats:
                type_icon = "📢" if chat.type == "channel" else "👥" if chat.type in ["group", "supergroup"] else "👤"
                monitor_enabled = monitor_settings.get(chat.chat_id, False)
                status_icon = "🟢" if monitor_enabled else ""
                name = chat.title[:22] if monitor_enabled else chat.title[:25]
                self.tg_chats_list.insert("end", f"{type_icon} {status_icon}{name}")
        
        # Show chats immediately, then update with monitor status
        for chat in chats:
            icon = "📢" if chat.type == "channel" else "👥" if chat.type in ["group", "supergroup"] else "👤"
            name = chat.title[:25]
            self.tg_chats_list.insert("end", f"{icon} {name}")
        
        self._run_async(load_monitor_settings(), on_settings_loaded)
    
    def _tg_filter_chats(self) -> None:
        """Filter chats by search query"""
        # Get chats from bot or cache
        if self.tg_bot_manager:
            chats = self.tg_bot_manager.get_chats()
        else:
            chats = self.tg_cached_chats
        
        query = self.tg_chat_filter.get().lower()
        self.tg_chats_list.delete(0, "end")
        for chat in chats:
            if query in chat.title.lower():
                icon = "📢" if chat.type == "channel" else "👥" if chat.type in ["group", "supergroup"] else "👤"
                name = chat.title[:25]
                self.tg_chats_list.insert("end", f"{icon} {name}")
    
    def _tg_on_chat_select(self, event) -> None:
        """Handle chat selection"""
        # Get chats from bot or cache
        if self.tg_bot_manager:
            chats = self.tg_bot_manager.get_chats()
        else:
            chats = self.tg_cached_chats
        
        sel = self.tg_chats_list.curselection()
        if not sel:
            return
        
        idx = sel[0]
        if idx < len(chats):
            chat = chats[idx]
            self.tg_current_chat_id = chat.chat_id
            self._tg_display_messages_for_chat(chat.chat_id)
    
    def _tg_display_messages_for_chat(self, chat_id: int) -> None:
        """Display messages for selected chat"""
        # Get messages from bot or cache
        if self.tg_bot_manager:
            all_messages = self.tg_bot_manager.messages
        else:
            all_messages = self.tg_cached_messages
        
        self.tg_messages.configure(state="normal")
        self.tg_messages.delete("1.0", "end")
        
        # Get messages for this chat
        messages = [m for m in all_messages if m.chat_id == chat_id]
        
        for msg in messages:
            # Sender and time
            time_str = msg.date.strftime("%H:%M") if msg.date else ""
            self.tg_messages.insert("end", f"{msg.sender_name}", "sender")
            self.tg_messages.insert("end", f"  {time_str}\n", "time")
            
            # Message text with link highlighting
            text = msg.text or ""
            if msg.x_links:
                for link in msg.x_links:
                    if link in text:
                        parts = text.split(link, 1)
                        self.tg_messages.insert("end", parts[0], "text")
                        self.tg_messages.insert("end", link, "twitter_link")
                        text = parts[1] if len(parts) > 1 else ""
                self.tg_messages.insert("end", text, "text")
                self.tg_messages.insert("end", "  [Click to select]\n", "action_hint")
            else:
                self.tg_messages.insert("end", text, "text")
            
            self.tg_messages.insert("end", "\n")
        
        self.tg_messages.configure(state="disabled")
        self.tg_messages.see("end")
        
        # Bind click on links
        self.tg_messages.tag_bind("twitter_link", "<Button-1>", self._tg_on_link_click_event)
    
    def _tg_on_link_click_event(self, event) -> None:
        """Handle click on link in text widget"""
        # Get text at click position
        index = self.tg_messages.index(f"@{event.x},{event.y}")
        # Get all tag ranges for twitter_link
        for tag in self.tg_messages.tag_names(index):
            if tag == "twitter_link":
                # Get the word/range at this position
                range_start = self.tg_messages.tag_prevrange("twitter_link", index + "+1c")
                if range_start:
                    link = self.tg_messages.get(range_start[0], range_start[1])
                    self.tg_selected_link.set(link)
                    self._log(f"Selected link: {link}")
                break
    
    def _tg_on_new_message(self, message) -> None:
        """Handle new message from Telegram bot"""
        def update():
            # Update chats list if new chat
            self._tg_populate_chats()
            
            if message.x_links:
                self._log(f"📱 New X.com link in {message.chat_title}: {message.x_links[0]}")
                
                # Check for chat monitor settings (new system)
                self._check_auto_execute_for_message(message)
            
            # Refresh messages if current chat
            if message.chat_id == self.tg_current_chat_id:
                self._tg_display_messages_for_chat(message.chat_id)
        
        self.root.after(0, update)
    
    def _check_auto_execute_for_message(self, message) -> None:
        """Check if message should trigger auto-execution based on chat monitor settings"""
        if not message.x_links:
            return
        
        chat_id = message.chat_id
        message_id = getattr(message, 'message_id', None)
        
        # Run async check without blocking
        async def async_job():
            try:
                # Get monitor settings async
                settings = await self._async_get(
                    f"{self.server_url.get()}/api/chat-monitor/{chat_id}",
                    timeout=15
                )
                
                if not settings:
                    return  # No settings for this chat
                
                # Check if enabled
                if not settings.get("enabled", False):
                    return
                
                # Check daily limit
                today = date.today().isoformat()
                if settings.get("links_processed_today", 0) >= settings.get("max_links_per_day", 50):
                    self._log(f"⚠️ Daily limit reached for chat {message.chat_title}")
                    if self.tg_bot_manager:
                        thread_id = getattr(message, 'thread_id', None)
                        self._send_tg_reply(chat_id, message_id,
                            f"⚠️ Денний ліміт вичерпано ({settings.get('max_links_per_day', 50)} посилань)",
                            thread_id=thread_id)
                    return
                
                # Check keyword filters
                filter_keywords = settings.get("filter_keywords", [])
                if filter_keywords:
                    text_lower = (message.text or "").lower()
                    if not any(kw.lower() in text_lower for kw in filter_keywords):
                        return
                
                # Check exclude filters
                filter_exclude = settings.get("filter_exclude", [])
                if filter_exclude:
                    text_lower = (message.text or "").lower()
                    if any(kw.lower() in text_lower for kw in filter_exclude):
                        return
                
                # Check thread filter
                filter_thread_ids = settings.get("filter_thread_ids", [])
                thread_id = getattr(message, 'thread_id', 0) or 0
                if filter_thread_ids and thread_id not in filter_thread_ids:
                    return
                
                # Check user filter
                filter_from_users = settings.get("filter_from_users", [])
                if filter_from_users:
                    sender = (message.sender_name or "").lower().replace("@", "")
                    if not any(u.lower().replace("@", "") == sender for u in filter_from_users):
                        return
                
                # Get queue info async
                queue_info = await self._async_get_queue_info()
                
                # Create executions for each link in parallel
                created_executions = []
                tasks = []
                
                # Get existing executions to check for duplicates
                existing_executions = await self._async_get(
                    f"{self.server_url.get()}/api/link-executions",
                    timeout=10
                ) or []
                
                # Get links that are already being executed (pending or running)
                active_links = set()
                for exec_data in existing_executions:
                    if exec_data.get("status") in ("pending", "running"):
                        active_links.add(exec_data.get("link"))
                
                for link in message.x_links:
                    # Skip if this link is already being executed
                    if link in active_links:
                        self._log(f"⏭ Skipping duplicate link (already executing): {link[:50]}...")
                        continue
                    
                    self._log(f"🤖 Auto-executing from chat {message.chat_title}: {link}")
                    
                    # Get overrides from message (format: "100:30:0:0 https://x.com/...")
                    link_overrides = getattr(message, 'link_overrides', {})
                    link_override = link_overrides.get(link, {}) if link_overrides else {}
                    
                    # Get ratios from message
                    link_ratios = getattr(message, 'link_ratios', {})
                    action_ratios = link_ratios.get(link, {}) if link_ratios else {}
                    
                    # Determine accounts_count: override from message OR monitor settings
                    accounts_count = link_override.get('accounts_override') or settings.get("accounts_count", 5)
                    
                    # Determine actions: override from message OR monitor settings
                    actions_list = link_override.get('actions_list') or settings.get("actions", ["like"])
                    
                    # If no custom ratios, use monitor settings
                    if not action_ratios:
                        action_ratios = settings.get("action_ratios", {})
                    
                    # Log what we're doing
                    if link_override.get('accounts_override'):
                        counts = link_override.get('counts', {})
                        self._log(f"   📊 Custom format: {counts.get('view', 0)} views, {counts.get('like', 0)} likes -> {accounts_count} profiles")
                    
                    payload = {
                        "link": link,
                        "actions": actions_list,
                        "action_ratios": action_ratios,
                        "accounts_count": accounts_count,
                        "accounts_mode": settings.get("accounts_mode", "random"),
                        "delay_min": settings.get("delay_min", 5),
                        "delay_max": settings.get("delay_max", 30),
                        "source": "telegram",
                        "source_chat_id": chat_id,
                        "source_message": message.text[:200] if message.text else ""
                    }
                    
                    tasks.append(self._async_create_execution(payload, link, chat_id))
                
                # Run all execution creations in parallel
                results = await asyncio.gather(*tasks, return_exceptions=True)
                
                for result in results:
                    if isinstance(result, dict) and result.get("id"):
                        created_executions.append(result)
                
                # Send initial progress message
                if created_executions and self.tg_bot_manager:
                    thread_id = getattr(message, 'thread_id', None)
                    self._log(f"📊 Auto-execute: Sending initial progress with thread_id={thread_id}")
                    self._send_initial_progress(chat_id, message_id, settings, queue_info, created_executions, thread_id)
                        
            except Exception as e:
                self._log(f"✗ Auto-execute error: {e}")
        
        self._run_async(async_job())
    
    async def _async_create_execution(self, payload: dict, link: str, chat_id: int) -> Optional[dict]:
        """Create execution async and update counter"""
        result = await self._async_post(
            f"{self.server_url.get()}/api/link-executions",
            payload,
            timeout=15
        )
        
        if result and result.get("id"):
            self._log(f"✓ Auto-execution created: {result.get('id')}")
            # Increment counter async (fire and forget)
            asyncio.create_task(self._async_post(
                f"{self.server_url.get()}/api/chat-monitor/{chat_id}/increment-counter",
                timeout=10
            ))
            return {
                "id": result.get("id"),
                "link": link,
                "accounts_count": payload.get("accounts_count", 5)
            }
        else:
            self._log(f"✗ Failed to create auto-execution for {link}")
        return None
    
    async def _async_get_queue_info(self) -> dict:
        """Get queue info asynchronously"""
        result = await self._async_get(
            f"{self.server_url.get()}/api/link-executions",
            timeout=15
        )
        
        if result and isinstance(result, list):
            pending = [e for e in result if e.get("status") == "pending"]
            running = [e for e in result if e.get("status") == "running"]
            
            total_pending_accounts = sum(e.get("accounts_count", 5) for e in pending)
            avg_delay = 15
            estimated_minutes = (total_pending_accounts * avg_delay) / 60
            
            return {
                "pending_count": len(pending),
                "running_count": len(running),
                "total_pending_accounts": total_pending_accounts,
                "estimated_minutes": round(estimated_minutes, 1)
            }
        return {"pending_count": 0, "running_count": 0, "estimated_minutes": 0}
    
    def _get_queue_info(self) -> dict:
        """Get current execution queue information"""
        try:
            resp = requests.get(f"{self.server_url.get()}/api/link-executions", timeout=15)
            if resp.ok:
                executions = resp.json()
                pending = [e for e in executions if e.get("status") == "pending"]
                running = [e for e in executions if e.get("status") == "running"]
                
                # Estimate time
                total_pending_accounts = sum(e.get("accounts_count", 5) for e in pending)
                avg_delay = 15  # Average seconds per account
                estimated_minutes = (total_pending_accounts * avg_delay) / 60
                
                return {
                    "pending_count": len(pending),
                    "running_count": len(running),
                    "total_pending_accounts": total_pending_accounts,
                    "estimated_minutes": round(estimated_minutes, 1)
                }
        except Exception as e:
            self._log(f"ERR GET /api/link-executions: {e}")
        return {"pending_count": 0, "running_count": 0, "estimated_minutes": 0}
    
    def _send_tg_reply(self, chat_id: int, message_id: int, text: str, thread_id: int = None) -> None:
        """Send a simple reply to Telegram"""
        if not self.tg_bot_manager or not self.tg_bot_manager.is_running:
            return
        try:
            # Use the bot's stored event loop for thread-safe calls
            loop = self.tg_bot_manager.event_loop
            if loop and loop.is_running():
                asyncio.run_coroutine_threadsafe(
                    self.tg_bot_manager.send_reply(chat_id, text, message_id, message_thread_id=thread_id),
                    loop
                )
        except Exception as e:
            self._log(f"Failed to send TG reply: {e}")
    
    def _send_initial_progress(self, chat_id: int, message_id: int, settings: dict,
                                queue_info: dict, created_executions: list, thread_id: int = None) -> None:
        """Send ONE initial progress message for ALL executions from the same link"""
        if not self.tg_bot_manager or not created_executions:
            return

        # Use first execution's data (not monitor settings!) for accurate display
        first_exec = created_executions[0]

        # Get actions and ratios from EXECUTION data, not monitor settings
        actions = first_exec.get("actions", settings.get("actions", ["like"]))
        ratios = first_exec.get("action_ratios", settings.get("action_ratios", {}))
        total_accounts = first_exec.get("accounts_count", settings.get("accounts_count", 5))

        # Build actions string with ratios
        action_strs = []
        action_emojis = {"like": "❤️", "view": "👁", "retweet": "🔄", "comment": "💬"}
        for action in actions:
            ratio = ratios.get(action, 100)
            emoji = action_emojis.get(action, "⚡")
            if ratio < 100:
                action_strs.append(f"{emoji} {action} {ratio}%")
            else:
                action_strs.append(f"{emoji} {action}")

        # Get link short name
        link_short = first_exec["link"].split("/")[-1][:20] if "/" in first_exec["link"] else first_exec["link"][:25]
        
        # Build ONE message for all actions
        if queue_info["pending_count"] > 1:
            # There's a queue
            msg = (
                f"⏳ *В черзі...*\n\n"
                f"📎 `{link_short}...`\n"
                f"[░░░░░░░░░░] 0%\n"
                f"👥 0/{total_accounts} акаунтів\n"
                f"⚡ {', '.join(action_strs)}\n\n"
                f"📊 Перед вами: {queue_info['pending_count'] - 1} завдань\n"
                f"⏱ Приблизно: ~{queue_info['estimated_minutes']} хв"
            )
        else:
            # No queue, starting now
            msg = (
                f"⏳ *Виконання...*\n\n"
                f"📎 `{link_short}...`\n"
                f"[░░░░░░░░░░] 0%\n"
                f"👥 0/{total_accounts} акаунтів\n"
                f"✅ 0 | ❌ 0\n"
                f"⚡ {', '.join(action_strs)}\n"
                f"⏱ Залишилось: розраховується..."
            )
        
        try:
            # Send ONE message
            loop = self.tg_bot_manager.event_loop
            if loop and loop.is_running():
                future = asyncio.run_coroutine_threadsafe(
                    self.tg_bot_manager.send_reply(chat_id, msg, message_id, message_thread_id=thread_id),
                    loop
                )
                # Wait for result (message_id)
                sent_msg_id = future.result(timeout=10)
                
                if sent_msg_id:
                    # Update ALL executions with the SAME progress_message_id
                    for exec_data in created_executions:
                        exec_id = exec_data["id"]
                        try:
                            requests.patch(
                                f"{self.server_url.get()}/api/link-executions/{exec_id}/progress-message",
                                json={"progress_message_id": sent_msg_id},
                                timeout=10
                            )
                        except Exception as e:
                            self._log(f"Failed to save progress message ID: {e}")
                    
                    self._log(f"📊 Progress message {sent_msg_id} for {len(created_executions)} executions")
        except Exception as e:
            self._log(f"Failed to send initial progress: {e}")
    
    def _tg_execute_action(self, action: str) -> None:
        """Execute action on selected link using new execution system"""
        link = self.tg_selected_link.get().strip()
        if not link:
            messagebox.showwarning("Warning", "No link selected")
            return
        
        count = self.tg_accounts_count.get()
        mode = self.tg_accounts_mode.get()
        delay_min = self.tg_delay_min.get()
        delay_max = self.tg_delay_max.get()
        
        self._log(f"🚀 Creating execution: {action} on {link} with {count} accounts ({mode})")
        
        # Create link execution via new API
        def job():
            try:
                payload = {
                    "link": link,
                    "actions": [action.lower()],
                    "accounts_count": count,
                    "accounts_mode": mode,
                    "delay_min": delay_min,
                    "delay_max": delay_max,
                    "source": "telegram"
                }
                
                resp = requests.post(f"{self.server_url.get()}/api/link-executions", json=payload, timeout=15)
                if resp.ok:
                    result = resp.json()
                    self._log(f"✓ Execution created: {result.get('id')} - {action} on {link}")
                else:
                    self._log(f"✗ Failed to create execution: {resp.text}")
                    
            except Exception as e:
                self._log(f"✗ Error: {e}")
        
        self._run_bg(job)
    
    def _tg_open_chat_monitor_settings(self) -> None:
        """Open dialog to configure auto-monitoring for selected chat"""
        # Get selected chat
        if self.tg_bot_manager:
            chats = self.tg_bot_manager.get_chats()
        else:
            chats = self.tg_cached_chats
        
        sel = self.tg_chats_list.curselection()
        if not sel or sel[0] >= len(chats):
            messagebox.showwarning("Warning", "Please select a chat first")
            return
        
        chat = chats[sel[0]]
        chat_id = chat.chat_id
        chat_title = chat.title
        
        # Load current settings from server asynchronously
        async def load_settings():
            settings = await self._async_get(
                f"{self.server_url.get()}/api/chat-monitor/{chat_id}",
                timeout=15
            )
            return settings
        
        def on_settings_loaded(settings):
            self._show_chat_monitor_dialog(chat_id, chat_title, chat.type, settings)
        
        self._run_async(load_settings(), on_settings_loaded)
    
    def _show_chat_monitor_dialog(self, chat_id: int, chat_title: str, chat_type: str, settings: dict = None) -> None:
        """Show dialog to configure chat monitoring settings"""
        dialog = tk.Toplevel(self.root)
        dialog.title(f"Monitor Settings: {chat_title}")
        dialog.geometry("500x600")
        dialog.transient(self.root)
        dialog.grab_set()
        
        # Main frame with scrollbar
        main_frame = ttk.Frame(dialog, padding=10)
        main_frame.pack(fill="both", expand=True)
        
        row = 0
        
        # Chat info
        ttk.Label(main_frame, text=f"Chat: {chat_title}", font=("Segoe UI", 11, "bold")).grid(row=row, column=0, columnspan=2, sticky="w", pady=5)
        row += 1
        ttk.Label(main_frame, text=f"ID: {chat_id} | Type: {chat_type}", foreground="gray").grid(row=row, column=0, columnspan=2, sticky="w")
        row += 1
        
        ttk.Separator(main_frame, orient="horizontal").grid(row=row, column=0, columnspan=2, sticky="ew", pady=10)
        row += 1
        
        # Enabled checkbox
        enabled_var = tk.BooleanVar(value=settings.get("enabled", True) if settings else False)
        ttk.Checkbutton(main_frame, text="🟢 Enable Auto-Monitoring", variable=enabled_var).grid(row=row, column=0, columnspan=2, sticky="w", pady=5)
        row += 1
        
        # Actions with ratios
        ttk.Label(main_frame, text="Actions & Ratios:", font=("Segoe UI", 10, "bold")).grid(row=row, column=0, sticky="w", pady=5)
        row += 1
        
        current_actions = settings.get("actions", ["like"]) if settings else ["like"]
        current_ratios = settings.get("action_ratios", {}) if settings else {}
        action_vars = {}
        ratio_vars = {}
        
        actions_frame = ttk.Frame(main_frame)
        actions_frame.grid(row=row, column=0, columnspan=2, sticky="w", padx=10)
        
        # Header
        ttk.Label(actions_frame, text="Action", width=10).grid(row=0, column=0, sticky="w")
        ttk.Label(actions_frame, text="Enable", width=8).grid(row=0, column=1)
        ttk.Label(actions_frame, text="Ratio %", width=10).grid(row=0, column=2)
        ttk.Label(actions_frame, text="(% of accounts that perform this action)", foreground="gray").grid(row=0, column=3, sticky="w", padx=10)
        
        action_row = 1
        for action in ["view", "like", "retweet", "follow", "comment"]:
            ttk.Label(actions_frame, text=action.capitalize()).grid(row=action_row, column=0, sticky="w", pady=2)
            
            var = tk.BooleanVar(value=action in current_actions)
            action_vars[action] = var
            ttk.Checkbutton(actions_frame, variable=var).grid(row=action_row, column=1)
            
            ratio_var = tk.IntVar(value=current_ratios.get(action, 100))
            ratio_vars[action] = ratio_var
            ttk.Spinbox(actions_frame, from_=0, to=100, textvariable=ratio_var, width=5).grid(row=action_row, column=2, padx=5)
            
            action_row += 1
        row += 1
        
        ttk.Separator(main_frame, orient="horizontal").grid(row=row, column=0, columnspan=2, sticky="ew", pady=10)
        row += 1
        
        # Accounts count
        ttk.Label(main_frame, text="Accounts to use:").grid(row=row, column=0, sticky="w", pady=5)
        accounts_var = tk.IntVar(value=settings.get("accounts_count", 5) if settings else 5)
        ttk.Spinbox(main_frame, from_=1, to=100, textvariable=accounts_var, width=10).grid(row=row, column=1, sticky="w")
        row += 1
        
        # Accounts mode
        ttk.Label(main_frame, text="Selection mode:").grid(row=row, column=0, sticky="w", pady=5)
        mode_var = tk.StringVar(value=settings.get("accounts_mode", "random") if settings else "random")
        ttk.Combobox(main_frame, textvariable=mode_var, values=["random", "sequential", "all"], state="readonly", width=15).grid(row=row, column=1, sticky="w")
        row += 1
        
        # Delays
        ttk.Label(main_frame, text="Delay between accounts (sec):").grid(row=row, column=0, sticky="w", pady=5)
        delay_frame = ttk.Frame(main_frame)
        delay_frame.grid(row=row, column=1, sticky="w")
        delay_min_var = tk.IntVar(value=settings.get("delay_min", 5) if settings else 5)
        delay_max_var = tk.IntVar(value=settings.get("delay_max", 30) if settings else 30)
        ttk.Spinbox(delay_frame, from_=1, to=120, textvariable=delay_min_var, width=5).pack(side="left")
        ttk.Label(delay_frame, text=" - ").pack(side="left")
        ttk.Spinbox(delay_frame, from_=1, to=300, textvariable=delay_max_var, width=5).pack(side="left")
        row += 1
        
        ttk.Separator(main_frame, orient="horizontal").grid(row=row, column=0, columnspan=2, sticky="ew", pady=10)
        row += 1
        
        # Filters section
        ttk.Label(main_frame, text="Filters:", font=("Segoe UI", 10, "bold")).grid(row=row, column=0, sticky="w", pady=5)
        row += 1
        
        # Keywords filter
        ttk.Label(main_frame, text="Only if contains (comma-sep):").grid(row=row, column=0, sticky="w", pady=2)
        keywords_var = tk.StringVar(value=",".join(settings.get("filter_keywords", [])) if settings else "")
        ttk.Entry(main_frame, textvariable=keywords_var, width=40).grid(row=row, column=1, sticky="w")
        row += 1
        
        # Exclude filter
        ttk.Label(main_frame, text="Exclude if contains:").grid(row=row, column=0, sticky="w", pady=2)
        exclude_var = tk.StringVar(value=",".join(settings.get("filter_exclude", [])) if settings else "")
        ttk.Entry(main_frame, textvariable=exclude_var, width=40).grid(row=row, column=1, sticky="w")
        row += 1
        
        # Thread IDs filter
        ttk.Label(main_frame, text="Thread IDs (0=main, comma-sep):").grid(row=row, column=0, sticky="w", pady=2)
        threads_var = tk.StringVar(value=",".join(map(str, settings.get("filter_thread_ids", []))) if settings else "")
        ttk.Entry(main_frame, textvariable=threads_var, width=40).grid(row=row, column=1, sticky="w")
        row += 1
        
        # From users filter
        ttk.Label(main_frame, text="Only from users (@user):").grid(row=row, column=0, sticky="w", pady=2)
        users_var = tk.StringVar(value=",".join(settings.get("filter_from_users", [])) if settings else "")
        ttk.Entry(main_frame, textvariable=users_var, width=40).grid(row=row, column=1, sticky="w")
        row += 1
        
        ttk.Separator(main_frame, orient="horizontal").grid(row=row, column=0, columnspan=2, sticky="ew", pady=10)
        row += 1
        
        # Limits section
        ttk.Label(main_frame, text="Limits:", font=("Segoe UI", 10, "bold")).grid(row=row, column=0, sticky="w", pady=5)
        row += 1
        
        ttk.Label(main_frame, text="Max links per hour:").grid(row=row, column=0, sticky="w", pady=2)
        max_hour_var = tk.IntVar(value=settings.get("max_links_per_hour", 10) if settings else 10)
        ttk.Spinbox(main_frame, from_=1, to=100, textvariable=max_hour_var, width=10).grid(row=row, column=1, sticky="w")
        row += 1
        
        ttk.Label(main_frame, text="Max links per day:").grid(row=row, column=0, sticky="w", pady=2)
        max_day_var = tk.IntVar(value=settings.get("max_links_per_day", 50) if settings else 50)
        ttk.Spinbox(main_frame, from_=1, to=500, textvariable=max_day_var, width=10).grid(row=row, column=1, sticky="w")
        row += 1
        
        # Stats display
        if settings:
            ttk.Separator(main_frame, orient="horizontal").grid(row=row, column=0, columnspan=2, sticky="ew", pady=10)
            row += 1
            ttk.Label(main_frame, text="Stats:", font=("Segoe UI", 10, "bold")).grid(row=row, column=0, sticky="w", pady=5)
            row += 1
            stats_text = f"Today: {settings.get('links_processed_today', 0)} | Total: {settings.get('links_processed_total', 0)}"
            ttk.Label(main_frame, text=stats_text, foreground="gray").grid(row=row, column=0, columnspan=2, sticky="w")
            row += 1
        
        # Buttons
        btn_frame = ttk.Frame(main_frame)
        btn_frame.grid(row=row, column=0, columnspan=2, pady=20)
        
        def save_settings():
            # Collect all settings
            selected_actions = [a for a, v in action_vars.items() if v.get()]
            if not selected_actions:
                selected_actions = ["like"]
            
            # Collect action ratios
            action_ratios = {a: ratio_vars[a].get() for a in selected_actions}
            
            # Parse filters
            keywords = [k.strip() for k in keywords_var.get().split(",") if k.strip()]
            exclude = [k.strip() for k in exclude_var.get().split(",") if k.strip()]
            users = [u.strip() for u in users_var.get().split(",") if u.strip()]
            try:
                threads = [int(t.strip()) for t in threads_var.get().split(",") if t.strip()]
            except:
                threads = []
            
            payload = {
                "chat_title": chat_title,
                "chat_type": chat_type,
                "enabled": enabled_var.get(),
                "actions": selected_actions,
                "action_ratios": action_ratios,
                "accounts_count": accounts_var.get(),
                "accounts_mode": mode_var.get(),
                "delay_min": delay_min_var.get(),
                "delay_max": delay_max_var.get(),
                "filter_keywords": keywords,
                "filter_exclude": exclude,
                "filter_thread_ids": threads,
                "filter_from_users": users,
                "max_links_per_hour": max_hour_var.get(),
                "max_links_per_day": max_day_var.get(),
            }
            
            # Async save
            async def async_save():
                result = await self._async_post(
                    f"{self.server_url.get()}/api/chat-monitor/{chat_id}",
                    payload,
                    timeout=15
                )
                return result is not None
            
            def on_save_complete(success):
                if success:
                    self._log(f"✓ Saved monitor settings for {chat_title}")
                    dialog.destroy()
                else:
                    self._log(f"✗ Failed to save settings")
            
            self._run_async(async_save(), on_save_complete)
        
        def delete_settings():
            async def async_delete():
                return await self._async_delete(
                    f"{self.server_url.get()}/api/chat-monitor/{chat_id}",
                    timeout=15
                )
            
            def on_delete_complete(success):
                if success:
                    self._log(f"✓ Deleted monitor settings for {chat_title}")
                    dialog.destroy()
            
            self._run_async(async_delete(), on_delete_complete)
        
        ttk.Button(btn_frame, text="💾 Save", command=save_settings).pack(side="left", padx=10)
        if settings:
            ttk.Button(btn_frame, text="🗑 Delete", command=delete_settings).pack(side="left", padx=10)
        ttk.Button(btn_frame, text="Cancel", command=dialog.destroy).pack(side="left", padx=10)
    
    def _tg_use_preset(self) -> None:
        """Apply preset to selected link"""
        link = self.tg_selected_link.get().strip()
        if not link:
            messagebox.showwarning("Warning", "No link selected")
            return
        
        # Show preset selection dialog
        if not self.action_presets:
            messagebox.showinfo("Info", "No presets defined. Create one in Presets tab.")
            return
        
        # Simple selection dialog
        dialog = tk.Toplevel(self.root)
        dialog.title("Select Preset")
        dialog.geometry("300x200")
        dialog.transient(self.root)
        
        ttk.Label(dialog, text="Select preset to apply:").pack(pady=10)
        
        preset_var = tk.StringVar()
        preset_list = list(self.action_presets.keys())
        combo = ttk.Combobox(dialog, textvariable=preset_var, values=preset_list, state="readonly")
        combo.pack(pady=10)
        if preset_list:
            combo.current(0)
        
        def apply():
            preset_id = preset_var.get()
            if preset_id and preset_id in self.action_presets:
                dialog.destroy()
                self._execute_preset_on_link(link, self.action_presets[preset_id])
        
        ttk.Button(dialog, text="Apply", command=apply).pack(pady=10)
    
    def _execute_preset_on_link(self, link: str, preset: dict) -> None:
        """Execute preset actions on a link using new execution system"""
        actions = preset.get("actions", [])
        
        if not actions:
            self._log("Preset has no actions defined")
            return
        
        payload = {
            "link": link,
            "actions": actions,  # Already lowercase from preset
            "accounts_count": preset.get("accounts_count", 5),
            "accounts_mode": preset.get("accounts_mode", "random"),
            "delay_min": preset.get("delay_min", 5),
            "delay_max": preset.get("delay_max", 30),
            "source": "preset",
            "preset_id": preset.get("id")
        }
        
        async def async_create():
            result = await self._async_post(
                f"{self.server_url.get()}/api/link-executions",
                payload,
                timeout=15
            )
            if result and result.get("id"):
                self._log(f"✓ Preset '{preset.get('name')}' applied to {link} (ID: {result.get('id')})")
            else:
                self._log(f"✗ Failed to apply preset")
        
        self._run_async(async_create())
    
    # Preset management methods
    def _load_presets(self) -> None:
        """Load presets from data.json"""
        try:
            data_path = Path(__file__).parent / "data.json"
            if data_path.exists():
                data = json.loads(data_path.read_text(encoding="utf-8"))
                self.action_presets = data.get("presets", {})
                self._refresh_presets_list()
        except Exception as e:
            self._log(f"Failed to load presets: {e}")
    
    def _save_presets(self) -> None:
        """Save presets to data.json"""
        try:
            data_path = Path(__file__).parent / "data.json"
            data = {}
            if data_path.exists():
                data = json.loads(data_path.read_text(encoding="utf-8"))
            data["presets"] = self.action_presets
            data_path.write_text(json.dumps(data, indent=2), encoding="utf-8")
        except Exception as e:
            self._log(f"Failed to save presets: {e}")
    
    def _refresh_presets_list(self) -> None:
        """Refresh presets listbox"""
        self.presets_list.delete(0, "end")
        for pid, preset in self.action_presets.items():
            status = "✓" if preset.get("enabled", True) else "✗"
            auto = "🔄" if preset.get("auto_execute", False) else ""
            self.presets_list.insert("end", f"{status} {preset.get('name', pid)} {auto}")
    
    def _on_preset_select(self, event) -> None:
        """Handle preset selection"""
        sel = self.presets_list.curselection()
        if not sel:
            return
        
        idx = sel[0]
        preset_ids = list(self.action_presets.keys())
        if idx < len(preset_ids):
            preset = self.action_presets[preset_ids[idx]]
            self._load_preset_to_form(preset)
    
    def _load_preset_to_form(self, preset: dict) -> None:
        """Load preset data into form"""
        self.preset_name.set(preset.get("name", ""))
        self.preset_enabled.set(preset.get("enabled", True))
        self.preset_pattern.set(preset.get("link_pattern", ""))
        self.preset_keywords.set(",".join(preset.get("keywords", [])))
        
        actions = preset.get("actions", [])
        self.preset_action_view.set("view" in actions)
        self.preset_action_like.set("like" in actions)
        self.preset_action_retweet.set("retweet" in actions)
        self.preset_action_follow.set("follow" in actions)
        self.preset_action_comment.set("comment" in actions)
        
        self.preset_comments.delete("1.0", "end")
        self.preset_comments.insert("1.0", "\n".join(preset.get("comment_templates", [])))
        
        self.preset_accounts.set(preset.get("accounts_count", 5))
        self.preset_mode.set(preset.get("accounts_mode", "random"))
        self.preset_delay_min.set(preset.get("delay_min", 5))
        self.preset_delay_max.set(preset.get("delay_max", 30))
        self.preset_account_delay.set(preset.get("delay_between_accounts", 2))
        self.preset_auto_execute.set(preset.get("auto_execute", False))
        self.preset_execute_delay.set(preset.get("execute_after_delay", 0))
    
    def _new_preset(self) -> None:
        """Create new preset"""
        import uuid
        preset_id = str(uuid.uuid4())[:8]
        self.action_presets[preset_id] = {
            "id": preset_id,
            "name": f"New Preset {len(self.action_presets) + 1}",
            "enabled": True,
            "link_pattern": r"(twitter\.com|x\.com)",
            "keywords": [],
            "actions": ["like"],
            "comment_templates": [],
            "accounts_count": 5,
            "accounts_mode": "random",
            "delay_min": 5,
            "delay_max": 30,
            "delay_between_accounts": 2,
            "auto_execute": False,
            "execute_after_delay": 0
        }
        self._save_presets()
        self._refresh_presets_list()
        self.presets_list.selection_clear(0, "end")
        self.presets_list.selection_set("end")
        self._load_preset_to_form(self.action_presets[preset_id])
    
    def _duplicate_preset(self) -> None:
        """Duplicate selected preset"""
        sel = self.presets_list.curselection()
        if not sel:
            return
        
        import uuid
        idx = sel[0]
        preset_ids = list(self.action_presets.keys())
        if idx < len(preset_ids):
            original = self.action_presets[preset_ids[idx]].copy()
            new_id = str(uuid.uuid4())[:8]
            original["id"] = new_id
            original["name"] = original.get("name", "") + " (copy)"
            self.action_presets[new_id] = original
            self._save_presets()
            self._refresh_presets_list()
    
    def _delete_preset(self) -> None:
        """Delete selected preset"""
        sel = self.presets_list.curselection()
        if not sel:
            return
        
        idx = sel[0]
        preset_ids = list(self.action_presets.keys())
        if idx < len(preset_ids):
            del self.action_presets[preset_ids[idx]]
            self._save_presets()
            self._refresh_presets_list()
    
    def _save_preset(self) -> None:
        """Save current preset form to storage"""
        sel = self.presets_list.curselection()
        if not sel:
            messagebox.showwarning("Warning", "Select a preset first")
            return
        
        idx = sel[0]
        preset_ids = list(self.action_presets.keys())
        if idx >= len(preset_ids):
            return
        
        preset_id = preset_ids[idx]
        
        # Collect actions
        actions = []
        if self.preset_action_view.get(): actions.append("view")
        if self.preset_action_like.get(): actions.append("like")
        if self.preset_action_retweet.get(): actions.append("retweet")
        if self.preset_action_follow.get(): actions.append("follow")
        if self.preset_action_comment.get(): actions.append("comment")
        
        # Collect keywords
        keywords = [k.strip() for k in self.preset_keywords.get().split(",") if k.strip()]
        
        # Collect comments
        comments = [c.strip() for c in self.preset_comments.get("1.0", "end").strip().split("\n") if c.strip()]
        
        self.action_presets[preset_id] = {
            "id": preset_id,
            "name": self.preset_name.get(),
            "enabled": self.preset_enabled.get(),
            "link_pattern": self.preset_pattern.get(),
            "keywords": keywords,
            "actions": actions,
            "comment_templates": comments,
            "accounts_count": self.preset_accounts.get(),
            "accounts_mode": self.preset_mode.get(),
            "delay_min": self.preset_delay_min.get(),
            "delay_max": self.preset_delay_max.get(),
            "delay_between_accounts": self.preset_account_delay.get(),
            "auto_execute": self.preset_auto_execute.get(),
            "execute_after_delay": self.preset_execute_delay.get()
        }
        
        self._save_presets()
        self._refresh_presets_list()
        self._log(f"✓ Preset '{self.preset_name.get()}' saved")

    # ==================== END TELEGRAM ====================
    
    def _console_log(self, msg: str) -> None:
        """Log to console window with batching for UI performance"""
        if not self.console_text:
            return
        
        # Batch multiple log messages to reduce UI updates
        if not hasattr(self, '_console_buffer'):
            self._console_buffer = []
            self._console_flush_scheduled = False
        
        self._console_buffer.append(msg)
        
        # Schedule flush if not already scheduled
        if not self._console_flush_scheduled:
            self._console_flush_scheduled = True
            self.root.after(50, self._flush_console_buffer)  # 50ms batching
    
    def _flush_console_buffer(self) -> None:
        """Flush console buffer to UI"""
        if not self.console_text or not hasattr(self, '_console_buffer'):
            return
        
        self._console_flush_scheduled = False
        
        if not self._console_buffer:
            return
        
        # Join all buffered messages
        text = "\n".join(self._console_buffer) + "\n"
        self._console_buffer.clear()
        
        # Insert and scroll in one operation
        self.console_text.insert("end", text)
        self.console_text.see("end")


def run_server_blocking() -> None:
    import uvicorn

    uvicorn.run("main:app", host="0.0.0.0", port=8000, reload=False, log_level="info")


if __name__ == "__main__":
    if tk is None:
        run_server_blocking()
    else:
        root = tk.Tk()
        gui_app = GuiApp(root)
        
        # Add logging handler to GUI console
        handler = GuiLoggingHandler(gui_app)
        handler.setFormatter(logging.Formatter('%(asctime)s - %(name)s - %(levelname)s - %(message)s'))
        logging.getLogger().addHandler(handler)
        logging.getLogger("manager").addHandler(handler)
        logging.getLogger("adspower").addHandler(handler)
        logging.getLogger("uvicorn").addHandler(handler)
        
        server_thread = threading.Thread(target=run_server_blocking, daemon=True)
        server_thread.start()
        
        root.mainloop()
