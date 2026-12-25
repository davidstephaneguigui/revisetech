(() => {
  const standalone =
    window.matchMedia('(display-mode: standalone)').matches
    || window.navigator.standalone === true;
  if (standalone) {
    document.documentElement.dataset.pwaStandalone = 'true';
    return;
  }

  let deferredPrompt = null;

  window.addEventListener('beforeinstallprompt', (event) => {
    event.preventDefault();
    deferredPrompt = event;
  });

  window.addEventListener('appinstalled', () => {
    deferredPrompt = null;
    document.documentElement.dataset.pwaStandalone = 'true';
  });

  document.addEventListener('click', async (event) => {
    if (!(event.target instanceof Element)) return;
    const button = event.target.closest('[data-pwa-install]');
    if (!button) return;

    if (deferredPrompt) {
      const promptEvent = deferredPrompt;
      deferredPrompt = null;
      promptEvent.prompt();
      try {
        await promptEvent.userChoice;
      } catch {
        // The browser refused the prompt; nothing else to do.
      }
      return;
    }

    if (typeof window.navigator.share === 'function') {
      try {
        await window.navigator.share({
          title: 'Revisetech',
          url: window.location.origin,
        });
      } catch {
        // The share sheet was dismissed; nothing else to do.
      }
    }
  });

  if ('serviceWorker' in window.navigator) {
    window.addEventListener('load', () => {
      window.navigator.serviceWorker.register('/sw.js').catch(() => {});
    });
  }
})();
