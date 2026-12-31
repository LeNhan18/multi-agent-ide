// The window around the page: its bar takes the page's colour, and an installed AI Office can drop the bar altogether.
{
  const desktop = / Electron\//.test(navigator.userAgent); // the program from desktop/, not a browser
  if (desktop) document.documentElement.classList.add('desktop', navigator.platform.startsWith('Mac') ? 'desktop-mac' : 'desktop-win');
  const meta = document.querySelector('meta[name=theme-color]'), button = document.getElementById('install');
  const paint = () => {
    const wb = document.querySelector('.wb'), editor = document.body.classList.contains('ide-mode') && wb;
    meta.content = editor && getComputedStyle(wb).getPropertyValue('--bar').trim() || '#ffffff';
  };
  new MutationObserver(paint).observe(document.body, {attributes: true, attributeFilter: ['class']}); paint();
  // How far the window's own buttons reach into the page from the right, in pixels
  window.windowInset = () => { const o = navigator.windowControlsOverlay; if (!o?.visible) return 0; const r = o.getTitlebarAreaRect(); return Math.max(0, Math.round(innerWidth - r.x - r.width)); };
  // Where they reach in from the left, as on a Mac
  window.windowLeft = () => { const o = navigator.windowControlsOverlay; return o?.visible ? Math.round(o.getTitlebarAreaRect().x) : 0; };
  let ask = null;
  const wanted = new URLSearchParams(location.search).has('install'), overlay = matchMedia('(display-mode: window-controls-overlay)');
  const able = !desktop && 'windowControlsOverlay' in navigator;
  const show = () => { button.hidden = !able || overlay.matches; };
  addEventListener('beforeinstallprompt', event => { event.preventDefault(); ask = event; show(); });
  addEventListener('appinstalled', () => { ask = null; button.hidden = true; });
  overlay.addEventListener('change', show); show();
  const tell = (text, label, act) => {
    const box = document.createElement('dialog'), p = document.createElement('p'), row = document.createElement('div');
    p.style.cssText = 'max-width:48ch;margin:0 0 16px;line-height:1.55;white-space:pre-line'; p.textContent = text; row.style.cssText = 'display:flex;gap:8px;justify-content:flex-end';
    const make = (name, main, run) => { const b = document.createElement('button'); b.type = 'button'; b.textContent = name; if (main) b.className = 'primary'; b.onclick = () => { box.close(); run?.(); }; row.append(b); };
    make(label ? 'Để sau' : 'Đã hiểu', !label); if (label) make(label, true, act);
    box.style.cssText = 'width:min(470px,calc(100vw - 32px));padding:20px 22px;border:1px solid var(--border);border-radius:12px'; box.append(p, row); box.onclose = () => box.remove(); document.body.append(box); box.showModal(); return box;
  };
  const LATER = 'Từ lần sau, bấm biểu tượng AI Office là mở cửa sổ này. Nếu nó chưa chạy, trang sẽ có nút khởi động. Muốn bỏ hẳn thanh trên cùng thì bấm mũi tên ⌃ cạnh nút thu nhỏ.';
  const install = async () => {
    const now = ask; ask = null; await now.prompt();
    if ((await now.userChoice).outcome === 'accepted') tell(LATER);
  };
  // The browser allows installing only after the page has been open for a little while, so the button waits for it
  const offer = () => {
    const box = tell('Cài AI Office thành ứng dụng trên máy\nThanh tiêu đề sẽ trùng màu với app và có biểu tượng riêng. Dữ liệu vẫn giữ nguyên, muốn gỡ lúc nào cũng được.', 'Cài đặt', install);
    const go = box.querySelector('.primary'), note = document.createElement('small'), ready = () => { go.disabled = !ask; note.hidden = Boolean(ask); };
    note.style.cssText = 'display:block;margin:-6px 0 14px;color:var(--muted,#596476)'; note.textContent = 'Trình duyệt đang chuẩn bị, chờ khoảng nửa phút. Hoặc bấm biểu tượng cài ở cuối thanh địa chỉ.';
    box.firstChild.after(note); ready(); addEventListener('beforeinstallprompt', ready); addEventListener('appinstalled', () => box.open && box.close());
  };
  button.onclick = () => {
    if (ask) return install();
    if (!wanted && matchMedia('(display-mode: standalone)').matches) { window.open('/workflow-lab/?install=1', '_blank', 'noopener'); return; } // this kind of window cannot install by itself, a normal tab can
    offer();
  };
  if (wanted) offer();
  // Lets an installed AI Office start itself when it is opened while nothing runs
  if (!desktop) navigator.serviceWorker?.register('/workflow-lab/sw.js').catch(() => {});
}
