import { getConfig, saveConfig } from './config';

// Compute SHA-256 hash
async function computeHash(input: string): Promise<string> {
  const normalized = input.trim().toLowerCase();
  const encoder = new TextEncoder();
  const data = encoder.encode(normalized);
  const hashBuffer = await crypto.subtle.digest('SHA-256', data);
  const hashArray = Array.from(new Uint8Array(hashBuffer));
  return hashArray.map((b) => b.toString(16).padStart(2, '0')).join('');
}

async function registerAccount(serverUrl: string, accountHash: string, nickname?: string): Promise<void> {
  try {
    const res = await fetch(`${serverUrl}/api/accounts`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ account_hash: accountHash, nickname: nickname || null, type: 'normal' })
    });

    if (res.status === 409) {
      return; // already exists
    }

    if (!res.ok) {
      console.error('Failed to register account', await res.text());
    } else {
      console.log('Account registered:', nickname || accountHash.slice(0, 8));
    }
  } catch (err) {
    console.error('Error registering account', err);
  }
}

// Extract nickname from X.com profile page
async function extractNicknameFromTab(tabId: number): Promise<string | null> {
  try {
    const results = await chrome.scripting.executeScript({
      target: { tabId },
      func: () => {
        // Try multiple selectors to find the @username
        const selectors = [
          // Profile page - username in header
          'div[data-testid="UserName"] span[class*="css-1jxf684"]',
          'span.css-1jxf684.r-bcqeeo.r-1ttztb7.r-qvutc0.r-poiln3',
          'span.css-1jxf684',
          // Sidebar profile link
          'a[data-testid="AppTabBar_Profile_Link"]',
        ];
        
        for (let i = 0; i < selectors.length; i++) {
          const sel = selectors[i];
          const elements = document.querySelectorAll(sel);
          for (let j = 0; j < elements.length; j++) {
            const el = elements[j];
            const text = (el.textContent || '').trim();
            // Check if it's a valid @username
            if (text.startsWith('@') && text.length > 1 && text.length <= 16) {
              const username = text.slice(1);
              if (/^[A-Za-z0-9_]{1,15}$/.test(username)) {
                return text;
              }
            }
            // Check href for profile link
            if (el instanceof HTMLAnchorElement) {
              const href = el.getAttribute('href') || '';
              const match = href.match(/^\/([A-Za-z0-9_]{1,15})$/);
              if (match) {
                return '@' + match[1];
              }
            }
          }
        }
        return null;
      }
    });
    
    if (results && results[0] && results[0].result) {
      return results[0].result;
    }
  } catch (err) {
    console.error('Error extracting nickname:', err);
  }
  return null;
}

// Auto-setup: navigate to X.com and extract nickname
async function autoSetupAccount(): Promise<{ nickname: string; hash: string } | null> {
  console.log('Auto-setup: No account hash found, navigating to X.com...');
  
  try {
    // Create tab and navigate to X.com/home
    const tab = await chrome.tabs.create({ url: 'https://x.com/home', active: true });
    if (!tab.id) return null;
    
    // Wait for page to load
    await new Promise<void>((resolve) => {
      const listener = (tabId: number, info: chrome.tabs.TabChangeInfo) => {
        if (tabId === tab.id && info.status === 'complete') {
          chrome.tabs.onUpdated.removeListener(listener);
          resolve();
        }
      };
      chrome.tabs.onUpdated.addListener(listener);
      // Timeout after 30 seconds
      setTimeout(() => {
        chrome.tabs.onUpdated.removeListener(listener);
        resolve();
      }, 30000);
    });
    
    // Wait a bit for dynamic content
    await new Promise(r => setTimeout(r, 3000));
    
    // Try to extract nickname
    let nickname = await extractNicknameFromTab(tab.id);
    
    // If not found on home, try navigating to profile
    if (!nickname) {
      console.log('Trying to navigate to profile page...');
      
      // Try to get profile URL from sidebar
      const profileUrls = await chrome.scripting.executeScript({
        target: { tabId: tab.id },
        func: () => {
          const link = document.querySelector('a[data-testid="AppTabBar_Profile_Link"]');
          return link ? link.getAttribute('href') : null;
        }
      });
      
      if (profileUrls && profileUrls[0] && profileUrls[0].result) {
        const profilePath = profileUrls[0].result;
        await chrome.tabs.update(tab.id, { url: `https://x.com${profilePath}` });
        await new Promise(r => setTimeout(r, 3000));
        nickname = await extractNicknameFromTab(tab.id);
      }
    }
    
    // Close tab
    await chrome.tabs.remove(tab.id);
    
    if (nickname) {
      const hash = await computeHash(nickname);
      console.log('Auto-setup complete:', nickname, '->', hash.slice(0, 8));
      return { nickname, hash };
    }
    
    console.log('Auto-setup: Could not extract nickname');
    return null;
  } catch (err) {
    console.error('Auto-setup error:', err);
    return null;
  }
}

