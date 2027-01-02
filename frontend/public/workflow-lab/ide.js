(() => {
'use strict';
const navigation = document.querySelector('.ide-nav');
const panes = [...document.querySelectorAll('[data-pane]')];
const buttons = [...navigation.querySelectorAll('[data-ide]')];
const pages = {
 overview: ['Tổng quan', 'Bắt đầu việc mới hoặc làm tiếp việc đang dở'],
 editor: ['Soạn thảo', 'Tệp, tìm kiếm, Git, terminal và AI cho dự án của bạn'],
 chat: ['Chat chung', 'Một cuộc trò chuyện, bộ nhớ và kỹ năng cho Claude, GPT và Gemini'],
 board: ['Bảng công việc', 'Kế hoạch, tiến độ và bằng chứng kiểm chứng'],
 handoffs: ['Bàn giao agent', 'Giao việc cho agent trên máy, mỗi việc một worktree riêng'],
 agents: ['Đội agent', 'Model, kỹ năng, công cụ và nhật ký của từng agent'],
 network: ['Mạng agent', 'Xem các agent đang làm gì và chia việc ra sao'],
 settings: ['Kết nối', 'Tài khoản và API key dùng cho các trợ lý'],
};
let started = false;
function showPane(name) {
 for (const pane of panes) pane.hidden = pane.dataset.pane !== name;
 for (const button of buttons) button.setAttribute('aria-pressed', button.dataset.ide === name);
 document.getElementById('page-title').textContent = pages[name][0];
 document.getElementById('page-note').textContent = pages[name][1];
 document.title = pages[name][0] + ' · AI Office';
 document.body.classList.remove('nav-open');
 document.body.classList.toggle('ide-mode', name === 'editor');
 document.body.classList.toggle('chat-mode', name === 'chat'); // it has a button of its own for something new
 if (folded === null) fold(name === 'chat'); // the chat has a list of its own beside the menu
 scrollTo(0, 0);
 if (started) history.replaceState(null, '', '#' + name); started = true;
 document.dispatchEvent(new CustomEvent('office-pane', {detail: name}));
}
window.officeShell = {show: showPane, has: name => Object.hasOwn(pages, name)};
document.getElementById('nav-toggle').onclick = () => document.body.classList.toggle('nav-open');
document.getElementById('nav-shade').onclick = () => document.body.classList.remove('nav-open');
for (const button of buttons) { button.onclick = () => showPane(button.dataset.ide); button.title = button.textContent.trim(); }
const foldButton = document.getElementById('nav-fold');
function fold(on) {
 document.body.classList.toggle('nav-small', on);
 foldButton.setAttribute('aria-expanded', !on);
 foldButton.title = on ? 'Mở rộng menu' : 'Thu gọn menu'; foldButton.setAttribute('aria-label', foldButton.title);
}
foldButton.onclick = () => { const on = !document.body.classList.contains('nav-small'); fold(on); folded = on; try { localStorage.setItem('nav-small', on ? '1' : ''); } catch { /* only not remembered */ } };
let folded = null; // the user's own choice, once there is one
try { const was = localStorage.getItem('nav-small'); if (was !== null) folded = was === '1'; } catch { /* starts open */ }
if (folded !== null) fold(folded);
})();
