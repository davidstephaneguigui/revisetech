(() => {
  const root = document.querySelector('[data-pwa-install-root]');
  if (!root) return;

  const standalone =
    window.matchMedia('(display-mode: standalone)').matches
    || window.navigator.standalone === true;
  if (standalone) return;

  const userAgent = window.navigator.userAgent || '';
  const isIOS =
    /iphone|ipad|ipod/i.test(userAgent)
    || (window.navigator.platform === 'MacIntel'
      && window.navigator.maxTouchPoints > 1);
  const buttons = root.querySelectorAll('[data-pwa-install]');
  const dialog = document.getElementById('pwa-install-dialog');
  const dialogClose = dialog?.querySelector('[data-pwa-install-close]');

  let deferredPrompt = null;

  const show = () => {
    root.hidden = false;
  };
  const hide = () => {
    root.hidden = true;
  };

  const openInstructions = () => {
    if (!dialog) return;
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
    show();
  });

  window.addEventListener('appinstalled', () => {
    deferredPrompt = null;
    hide();
  });

  buttons.forEach((button) => {
    button.addEventListener('click', async () => {
      if (deferredPrompt) {
        deferredPrompt.prompt();
        try {
          await deferredPrompt.userChoice;
        } catch {
          // The browser refused the prompt; nothing else to do.
        }
        deferredPrompt = null;
        hide();
        return;
      }
      if (isIOS) {
        openInstructions();
      }
    });
  });

  if (isIOS) {
    show();
  }

  if ('serviceWorker' in window.navigator) {
    window.addEventListener('load', () => {
      window.navigator.serviceWorker.register('/sw.js').catch(() => {});
    });
  }
})();