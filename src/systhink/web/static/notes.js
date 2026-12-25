// Tìm nhanh và xem nhanh. Mọi thứ ở đây chỉ là đường tắt: tắt JavaScript thì app vẫn dùng được.
import { t } from "./words.js";

const finder = () => document.getElementById("tim-nhanh");

// Bấm đúp thì lần bấm sau rơi vào nền của ô vừa mở. Ô đó chưa kịp thấy đã đóng, nên bỏ qua lần bấm này.
const DOUBLE_CLICK = 500;
let raised = 0;
function raise(box) {
  if (!box.open) box.showModal();
  raised = performance.now();
}
const lower = (box) => { if (performance.now() - raised > DOUBLE_CLICK) box.close(); };

function openFinder() {
  const box = finder();
  if (!box || box.open) return;
  raise(box);
  box.querySelector("input").select();
  htmx.trigger(box.querySelector("input"), "open");
}

const peek = () => document.getElementById("xem-nhanh");
let asked = 0;
/** Chạm một ngôi sao hay một hòn đảo thì ô xem mở ra ngay, với phần chữ đã đi kèm trang. Máy chủ trả lời
    xong thì điền nốt: thẻ, chỗ gắn, ghi chú nhắc tới nó. */
async function open(link) {
  const box = peek(), turn = ++asked, page = link.getAttribute("href"), piece = link.dataset.peek ?? `${page}/peek`;
  const first = document.getElementById("dang-mo").content.cloneNode(true);
  const ready = [...document.querySelectorAll("template[data-of]")].find((one) => one.dataset.of === piece);
  const name = ready?.dataset.name ?? link.textContent;
  first.querySelector("h2").textContent = name;
  box.setAttribute("aria-label", name);
  if (ready) first.querySelector(".prose").append(ready.content.cloneNode(true));
  box.replaceChildren(first);
  raise(box);
  box.scrollTop = 0;
  const answer = await fetch(piece).catch(() => null);
  const whole = answer?.ok && !answer.redirected ? await answer.text() : null;
  // Đã đóng, hoặc đã mở một thứ khác.
  if (turn !== asked || !box.isConnected || !box.open) return;
  if (answer?.status === 404) {
    box.querySelector("[role=status]").textContent = t("Thứ này đã bị xóa.");
    return;
  }
  // Hết phiên đăng nhập hoặc mất mạng: mở trang như một liên kết thường, trang đó sẽ nói rõ.
  if (whole === null) return location.assign(page);
  // HTML này do máy chủ dựng và đã lọc, giống trang của chính thứ đó.
  box.innerHTML = whole;
  htmx.process(box);
  box.querySelector("[data-close]").focus();
}

document.addEventListener("click", (event) => {
  if (event.target.closest("[data-find]")) {
    event.preventDefault();
    // Chặn HTMX đi theo liên kết: nút này chỉ mở ô tìm.
    event.stopPropagation();
    openFinder();
  } else if (event.target === finder()) lower(finder());
  else if (event.target === peek()) lower(peek());
  else if (event.target.closest("[data-close]")) peek().close();
  else if (!(event.ctrlKey || event.metaKey || event.shiftKey)) {
    // Liên kết nằm giữa chữ của một ghi chú cũng mở ra ở ô xem, chứ không rời trang đang đọc hay đang viết.
    const link = event.target.closest("[data-peek], .prose a[href^='/notes/']:not([href*='?'])");
    if (!link) return;
    event.preventDefault();
    event.stopPropagation();
    open(link);
  }
}, true);

document.addEventListener("keydown", (event) => {
  const { key, target } = event;
  if ((event.ctrlKey || event.metaKey) && key.toLowerCase() === "k") {
    event.preventDefault();
    return openFinder();
  }
  if (key === "Escape" && finder()?.contains(target)) {
    // Mặc định, lần bấm đầu chỉ xóa chữ trong ô tìm và phải bấm thêm lần nữa mới đóng.
    event.preventDefault();
    return finder().close();
  }
  const choices = [...(target.closest?.("#tim-nhanh")?.querySelectorAll(".found a, .found button") ?? [])];
  if (!choices.length) return;
  const place = choices.indexOf(target);
  if (key === "ArrowDown" || key === "ArrowUp") {
    event.preventDefault();
    const next = place + (key === "ArrowDown" ? 1 : -1);
    if (next < 0) finder().querySelector("input").focus();
    else choices[Math.min(next, choices.length - 1)].focus();
  } else if (key === "Enter" && place < 0) {
    event.preventDefault();
    choices[0].click();
  }
}, true);

// Kết quả hiện ra trong lúc con trỏ vẫn ở ô tìm, nên người nghe trang cần được báo là có gì mới.
document.addEventListener("htmx:afterSwap", ({ detail: { target } }) => {
  if (!target?.matches(".found")) return;
  const n = target.querySelectorAll("a").length;
  target.nextElementSibling.textContent = n ? t("Có {n} kết quả.", { n }) : target.querySelector(".meta")?.textContent ?? "";
});
