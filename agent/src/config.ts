export interface AgentConfig {
  serverUrl: string;
  wsUrl: string;
  accountHash: string;
  nickname?: string;
  heartbeatInterval: number;
}

export async function getConfig(): Promise<AgentConfig> {
  const result = await chrome.storage.local.get(['config']);
  
  return result.config || {
    // Default to Python manager backend
    serverUrl: 'http://localhost:8000',
    wsUrl: 'ws://localhost:8000/ws',
    accountHash: '',
    nickname: '',
    heartbeatInterval: 30000
  };
}

export async function saveConfig(config: AgentConfig): Promise<void> {
  await chrome.storage.local.set({ config });
}
