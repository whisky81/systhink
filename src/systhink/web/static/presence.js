// Báo cho máy chủ biết app đang mở, kể cả khi chưa đăng nhập, và làm mới ô đếm của trang quản trị.
// Vercel không giữ kết nối lâu, nên ở đây hỏi theo nhịp thay vì dùng WebSocket.
const PING = 30_000, REFRESH = 10_000;
// Tab bị ẩn hoặc bỏ quên thì ngừng hỏi, để database được ngủ và không tính nhầm người đã đi.
const IDLE = 10 * 60_000;
let touched = Date.now(), pinged = 0;

const away = () => document.hidden || Date.now() - touched > IDLE;

function ping() {
  if (away() || Date.now() - pinged < PING) return;
  pinged = Date.now();
  // Mất mạng thì thôi, nhịp sau báo lại.
  fetch("/here").catch(() => {});
}

function refresh() {
  const panel = document.querySelector("[data-live]");
  if (panel && !away()) htmx.trigger(panel, "live");
}

function back() {
  const wasAway = away();
  touched = Date.now();
  ping();
  if (wasAway) refresh();
}

for (const kind of ["pointerdown", "keydown", "scroll"]) addEventListener(kind, back, { passive: true });
document.addEventListener("visibilitychange", () => {
  if (document.hidden) return;
  back();
  refresh();
});
ping();
setInterval(ping, 5_000);
setInterval(refresh, REFRESH);
