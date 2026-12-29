// The window around the page: its bar takes the page's colour, and an installed AI Office can drop the bar altogether.
{
  const meta = document.querySelector('meta[name=theme-color]'), button = document.getElementById('install');
  const paint = () => {
    const wb = document.querySelector('.wb'), editor = document.body.classList.contains('ide-mode') && wb;
    meta.content = editor && getComputedStyle(wb).getPropertyValue('--bar').trim() || '#ffffff';
  };
  new MutationObserver(paint).observe(document.body, {attributes: true, attributeFilter: ['class']}); paint();
  // How far the window's own buttons reach into the page from the right, in pixels
  window.windowInset = () => { const o = navigator.windowControlsOverlay; if (!o?.visible) return 0; const r = o.getTitlebarAreaRect(); return Math.max(0, Math.round(innerWidth - r.x - r.width)); };
  let ask = null;
  const wanted = new URLSearchParams(location.search).has('install'), overlay = matchMedia('(display-mode: window-controls-overlay)');
  const able = 'windowControlsOverlay' in navigator;
  const show = () => { button.hidden = !able || overlay.matches; };
  addEventListener('beforeinstallprompt', event => { event.preventDefault(); ask = event; show(); });
  addEventListener('appinstalled', () => { ask = null; button.hidden = true; });
  overlay.addEventListener('change', show); show();
  const tell = (text, label, act) => {
    const box = document.createElement('dialog'), p = document.createElement('p'), row = document.createElement('div');
    p.style.cssText = 'max-width:46ch;margin:0 0 16px;line-height:1.55;white-space:pre-line'; p.textContent = text; row.style.cssText = 'display:flex;gap:8px;justify-content:flex-end';
    const make = (name, main, run) => { const b = document.createElement('button'); b.type = 'button'; b.textContent = name; if (main) b.className = 'primary'; b.onclick = () => { box.close(); run?.(); }; row.append(b); };
    make(label ? 'Để sau' : 'Đã hiểu', !label); if (label) make(label, true, act);
    box.style.cssText = 'padding:20px 22px;border:1px solid var(--border);border-radius:12px'; box.append(p, row); box.onclose = () => box.remove(); document.body.append(box); box.showModal();
  };
  const HIDE = 'Trong cửa sổ AI Office vừa cài, bấm mũi tên ⌃ (Ẩn thanh tiêu đề) cạnh nút thu nhỏ. Chỉ cần làm một lần.';
  button.onclick = async () => {
    if (ask) { const now = ask; ask = null; await now.prompt(); if ((await now.userChoice).outcome === 'accepted') tell(HIDE); return; }
    const app = matchMedia('(display-mode: standalone)').matches;
    if (!wanted && app) { // this kind of window cannot install by itself, a normal tab can
      tell('Muốn bỏ hẳn thanh trên cùng thì cài AI Office thành ứng dụng.\n1. Một thẻ trình duyệt sẽ mở ra, bấm Cài đặt.\n2. ' + HIDE + '\nNếu bạn đã cài rồi thì chỉ cần làm bước 2.', 'Mở trình duyệt', () => window.open('/workflow-lab/?install=1', '_blank', 'noopener')); return;
    }
    tell('Mở menu ⋯ hoặc ⋮ của trình duyệt, tìm mục cài trang này thành ứng dụng. ' + HIDE);
  };
  if (wanted) addEventListener('beforeinstallprompt', () => tell('Cài AI Office thành ứng dụng để bỏ thanh tiêu đề trên cùng.', 'Cài đặt', () => button.onclick()), {once: true});
}
