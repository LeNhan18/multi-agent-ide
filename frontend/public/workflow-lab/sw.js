// Keeps nothing and answers nothing while AI Office runs. When nothing answers, this page starts AI Office.exe instead of the browser's error.
const page = `<!doctype html><html lang="vi"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta name="theme-color" content="#ffffff"><title>AI Office</title>
<style>body{margin:0;min-height:100vh;display:grid;place-items:center;font:16px/1.55 "Segoe UI",system-ui,sans-serif;background:#f6f7fa;color:#151c28}main{max-width:430px;padding:32px;text-align:center}h1{font-size:21px;margin:0 0 8px}p{margin:0 0 20px;color:#596476}
a{display:inline-block;background:#1b63e0;color:#fff;text-decoration:none;font-weight:600;border-radius:8px;padding:10px 22px}a:focus-visible{outline:2px solid #1b63e0;outline-offset:3px}small{display:block;margin-top:22px;color:#596476}</style>
<main><h1 id="h">AI Office chưa chạy</h1><p id="p">Bấm nút dưới để khởi động. Trình duyệt có thể hỏi có cho mở AI Office không, hãy chọn Mở.</p><a id="go" href="ai-office:start">Khởi động AI Office</a>
<small>Bấm mà không thấy gì? Mở tệp AI Office.exe hoặc run.bat trong thư mục dự án.</small></main>
<script>
const say=()=>{h.textContent='Đang khởi động…';p.textContent='Trang tự mở khi sẵn sàng, thường mất vài giây.'};
go.onclick=()=>setTimeout(say,600);
setInterval(async()=>{try{if((await fetch('/workflow-lab/manifest.json',{cache:'no-store'})).ok)location.reload()}catch{}},1000);
</script></html>`;
self.addEventListener('install', () => self.skipWaiting());
self.addEventListener('activate', event => event.waitUntil(self.clients.claim()));
self.addEventListener('fetch', event => {
  if (event.request.mode !== 'navigate' || new URL(event.request.url).origin !== location.origin) return;
  event.respondWith(fetch(event.request).catch(() => new Response(page, { headers: { 'Content-Type': 'text/html; charset=utf-8' } })));
});