interface AgentCommand {
  type: string;
  command_id: string;
  execution_id: string;
  params: {
    url?: string;
    seconds?: number;
    selector?: string;
  };
}

interface ExecutionContext {
  execution_id: string;
  tabId: number;
  windowId?: number;
}

class AgentConnection {
  private ws: WebSocket | null = null;
  private reconnectTimer: number | null = null;
  private heartbeatTimer: number | null = null;
  private activeExecutions: Map<string, ExecutionContext> = new Map();
  private autoSetupAttempts: number = 0;
  private static readonly MAX_AUTO_SETUP_ATTEMPTS = 3;

  private async setStatus(status: string, detail?: string): Promise<void> {
    await chrome.storage.local.set({ lastStatus: { status, detail, ts: Date.now() } });
  }

  async connect(): Promise<void> {
    let config = await getConfig();

    // Auto-setup if no account hash configured
    if (!config.accountHash) {
      // Check if we've exceeded max attempts
      if (this.autoSetupAttempts >= AgentConnection.MAX_AUTO_SETUP_ATTEMPTS) {
        console.error(`Auto-setup failed after ${this.autoSetupAttempts} attempts. Please configure manually in extension options.`);
        await this.setStatus('setup_failed', `Auto-setup failed after ${this.autoSetupAttempts} attempts. Please open extension options and configure manually.`);
        // Don't schedule reconnect - user must configure manually
        return;
      }
      
      this.autoSetupAttempts++;
      console.log(`No account hash - attempting auto-setup (attempt ${this.autoSetupAttempts}/${AgentConnection.MAX_AUTO_SETUP_ATTEMPTS})...`);
      await this.setStatus('auto_setup', `Detecting Twitter account... (attempt ${this.autoSetupAttempts}/${AgentConnection.MAX_AUTO_SETUP_ATTEMPTS})`);
      
      const result = await autoSetupAccount();
      
      if (result) {
        // Save to config
        config = {
          ...config,
          accountHash: result.hash,
          nickname: result.nickname
        };
        await saveConfig(config);
        console.log('Auto-setup saved:', result.nickname);
        await this.setStatus('auto_setup_done', `Found: ${result.nickname}`);
        // Reset attempts counter on success
        this.autoSetupAttempts = 0;
      } else {
        console.error(`Auto-setup attempt ${this.autoSetupAttempts} failed`);
        if (this.autoSetupAttempts >= AgentConnection.MAX_AUTO_SETUP_ATTEMPTS) {
          await this.setStatus('setup_failed', 'Could not detect Twitter account. Please open extension options and set account hash manually.');
          // Don't schedule reconnect
          return;
        }
        await this.setStatus('auto_setup_retry', `Attempt ${this.autoSetupAttempts} failed. Retrying in 10 seconds...`);
        // Schedule retry with longer delay
        this.scheduleReconnect(10000);
        return;
      }
    }

    await registerAccount(config.serverUrl, config.accountHash, config.nickname);

    try {
      // Always send account_hash as query param (required by Python manager ws)
      const url = config.wsUrl.includes('?')
        ? `${config.wsUrl}&account_hash=${encodeURIComponent(config.accountHash)}`
        : `${config.wsUrl}?account_hash=${encodeURIComponent(config.accountHash)}`;

      console.log('WS connecting to', url);

      this.ws = new WebSocket(url);

      this.ws.onopen = () => {
        console.log('Connected to server');
        this.setStatus('connected');
        this.authenticate(config.accountHash);
        this.startHeartbeat(config.accountHash, config.heartbeatInterval);
      };

      this.ws.onmessage = (event) => {
        this.handleMessage(JSON.parse(event.data));
      };

      this.ws.onclose = () => {
        console.log('Disconnected from server');
        this.setStatus('disconnected');
        this.scheduleReconnect();
      };

      this.ws.onerror = (error) => {
        console.error('WebSocket error:', error);
        this.setStatus('error', String(error));
      };
    } catch (error) {
      console.error('Failed to connect:', error);
      this.setStatus('error', String(error));
      this.scheduleReconnect();
    }
  }

