// Content script - minimal implementation
// Most logic is handled in background service worker

console.log('Plagin Farm X Agent loaded');

// Listen for messages from background script if needed
chrome.runtime.onMessage.addListener((message, sender, sendResponse) => {
  if (message.type === 'execute') {
    // Handle content script specific actions if needed
    sendResponse({ success: true });
  }
  return true;
});
