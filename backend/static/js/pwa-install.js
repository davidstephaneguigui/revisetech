(() => {
  const standalone =
    window.matchMedia('(display-mode: standalone)').matches
    || window.navigator.standalone === true;
  if (standalone) {
    document.documentElement.dataset.pwaStandalone = 'true';
  }

  const root = document.querySelector('[data-pwa-install-root]');
  const dialog = document.getElementById('pwa-install-dialog');
  const dialogClose = dialog?.querySelector('[data-pwa-install-close]');
  const userAgent = window.navigator.userAgent || '';
  const isIOS =
    /iphone|ipad|ipod/i.test(userAgent)
    || (window.navigator.platform === 'MacIntel'
      && window.navigator.maxTouchPoints > 1);

  let deferredPrompt = null;

  const showFloating = () => {
    if (root && !standalone) {
      root.hidden = false;
    }
  };
  const hideFloating = () => {
    if (root) {
      root.hidden = true;
    }
  };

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
    showFloating();
  });

  window.addEventListener('appinstalled', () => {
    deferredPrompt = null;
    document.documentElement.dataset.pwaStandalone = 'true';
    hideFloating();
  });

  document.addEventListener('click', async (event) => {
    if (!(event.target instanceof Element)) return;
    const button = event.target.closest('[data-pwa-install]');
    if (!button) return;
    if (standalone) return;
    if (deferredPrompt) {
      deferredPrompt.prompt();
      try {
        await deferredPrompt.userChoice;
      } catch {
        // The browser refused the prompt; nothing else to do.
      }
      deferredPrompt = null;
      hideFloating();
      return;
    }
    openInstructions();
  });

  if (!standalone && isIOS) {
    showFloating();
  }

  if ('serviceWorker' in window.navigator) {
    window.addEventListener('load', () => {
      window.navigator.serviceWorker.register('/sw.js').catch(() => {});
    });
  }
})();