  private authenticate(accountHash: string): void {
    this.send({
      type: 'auth',
      account_hash: accountHash
    });
  }

  private startHeartbeat(accountHash: string, interval: number): void {
    if (this.heartbeatTimer) {
      clearInterval(this.heartbeatTimer);
    }

    this.heartbeatTimer = setInterval(() => {
      this.send({
        type: 'heartbeat',
        account_hash: accountHash,
        timestamp: new Date().toISOString(),
        active_executions: Array.from(this.activeExecutions.keys())
      });
    }, interval) as any;
  }

  private scheduleReconnect(delay: number = 5000): void {
    if (this.reconnectTimer) {
      clearTimeout(this.reconnectTimer);
    }

    this.reconnectTimer = setTimeout(() => {
      console.log('Attempting to reconnect...');
      this.connect();
    }, delay) as any;
  }

  private handleMessage(message: any): void {
    const { type } = message;

    switch (type) {
      case 'auth_success':
        console.log('Authentication successful');
        this.setStatus('connected');
        break;
      case 'command': {
        // Python manager sends a batch in `commands`
        const cmds = (message as any).commands as AgentCommand[] | undefined;
        if (Array.isArray(cmds) && cmds.length) {
          cmds.reduce((p, cmd) => p.then(() => this.handleCommand(cmd)), Promise.resolve())
            .catch((err) => {
              console.error('Command batch failed', err);
            });
        } else {
          this.handleCommand(message as AgentCommand);
        }
        break;
      }
      case 'error':
        console.error('Server error:', message.message);
        this.setStatus('error', message.message);
        break;
      default:
        console.warn('Unknown message type:', type);
    }
  }

  private async handleCommand(command: AgentCommand): Promise<void> {
    const { execution_id, type, params } = command;

    try {
      switch (type) {
        case 'open_url':
          await this.openUrl(execution_id, params.url!);
          break;
        case 'wait':
          await this.wait(execution_id, params.seconds!);
          break;
        case 'click':
          await this.click(execution_id, params.selector!);
          break;
        case 'close':
          await this.closeTab(execution_id);
          break;
      }
    } catch (error) {
      this.sendStatus(execution_id, 'failed', undefined, (error as Error).message);
    }
  }

  private async openUrl(execution_id: string, url: string): Promise<void> {
    this.sendStatus(execution_id, 'running', 'Opening URL');

    // Open and focus the tab to keep user-visible ordering
    const tab = await chrome.tabs.create({ url, active: true });
    
    this.activeExecutions.set(execution_id, {
      execution_id,
      tabId: tab.id!,
      windowId: tab.windowId
    });

    // Wait for page to load
    await new Promise<void>((resolve) => {
      const listener = (tabId: number, changeInfo: chrome.tabs.TabChangeInfo) => {
        if (tabId === tab.id && changeInfo.status === 'complete') {
          chrome.tabs.onUpdated.removeListener(listener);
          resolve();
        }
      };
      chrome.tabs.onUpdated.addListener(listener);
    });

    // Give the page a moment to fully render dynamic content
    await new Promise((res) => setTimeout(res, 1500));

    this.sendStatus(execution_id, 'running', 'Page loaded');
  }

