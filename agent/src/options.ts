import { saveConfig, getConfig } from './config';

async function computeHash(input: string): Promise<string> {
  const normalized = input.trim().toLowerCase();
  const encoder = new TextEncoder();
  const data = encoder.encode(normalized);
  const hashBuffer = await crypto.subtle.digest('SHA-256', data);
  const hashArray = Array.from(new Uint8Array(hashBuffer));
  return hashArray.map((b) => b.toString(16).padStart(2, '0')).join('');
}

document.addEventListener('DOMContentLoaded', async () => {
  const form = document.getElementById('config-form') as HTMLFormElement;
  const nicknameInput = document.getElementById('nickname') as HTMLInputElement;
  const accountInput = document.getElementById('accountHash') as HTMLInputElement;
  const serverInput = document.getElementById('serverUrl') as HTMLInputElement;
  const wsInput = document.getElementById('wsUrl') as HTMLInputElement;
  const status = document.getElementById('status') as HTMLDivElement;
  const connectState = document.getElementById('connect-state') as HTMLDivElement;

  const config = await getConfig();
  nicknameInput.value = config.nickname || '';
  accountInput.value = config.accountHash || '';
  serverInput.value = config.serverUrl;
  wsInput.value = config.wsUrl;

  const updateConnectState = async () => {
    const { lastStatus } = await chrome.storage.local.get(['lastStatus']);
    if (!lastStatus) {
      connectState.textContent = 'Status: unknown';
      connectState.style.color = 'gray';
      return;
    }
    connectState.textContent = `Status: ${lastStatus.status}${lastStatus.detail ? ' - ' + lastStatus.detail : ''}`;
    connectState.style.color = lastStatus.status === 'connected' ? 'green' : lastStatus.status === 'error' ? 'red' : 'orange';
  };
  await updateConnectState();
  setInterval(updateConnectState, 3000);

  nicknameInput.addEventListener('input', async () => {
    if (!nicknameInput.value.trim()) {
      accountInput.value = '';
      return;
    }
    accountInput.value = await computeHash(nicknameInput.value);
  });

  form.addEventListener('submit', async (e) => {
    e.preventDefault();
    const nickname = nicknameInput.value.trim();
    const hashInput = accountInput.value.trim().toLowerCase();

    if (!nickname && !hashInput) {
      status.textContent = 'Enter nickname or paste hash';
      status.style.color = 'red';
      return;
    }

    const accountHash = hashInput || (await computeHash(nickname));

    await saveConfig({
      serverUrl: serverInput.value.trim(),
      wsUrl: wsInput.value.trim(),
      accountHash,
      nickname,
      heartbeatInterval: config.heartbeatInterval || 30000
    });
    status.style.color = 'green';
    status.textContent = 'Saved';
    setTimeout(() => (status.textContent = ''), 1500);
  });
});
