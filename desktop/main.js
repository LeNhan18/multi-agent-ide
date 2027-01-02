// AI Office as a program of its own on Windows, macOS and Linux: a window, a tray icon and the two servers behind it.
const { app, BrowserWindow, Menu, Notification, Tray, dialog, nativeImage, session, shell } = require('electron');
const { randomBytes } = require('node:crypto');
const fs = require('node:fs');
const http = require('node:http');
const path = require('node:path');
const { start } = require('./servers.js');

const mac = process.platform === 'darwin', windows = process.platform === 'win32';
const root = app.isPackaged ? path.join(process.resourcesPath, 'app-files') : path.join(__dirname, '..');
const python = process.env.AI_OFFICE_PYTHON || (app.isPackaged
  ? path.join(process.resourcesPath, 'python', windows ? 'python.exe' : 'bin/python3') : windows ? 'python' : 'python3');
const icon = nativeImage.createFromPath(path.join(root, 'frontend/public/workflow-lab/icon-512.png'));
const BAR = 36; // height of the window's own buttons, the same as the row of tabs in the editor page
let window = null, tray = null, servers = null, quitting = false, told = false, picker = null;

if (!app.requestSingleInstanceLock()) app.quit();
else {
  app.setAppUserModelId('io.github.lenhan18.aioffice');
  app.on('second-instance', (_, args) => args.includes('--quit') ? app.quit() : show());
  if (process.argv.includes('--quit')) app.exit(0); // nothing was running
  app.on('activate', show);
  app.on('window-all-closed', () => { if (!tray && !mac) app.quit(); });
  app.on('before-quit', event => {
    if (quitting) return;
    event.preventDefault(); quitting = true;
    savePlace(); tray?.destroy();
    Promise.resolve(servers?.stop()).finally(() => { picker?.close(); app.exit(0); });
    window?.hide();
  });
  app.whenReady().then(begin);
}

function show() {
  if (!window || window.isDestroyed()) { if (servers) open(servers.url); return; }
  if (window.isMinimized()) window.restore();
  window.show(); window.focus();
}

/* ---------- The window ---------- */
const place = () => path.join(app.getPath('userData'), 'window.json');
function savePlace() {
  if (!window || window.isDestroyed()) return;
  try { fs.writeFileSync(place(), JSON.stringify({ ...window.getNormalBounds(), maximized: window.isMaximized() })); } catch { /* only a convenience */ }
}
function lastPlace() {
  try {
    const { x, y, width, height, maximized } = JSON.parse(fs.readFileSync(place(), 'utf8'));
    const seen = require('electron').screen.getAllDisplays().some(({ workArea: a }) => x < a.x + a.width - 80 && x + width > a.x + 80 && y >= a.y - 20 && y < a.y + a.height - 60);
    return { ...(seen && { x, y }), width: Math.max(640, width) || 1360, height: Math.max(480, height) || 860, maximized };
  } catch { return { width: 1360, height: 860 }; }
}
const ink = color => { const [r, g, b] = [1, 3, 5].map(i => parseInt(color.slice(i, i + 2), 16)); return r * .3 + g * .59 + b * .11 > 140 ? '#16191f' : '#e6e9ec'; };

