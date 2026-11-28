(() => {
  let deferredPrompt = null;
  const status = document.getElementById('installStatus');
  const buttons = [...document.querySelectorAll('[data-install]')];
  const mainButton = document.getElementById('installButton');
  const allButtons = [...buttons, mainButton].filter(Boolean);

  const setStatus = message => {
    if (status) status.textContent = message;
  };

  const isInstalled = () =>
    window.matchMedia('(display-mode: standalone)').matches ||
    window.matchMedia('(display-mode: fullscreen)').matches ||
    window.navigator.standalone === true;

  const platformInstructions = type => {
    const ua = navigator.userAgent.toLowerCase();
    if (type === 'ios' || /iphone|ipad|ipod/.test(ua)) {
      return 'iPhone/iPad: Safari-তে এই পেজ খুলুন → Share (↑) → Add to Home Screen → Add চাপুন।';
    }
    if (type === 'desktop' || !/android/.test(ua)) {
      return 'কম্পিউটার: Chrome/Edge-এ address bar-এর Install আইকন অথবা browser menu → Install Ahyan Creations নির্বাচন করুন।';
    }
    return 'Android: Chrome-এ এই পেজ খুলুন → উপরের ⋮ menu → Install app / Add to Home screen → Install চাপুন।';
  };

  window.addEventListener('beforeinstallprompt', event => {
    event.preventDefault();
    deferredPrompt = event;
    setStatus('Install করার জন্য প্রস্তুত। উপরের Install App বোতামটি চাপুন।');
  });

  async function triggerInstall(event) {
    const button = event.currentTarget;
    const type = button.dataset.install || 'auto';

    if (isInstalled()) {
      setStatus('Ahyan Creations ইতিমধ্যে আপনার ডিভাইসে installed আছে।');
      return;
    }

    if (deferredPrompt) {
      try {
        deferredPrompt.prompt();
        const choice = await deferredPrompt.userChoice;
        setStatus(choice?.outcome === 'accepted'
          ? 'Install prompt গ্রহণ করা হয়েছে। ইনস্টলেশন সম্পন্ন হলে অ্যাপটি Home Screen-এ পাবেন।'
          : 'Install বাতিল হয়েছে। চাইলে আবার Install App চাপুন।');
      } catch {
        setStatus(platformInstructions(type));
      } finally {
        deferredPrompt = null;
      }
      return;
    }

    if (!window.isSecureContext) {
      setStatus('Install করতে HTTPS-এ (নিরাপদ connection) সাইটটি খুলুন।');
      return;
    }

    setStatus(platformInstructions(type));
  }

  allButtons.forEach(button => {
    button.type = 'button';
    button.addEventListener('click', triggerInstall);
  });

  window.addEventListener('appinstalled', () => {
    deferredPrompt = null;
    setStatus('Ahyan Creations সফলভাবে installed হয়েছে।');
  });

  if (isInstalled()) {
    setStatus('অ্যাপটি ইতিমধ্যে installed আছে।');
  } else if (!deferredPrompt) {
    setStatus('আপনার browser-এ Install prompt না এলে নিচের device অনুযায়ী ধাপ অনুসরণ করুন।');
  }
})();
