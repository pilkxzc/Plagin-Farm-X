import { saveConfig, getConfig } from './config';

document.addEventListener('DOMContentLoaded', async () => {
  const form = document.getElementById('config-form') as HTMLFormElement;
  const accountInput = document.getElementById('accountHash') as HTMLInputElement;
  const serverInput = document.getElementById('serverUrl') as HTMLInputElement;
  const wsInput = document.getElementById('wsUrl') as HTMLInputElement;
  const status = document.getElementById('status') as HTMLDivElement;

  const config = await getConfig();
  accountInput.value = config.accountHash || '';
  serverInput.value = config.serverUrl;
  wsInput.value = config.wsUrl;

  form.addEventListener('submit', async (e) => {
    e.preventDefault();
    await saveConfig({
      serverUrl: serverInput.value.trim(),
      wsUrl: wsInput.value.trim(),
      accountHash: accountInput.value.trim(),
      heartbeatInterval: config.heartbeatInterval || 30000
    });
    status.textContent = 'Saved';
    setTimeout(() => (status.textContent = ''), 1500);
  });
});
