(() => {
'use strict';

const panel = document.getElementById('accounts');
const status = document.getElementById('account-status');
const list = document.getElementById('account-list');
const route = '/api/local/chatgpt/';
const storageKey = 'ai-office-chatgpt-default-v1';
const cliKey = 'ai-office-cli-status-v1';
let selected = null;
let accounts = [];
let available = false;
let cli = [];
let cliOnline = false;
let watch = 0;
const cliList = document.getElementById('cli-list');
const cliNames = { claude: 'Claude', gemini: 'Gemini', gpt: 'Codex (GPT)' };
try { selected = localStorage.getItem(storageKey); } catch {}

const label = (account, index) => (account.email || 'ChatGPT') + ' · Tài khoản ' + (index + 1);
const choices = () => [
 ...accounts.map((account, index) => [account, label(account, index)]),
 ...cli.filter(row => row.installed).map(row => [{ id: 'cli-' + row.id, connected: row.signed_in },
  cliNames[row.id] + (row.email ? ' · ' + row.email : ' · CLI')]),
];
function setDefault(value) {
 selected = value;
 try { localStorage.setItem(storageKey, value); } catch {}
}

function authForm(text, id = '') {
 const form = document.createElement('form');
 form.method = 'post';
 form.action = route + 'start';
 const account = document.createElement('input');
 account.type = 'hidden';
 account.name = 'account';
 account.value = id;
 const button = document.createElement('button');
 button.type = 'submit';
 button.textContent = text;
 if (!id) button.className = 'primary';
 form.append(account, button);
 return form;
}

function render() {
 list.replaceChildren();
 const select = document.createElement('select');
 select.setAttribute('aria-label', 'Tài khoản mặc định');
 select.add(new Option('Dùng kết nối API đã cấu hình', ''));
 for (const [account, name] of choices()) {
  select.add(new Option(name + (account.connected ? '' : ' · Cần kết nối lại'), account.id));
  if (account.id.startsWith('cli-')) continue;
  const row = document.createElement('div');
  row.className = 'actions';
  const title = document.createElement('span');
  title.textContent = name;
  row.append(title);
  if (account.connected) {
   const button = document.createElement('button');
   button.type = 'button';
   button.textContent = 'Ngắt kết nối';
   button.onclick = async () => {
    button.disabled = true;
    try {
     const response = await fetch(route + 'sign-out', {
      method: 'POST', body: new URLSearchParams({ account: account.id }), redirect: 'error',
     });
     if (!response.ok) throw Error();
     const { revoked } = await response.json();
     status.textContent = revoked ? 'Đã ngắt kết nối.' : 'Đã đăng xuất trên máy này. Có thể thu hồi quyền trong cài đặt ChatGPT.';
     await load();
    } catch { status.textContent = 'Chưa ngắt được kết nối. Hãy thử lại.'; }
    finally { button.disabled = false; }
   };
   row.append(button);
  } else row.append(authForm('Kết nối lại', account.id));
  list.append(row);
 }
 select.value = selected ?? '';
 select.onchange = () => setDefault(select.value);
 const wrapper = document.createElement('label');
 wrapper.append('Tài khoản mặc định ', select);
 if (choices().length) list.prepend(wrapper);
 list.append(authForm(accounts.length ? 'Thêm tài khoản ChatGPT' : 'Tiếp tục bằng ChatGPT'));
}

async function cliAction(id, action, button) {
 button.disabled = true;
 try {
  const response = await fetch('/api/local/cli/' + id + '/' + action, { method: 'POST', redirect: 'error' });
  if (!response.ok) throw Error((await response.json()).detail || 'Backend chưa chạy. Mở lại AI Office rồi thử lại.');
  if (action === 'install') {
   status.textContent = 'Đang tải và cài ' + cliNames[id] + '. Mất khoảng một hai phút.';
   await loadCli(); follow(id, Date.now() + 960000);
  } else if (action === 'sign-in') {
   status.textContent = 'Hoàn tất đăng nhập ' + cliNames[id] + ' trong trình duyệt. Trang này tự cập nhật.';
   poll(id, Date.now() + 300000);
  } else {
   status.textContent = 'Đã đăng xuất ' + cliNames[id] + '.';
   await loadCli();
  }
 } catch (error) { status.textContent = error.message; }
 finally { button.disabled = false; }
}

// Waits for an installation. Several can run at once
function follow(id, until) {
 setTimeout(async () => {
  await loadCli().catch(() => {});
  const row = cli.find(item => item.id === id);
  if (row?.installed) status.textContent = 'Đã cài ' + cliNames[id] + '. Giờ bấm Đăng nhập.';
  else if (row && !row.installing) status.textContent = 'Chưa cài được ' + cliNames[id] + '.';
  else if (Date.now() < until) follow(id, until);
 }, 2500);
}

function poll(id, until) {
 clearTimeout(watch);
 watch = setTimeout(async () => {
  await loadCli().catch(() => {});
  if (cli.find(row => row.id === id)?.signed_in) {
   status.textContent = 'Đã đăng nhập ' + cliNames[id] + '.';
   if (!selected) { setDefault('cli-' + id); render(); }
  }
  else if (Date.now() < until) poll(id, until);
  else status.textContent = 'Chưa thấy đăng nhập ' + cliNames[id] + '. Hãy thử lại.';
 }, 2500);
}

function renderCli() {
 cliList.replaceChildren();
 if (!cliOnline) { cliList.textContent = 'Backend chưa chạy. Mở lại AI Office để đăng nhập.'; return; }
 for (const name of ['claude', 'gemini', 'gpt']) {
  const row = cli.find(item => item.id === name);
  if (!row) continue;
  const line = document.createElement('div');
  line.className = 'actions';
  const title = document.createElement('span');
  title.textContent = cliNames[name] + ' · ' + (!row.installed ? 'Chưa cài CLI' : row.signed_in ? row.email || 'Đã đăng nhập' : 'Chưa đăng nhập');
  line.append(title);
  if (!row.installed) {
   const button = document.createElement('button');
   button.type = 'button'; button.disabled = row.installing; button.className = 'primary';
   button.textContent = row.installing ? 'Đang cài…' : row.problem ? 'Cài lại' : 'Cài';
   button.title = 'Tải và cài chương trình chính thức của ' + cliNames[name].split(' ')[0] + ' vào tài khoản của bạn trên máy này';
   button.onclick = () => cliAction(name, 'install', button);
   line.append(button);
   if (row.problem) { const why = document.createElement('small'); why.textContent = row.problem; why.style.cssText = 'flex-basis:100%;white-space:pre-wrap;overflow-wrap:anywhere'; line.append(why); }
  }
  if (row.installed) {
   const button = document.createElement('button');
   button.type = 'button';
   if (row.signed_in) {
    // The CLI has one sign-in per machine, so ask before ending it everywhere.
    button.textContent = 'Đăng xuất';
    button.onclick = () => {
     button.textContent = 'Đăng xuất CLI trên cả máy?';
     button.onclick = () => cliAction(name, 'sign-out', button);
    };
   } else {
    button.className = 'primary';
    button.textContent = 'Đăng nhập';
    button.setAttribute('aria-label', 'Đăng nhập ' + cliNames[name]);
    button.onclick = () => cliAction(name, 'sign-in', button);
   }
   line.append(button);
  }
  cliList.append(line);
 }
}

async function loadCli() {
 const response = await fetch('/api/local/cli/accounts', { cache: 'no-store', redirect: 'error' });
 if (!response.ok) return;
 const next = await response.json();
 // Unchanged polls must not redraw buttons or the agent form under the user's cursor.
 if (available && JSON.stringify(next) === JSON.stringify({ online: cliOnline, accounts: cli }) && cliList.childNodes.length) return;
 if (next.online) {
  try { localStorage.setItem(cliKey, JSON.stringify(next.accounts)); } catch {}
 }
 showCli(next);
}

function showCli(next) {
 ({ online: cliOnline, accounts: cli } = next);
 available = true;
 panel.hidden = false;
 render();
 renderCli();
 document.dispatchEvent(new Event('office-accounts-changed'));
}

// The CLIs keep the sign-in itself. This is only the last known state, shown until the real check returns.
function showCachedCli() {
 try {
  const saved = JSON.parse(localStorage.getItem(cliKey));
  if (Array.isArray(saved) && saved.length && saved.every(row => row && Object.hasOwn(cliNames, row.id))) showCli({ online: true, accounts: saved });
 } catch {}
}

async function load() {
 const response = await fetch(route + 'accounts', { cache: 'no-store', redirect: 'error' });
 if (!response.ok) return;
 ({ accounts } = await response.json());
 if (selected === null) {
  const first = accounts.find(account => account.connected);
  if (first) setDefault(first.id);
 }
 available = true;
 panel.hidden = false;
 render();
}

window.officeAccounts = {
 // CLI checks start programs and take seconds, so the page does not wait for them.
 ready: load().catch(() => {}).finally(() => { showCachedCli(); loadCli().catch(() => {}); }),
 isAvailable: () => available,
 choices,
 selection(agentChoice) {
  if (!available || agentChoice === 'api') return {};
  const id = agentChoice || selected;
  return id ? { accountId: id } : {};
 },
};

const url = new URL(location.href);
const outcome = url.searchParams.get('chatgpt');
if (outcome) {
 document.querySelector('[data-ide="settings"]').click();
 status.textContent = outcome === 'connected' ? 'Đã kết nối ChatGPT.' : 'Chưa kết nối được. Kiểm tra quyền dùng gói ChatGPT rồi thử lại.';
 url.searchParams.delete('chatgpt');
 history.replaceState(null, '', url.pathname + url.search + url.hash);
}
})();
