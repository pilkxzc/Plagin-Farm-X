export interface AgentConfig {
  serverUrl: string;
  wsUrl: string;
  accountHash: string;
  heartbeatInterval: number;
}

export async function getConfig(): Promise<AgentConfig> {
  const result = await chrome.storage.local.get(['config']);
  
  return result.config || {
    serverUrl: 'http://localhost:3000',
    wsUrl: 'ws://localhost:3001',
    accountHash: '',
    heartbeatInterval: 30000
  };
}

export async function saveConfig(config: AgentConfig): Promise<void> {
  await chrome.storage.local.set({ config });
}