  private async focusTab(execution_id: string): Promise<void> {
    const context = this.activeExecutions.get(execution_id);
    if (!context) return;
    const tab = await chrome.tabs.get(context.tabId).catch(() => null);
    if (!tab) return;
    if (typeof tab.windowId === 'number') {
      await chrome.windows.update(tab.windowId, { focused: true }).catch(() => {});
    }
    await chrome.tabs.update(context.tabId, { active: true }).catch(() => {});
  }

  private async wait(execution_id: string, seconds: number): Promise<void> {
    await this.focusTab(execution_id);
    this.sendStatus(execution_id, 'running', `Waiting ${seconds}s`);
    
    await new Promise(resolve => setTimeout(resolve, seconds * 1000));
    
    this.sendStatus(execution_id, 'running', 'Wait completed');
  }

  private async click(execution_id: string, selector: string): Promise<void> {
    const context = this.activeExecutions.get(execution_id);
    if (!context) {
      throw new Error('Execution context not found');
    }

    await this.focusTab(execution_id);

    this.sendStatus(execution_id, 'running', `Clicking ${selector}`);

    await chrome.scripting.executeScript({
      target: { tabId: context.tabId },
      func: async (sel: string) => {
        const candidates: string[] = [sel];
        const lower = sel.toLowerCase();
        if (lower.includes('like')) {
          candidates.push(
            'button[aria-label*="like" i]',
            '[data-testid*="like" i]',
            '[data-testid="like" i]',
            'svg[aria-label*="like" i]',
            'svg[viewBox="0 0 24 24"][aria-hidden="true"][class*="r-yyyyoo"]',
            'svg[viewBox="0 0 24 24"][aria-hidden="true"][class*="r-4qtqp9"]'
          );
        }

        // Wait-and-retry loop to give page time to render
        const wait = (ms: number) => new Promise(res => setTimeout(res, ms));
        for (let attempt = 0; attempt < 5; attempt++) {
          let found: HTMLElement | null = null;
          for (const c of candidates) {
            const el = document.querySelector(c) as HTMLElement | null;
            if (el) {
              found = el;
              break;
            }
          }
          if (found) {
            try {
              found.scrollIntoView({ behavior: 'smooth', block: 'center' });
              const evt = new MouseEvent('click', { bubbles: true, cancelable: true, view: window });
              found.dispatchEvent(evt);
              return { ok: true };
            } catch (e) {
              return { ok: false, reason: (e as Error).message };
            }
          }
          await wait(400); // allow content to render
        }
        return { ok: false, reason: 'not_found_after_retries' };
      },
      args: [selector]
    });

    // Post-click delay to let UI settle
    await new Promise((res) => setTimeout(res, 1000));

    this.sendStatus(execution_id, 'running', 'Click completed');
  }

  private async closeTab(execution_id: string): Promise<void> {
    const context = this.activeExecutions.get(execution_id);
    if (!context) {
      throw new Error('Execution context not found');
    }

    await chrome.tabs.remove(context.tabId);
    this.activeExecutions.delete(execution_id);
    
    this.sendStatus(execution_id, 'success', 'Execution completed');
  }

  private sendStatus(
    execution_id: string,
    status: 'queued' | 'running' | 'success' | 'failed',
    log?: string,
    error?: string
  ): void {
    this.send({
      type: 'status',
      execution_id,
      status,
      log,
      error,
      timestamp: new Date().toISOString()
    });
  }

  private send(data: any): void {
    if (this.ws && this.ws.readyState === WebSocket.OPEN) {
      this.ws.send(JSON.stringify(data));
    }
  }

  disconnect(): void {
    if (this.heartbeatTimer) {
      clearInterval(this.heartbeatTimer);
    }
    if (this.reconnectTimer) {
      clearTimeout(this.reconnectTimer);
    }
    if (this.ws) {
      this.ws.close();
    }
  }
}

// Initialize connection
const connection = new AgentConnection();
connection.connect();

// Handle extension lifecycle
chrome.runtime.onStartup.addListener(() => {
  connection.connect();
});

chrome.runtime.onSuspend.addListener(() => {
  connection.disconnect();
});
