(() => {
  const $ = selector => document.querySelector(selector);
  const menu = $('#menuDrawer');
  const backdrop = $('#menuBackdrop');
  const trigger = $('#menuTrigger');

  function toggleMenu(open) {
    if (!menu) return;
    menu.classList.toggle('open', open);
    backdrop?.classList.toggle('open', open);
    trigger?.setAttribute('aria-expanded', String(open));
    document.body.style.overflow = open ? 'hidden' : '';
  }

  trigger?.addEventListener('click', () => toggleMenu(trigger.getAttribute('aria-expanded') !== 'true'));
  $('#menuClose')?.addEventListener('click', () => toggleMenu(false));
  backdrop?.addEventListener('click', () => toggleMenu(false));
  menu?.querySelectorAll('a').forEach(link => link.addEventListener('click', () => toggleMenu(false)));
  document.addEventListener('keydown', event => {
    if (event.key === 'Escape') toggleMenu(false);
  });

  const year = $('#year');
  if (year) year.textContent = new Date().getFullYear();

  if ('serviceWorker' in navigator && location.protocol.startsWith('http')) {
    navigator.serviceWorker.register('./sw.js').catch(() => {});
  }

  let sb = null;
  try {
    const config = window.SUPABASE_CONFIG;
    if (config?.url && config?.key && window.supabase?.createClient) {
      sb = window.supabase.createClient(config.url, config.key);
    }
  } catch {
    sb = null;
  }

  const contactForm = $('#contactForm');
  contactForm?.addEventListener('submit', async event => {
    event.preventDefault();
    const status = $('#contactStatus');
    const button = contactForm.querySelector('button[type="submit"]');
    const data = new FormData(contactForm);
    if (data.get('website')) return;

    const payload = {
      name: String(data.get('name') || '').trim(),
      whatsapp_number: String(data.get('whatsapp_number') || '').trim(),
      message: String(data.get('message') || '').trim()
    };

    if (!sb) {
      status.textContent = 'ফর্মটি এখন সংযুক্ত করা যাচ্ছে না। অনুগ্রহ করে পরে চেষ্টা করুন।';
      return;
    }

    button.disabled = true;
    status.textContent = 'আপনার মেসেজ পাঠানো হচ্ছে…';
    try {
      const { error } = await sb.from('contact_messages').insert(payload);
      if (error) throw error;
      contactForm.reset();
      status.textContent = 'ধন্যবাদ! আপনার মেসেজ সফলভাবে পাঠানো হয়েছে।';
    } catch {
      status.textContent = 'মেসেজ পাঠানো যায়নি। ইন্টারনেট ও তথ্য যাচাই করে আবার চেষ্টা করুন।';
    } finally {
      button.disabled = false;
    }
  });

  const loginForm = $('#loginForm');
  loginForm?.addEventListener('submit', async event => {
    event.preventDefault();
    const status = $('#authStatus');
    const button = loginForm.querySelector('button[type="submit"]');

    if (!sb) {
      status.textContent = 'Supabase সংযোগ করা যায়নি। পরে আবার চেষ্টা করুন।';
      return;
    }

    button.disabled = true;
    status.textContent = 'লগইন হচ্ছে…';
    try {
      const email = loginForm.elements.email.value.trim();
      const password = loginForm.elements.password.value;
      const { data, error } = await sb.auth.signInWithPassword({ email, password });
      if (error || !data?.user) {
        status.textContent = 'লগইন হয়নি। ইমেইল ও পাসওয়ার্ড যাচাই করুন।';
        return;
      }

      const { data: admin, error: adminError } = await sb
        .from('admin_users').select('role').eq('user_id', data.user.id).maybeSingle();

      if (adminError || !admin || admin.role !== 'admin') {
        await sb.auth.signOut();
        status.textContent = 'এই অ্যাকাউন্টের Admin access নেই।';
        return;
      }
      location.href = 'admin.html';
    } catch {
      status.textContent = 'লগইন সম্পন্ন করা যায়নি। ইন্টারনেট সংযোগ পরীক্ষা করুন।';
    } finally {
      button.disabled = false;
    }
  });

  const registerForm = $('#registerForm');
  registerForm?.addEventListener('submit', event => {
    event.preventDefault();
    const status = $('#authStatus');
    if (status) status.textContent = 'এই মুহূর্তে রেজিস্ট্রেশন বন্ধ রয়েছে।';
  });

  async function loadAdminMessages() {
    const status = $('#adminStatus');
    const list = $('#messageList');

    try {
      const { data: sessionData } = await sb.auth.getSession();
      const session = sessionData?.session;
      if (!session) {
        location.href = 'login.html';
        return;
      }

      const { data: admin, error: roleError } = await sb
        .from('admin_users').select('role').eq('user_id', session.user.id).maybeSingle();

      if (roleError || admin?.role !== 'admin') {
        await sb.auth.signOut();
        location.href = 'login.html';
        return;
      }

      status.textContent = 'Admin হিসেবে লগইন করা হয়েছে।';
      const { data: messages, error } = await sb
        .from('contact_messages')
        .select('id,name,whatsapp_number,message,created_at')
        .order('created_at', { ascending: false })
        .limit(100);

      if (error) throw error;
      if (!messages?.length) {
        list.innerHTML = '<div class="subpage-card">এখনও কোনো মেসেজ আসেনি।</div>';
        return;
      }

      list.replaceChildren(...messages.map(message => {
        const card = document.createElement('article');
        card.className = 'admin-message';

        const name = document.createElement('h3');
        name.textContent = message.name;

        const phone = document.createElement('a');
        phone.href = 'https://wa.me/' + String(message.whatsapp_number).replace(/\D/g, '');
        phone.target = '_blank';
        phone.rel = 'noopener noreferrer';
        phone.textContent = message.whatsapp_number;

        const body = document.createElement('p');
        body.textContent = message.message;

        const date = document.createElement('small');
        date.textContent = new Date(message.created_at).toLocaleString('bn-BD');

        card.append(name, phone, body, date);
        return card;
      }));
    } catch {
      status.textContent = 'Admin messages লোড করা যায়নি। Session ও Supabase RLS পরীক্ষা করুন।';
    }
  }

  const adminRoot = $('#adminRoot');
  if (adminRoot) {
    const status = $('#adminStatus');
    if (!sb) {
      status.textContent = 'Supabase load/configuration error. config.js ও network পরীক্ষা করুন।';
    } else {
      loadAdminMessages();
      $('#adminSignout')?.addEventListener('click', async () => {
        try {
          await sb.auth.signOut();
        } finally {
          location.href = 'login.html';
        }
      });
    }
  }
})();