function open(url) {
  const { maximized, ...bounds } = lastPlace();
  window = new BrowserWindow({ ...bounds, minWidth: 420, minHeight: 420, show: false, title: 'AI Office', icon: mac ? undefined : icon, backgroundColor: '#ffffff',
    titleBarStyle: 'hidden', titleBarOverlay: mac ? { height: BAR } : { height: BAR, color: '#ffffff', symbolColor: '#16191f' },
    ...(mac && { trafficLightPosition: { x: 14, y: 12 } }),
    webPreferences: { contextIsolation: true, nodeIntegration: false, sandbox: true, spellcheck: false } });
  if (maximized) window.maximize();
  const page = window.webContents, own = new URL(url).origin;
  window.once('ready-to-show', () => { if (process.env.AI_OFFICE_HIDDEN !== '1') window.show(); });
  page.on('did-change-theme-color', (_, color) => { if (!mac && /^#[0-9a-f]{6}/i.test(color || '')) window.setTitleBarOverlay({ color: color.slice(0, 7), symbolColor: ink(color), height: BAR }); });
  window.on('close', event => {
    savePlace();
    if (quitting || !tray) return;
    event.preventDefault(); window.hide();
    if (!told && !mac && Notification.isSupported()) { told = true; new Notification({ title: 'AI Office vẫn đang chạy', body: 'Việc đang làm và lịch hẹn không bị ngắt. Muốn tắt hẳn, bấm chuột phải vào biểu tượng cạnh đồng hồ.', icon }).show(); }
  });
  // Links to other sites belong in the user's browser, with their own sign-ins and bookmarks
  const outside = address => { if (/^https?:|^mailto:/.test(address)) shell.openExternal(address); };
  page.setWindowOpenHandler(({ url: to }) => { if (to.startsWith(own + '/') || /^http:\/\/127\.0\.0\.1:\d+\/chat/.test(to)) return { action: 'allow', overrideBrowserWindowOptions: { titleBarStyle: 'default', titleBarOverlay: false, icon } }; outside(to); return { action: 'deny' }; });
  const leave = event => {
    if (!event.isMainFrame || new URL(event.url).origin === own) return;
    event.preventDefault();
    if (new URL(event.url).hostname === 'auth.openai.com') signIn(event.url, own); else outside(event.url);
  };
  page.on('will-navigate', leave); page.on('will-redirect', leave);
  page.on('render-process-gone', () => { if (!quitting) window.reload(); });
  page.on('context-menu', (_, at) => {
    const can = at.editFlags, items = [...(at.isEditable ? [{ role: 'undo', label: 'Hoàn tác', enabled: can.canUndo }, { type: 'separator' }, { role: 'cut', label: 'Cắt', enabled: can.canCut }] : []),
      ...(at.isEditable || at.selectionText ? [{ role: 'copy', label: 'Chép', enabled: can.canCopy }] : []), ...(at.isEditable ? [{ role: 'paste', label: 'Dán', enabled: can.canPaste }, { role: 'selectAll', label: 'Chọn hết' }] : []),
      ...(/^https?:/.test(at.linkURL) ? [{ label: 'Mở liên kết trong trình duyệt', click: () => outside(at.linkURL) }] : [])];
    if (items.length) Menu.buildFromTemplate(items).popup({ window });
  });
  window.loadURL(url);
}
// The ChatGPT sign-in comes back to a page of ours and needs the cookie of this window, so it cannot move to the browser
function signIn(address, own) {
  const box = new BrowserWindow({ parent: window, width: 520, height: 740, title: 'Đăng nhập ChatGPT', autoHideMenuBar: true, icon, webPreferences: { sandbox: true, contextIsolation: true } });
  box.webContents.on('did-navigate', (_, to) => { const at = new URL(to); if (at.origin === own && at.pathname !== '/auth/callback') { box.close(); window.webContents.reload(); } });
  box.webContents.setWindowOpenHandler(({ url: to }) => { shell.openExternal(to); return { action: 'deny' }; });
  box.loadURL(address);
}

function menus() {
  const quit = { label: 'Thoát AI Office', click: () => app.quit() };
  // Without a menu the Mac has no Copy and Paste keys; elsewhere the page has its own keys
  Menu.setApplicationMenu(mac ? Menu.buildFromTemplate([{ role: 'appMenu' }, { role: 'editMenu' }, { role: 'viewMenu' }, { role: 'windowMenu' }])
    : Menu.buildFromTemplate([{ label: 'AI Office', submenu: [{ role: 'reload' }, { role: 'toggleDevTools' }, { role: 'resetZoom' }, { role: 'zoomIn' }, { role: 'zoomOut' }, { role: 'togglefullscreen' }] }]));
  if (mac) return; // the Dock keeps it at hand
  try {
    tray = new Tray(icon.resize({ width: windows ? 16 : 22 }));
    tray.setToolTip('AI Office');
    tray.setContextMenu(Menu.buildFromTemplate([{ label: 'Mở AI Office', click: show },
      ...(windows && app.isPackaged ? [{ label: 'Mở cùng Windows', type: 'checkbox', checked: app.getLoginItemSettings({ args: ['--hidden'] }).openAtLogin, click: item => app.setLoginItemSettings({ openAtLogin: item.checked, args: ['--hidden'] }) }] : []),
      { type: 'separator' }, quit]));
    tray.on('click', show);
    if (!windows && !process.env.AI_OFFICE_TRAY && !/KDE|XFCE|Cinnamon|MATE|LXQt|Budgie|ubuntu/i.test(process.env.XDG_CURRENT_DESKTOP || '')) { tray.destroy(); tray = null; } // no place for it: closing the window then quits
  } catch { tray = null; }
}

/* ---------- The folder dialog of the system, for the backend ---------- */
function folderDialog() {
  const key = randomBytes(24).toString('base64url');
  return new Promise(ok => {
    picker = http.createServer(async (request, answer) => {
      if (request.method !== 'POST' || request.headers['x-key'] !== key || request.headers.origin) return void answer.writeHead(403).end();
      const { filePaths } = window && !window.isDestroyed() ? await dialog.showOpenDialog(window, { properties: ['openDirectory', 'createDirectory'] }) : { filePaths: [] };
      answer.writeHead(200, { 'Content-Type': 'text/plain; charset=utf-8' }).end(filePaths[0] || '');
    }).listen(0, '127.0.0.1', () => ok({ AI_OFFICE_PICKER: picker.address().port + ' ' + key }));
  });
}

async function begin() {
  const data = app.getPath('userData');
  session.defaultSession.setPermissionRequestHandler((contents, permission, answer, about) => answer(/^http:\/\/127\.0\.0\.1:/.test(about.requestingUrl || '') && ['media', 'notifications', 'clipboard-sanitized-write', 'clipboard-read', 'window-management', 'fullscreen'].includes(permission)));
  menus();
  // Something to look at while Python starts
  const splash = process.argv.includes('--hidden') || process.env.AI_OFFICE_HIDDEN === '1' ? null
    : new BrowserWindow({ width: 340, height: 220, frame: false, resizable: false, icon, backgroundColor: '#ffffff', webPreferences: { sandbox: true } });
  splash?.loadURL('data:text/html;charset=utf-8,' + encodeURIComponent(`<body style="margin:0;height:100vh;display:grid;place-content:center;justify-items:center;gap:14px;font:14px system-ui;color:#5c6370;-webkit-app-region:drag"><img width="64" height="64" src="${icon.resize({ width: 128 }).toDataURL()}">Đang mở AI Office…`));
  try {
    servers = await start({ root, python, data, extra: { ...await folderDialog(), ...(app.isPackaged && { AI_OFFICE_VERSION: app.getVersion() }) }, onExit: (name, log) => { if (!quitting) failed(`Phần ${name === 'backend' ? 'xử lý' : 'giao diện'} đã dừng.`, log); } });
    if (quitting) return void servers.stop();
    if (process.argv.includes('--hidden') && tray) { splash?.destroy(); return; }
    open(servers.url);
    if (splash) window.once('ready-to-show', () => splash.destroy());
  } catch (error) { splash?.destroy(); failed('AI Office chưa mở được.', error.message); }
}
let failing = false;
function failed(what, detail) {
  if (failing || quitting) return; failing = true;
  const answer = dialog.showMessageBoxSync({ type: 'error', title: 'AI Office', message: what, detail: detail + '\n\nNhật ký: ' + app.getPath('userData'), buttons: ['Mở lại', 'Thoát'], defaultId: 0, cancelId: 1 });
  if (!answer) app.relaunch();
  app.quit();
}
