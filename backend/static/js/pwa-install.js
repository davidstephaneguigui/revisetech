(() => {
  const standalone =
    window.matchMedia('(display-mode: standalone)').matches
    || window.navigator.standalone === true;
  if (standalone) {
    document.documentElement.dataset.pwaStandalone = 'true';
  }

  const dialog = document.getElementById('pwa-install-dialog');
  const dialogClose = dialog?.querySelector('[data-pwa-install-close]');

  let deferredPrompt = null;

  const openInstructions = () => {
    if (!dialog || dialog.open) return;
    if (typeof dialog.showModal === 'function') {
      dialog.showModal();
    } else {
      dialog.setAttribute('open', '');
    }
  };

  if (dialogClose) {
    dialogClose.addEventListener('click', () => {
      if (typeof dialog.close === 'function') {
        dialog.close();
      } else {
        dialog.removeAttribute('open');
      }
    });
  }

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
    if (!button || standalone) return;
    if (deferredPrompt) {
      deferredPrompt.prompt();
      try {
        await deferredPrompt.userChoice;
      } catch {
        // The browser refused the prompt; nothing else to do.
      }
      deferredPrompt = null;
      return;
    }
    openInstructions();
  });

  if ('serviceWorker' in window.navigator) {
    window.addEventListener('load', () => {
      window.navigator.serviceWorker.register('/sw.js').catch(() => {});
    });
  }
})();
