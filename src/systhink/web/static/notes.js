// Tiện ích khi viết ghi chú. Mọi thứ ở đây chỉ là đường tắt: tắt JavaScript thì app vẫn dùng được.
const OPEN_LINK = /\[\[([^\[\]|#\n]*)$/;
const finder = () => document.getElementById("tim-nhanh");

// Thanh nút chỉ hiện khi có script để chạy chúng.
const reveal = () => document.querySelectorAll(".tools[hidden]").forEach((tools) => { tools.hidden = false; });
document.addEventListener("htmx:load", reveal);
reveal();

function openFinder() {
  const box = finder();
  if (!box || box.open) return;
  box.showModal();
  box.querySelector("input").select();
  htmx.trigger(box.querySelector("input"), "open");
}

let latest = 0;
/** Đang gõ dở [[ thì hỏi máy chủ những tên khớp. */
async function suggest(area) {
  const list = area.closest(".writer").querySelector(".names");
  const typed = OPEN_LINK.exec(area.value.slice(0, area.selectionStart));
  const turn = ++latest;
  if (!typed) return list.replaceChildren();
  const answer = await fetch("/notes/find", { method: "POST", body: new URLSearchParams({ names: true, q: typed[1] }) });
  // Câu trả lời của lần gõ trước có thể về sau. HTML này do máy chủ dựng và đã thoát ký tự.
  if (answer.ok && turn === latest) list.innerHTML = await answer.text();
}

function complete(button) {
  const writer = button.closest(".writer"), area = writer.querySelector("textarea");
  const end = area.selectionStart, typed = OPEN_LINK.exec(area.value.slice(0, end));
  if (typed) {
    // Người dùng có thể đã có sẵn ]] phía sau con trỏ.
    const after = area.value.slice(end).startsWith("]]") ? 2 : 0;
    area.setRangeText(`${button.dataset.title}]]`, end - typed[1].length, end + after, "end");
  }
  latest++;
  writer.querySelector(".names").replaceChildren();
  area.focus();
}

function wrap(button) {
  const area = button.closest(".writer").querySelector("textarea");
  const [before, after] = button.dataset.wrap.split("|");
  const { selectionStart: start, selectionEnd: end } = area;
  // Danh sách phải bắt đầu ở đầu dòng.
  const lead = before === "- " && start > 0 && area.value[start - 1] !== "\n" ? `\n${before}` : before;
  area.setRangeText(lead + area.value.slice(start, end) + after, start, end, "end");
  if (start === end) area.selectionStart = area.selectionEnd = start + lead.length;
  area.focus();
  suggest(area);
}

const peek = () => document.getElementById("xem-nhanh");
let asked = 0;
/** Chạm một ngôi sao hay một hòn đảo thì xem được ngay, không phải rời trang đang mở. */
async function open(link) {
  const box = peek(), turn = ++asked, page = link.getAttribute("href");
  const answer = await fetch(link.dataset.peek).catch(() => null);
  // Hết phiên đăng nhập hoặc mất mạng: mở trang như một liên kết thường, trang đó sẽ nói rõ.
  if (!answer?.ok || answer.redirected) return location.assign(page);
  const piece = await answer.text();
  if (turn !== asked || !box.isConnected) return;
  // HTML này do máy chủ dựng và đã lọc, giống trang của chính thứ đó.
  box.innerHTML = piece;
  htmx.process(box);
  if (!box.open) box.showModal();
  box.scrollTop = 0;
}

document.addEventListener("input", ({ target }) => { if (target.matches("textarea[data-wiki]")) suggest(target); });

document.addEventListener("click", (event) => {
  const title = event.target.closest(".names [data-title]"), tool = event.target.closest("[data-wrap]");
  if (title) complete(title);
  else if (tool) wrap(tool);
  else if (event.target.closest("[data-find]")) {
    event.preventDefault();
    // Chặn HTMX đi theo liên kết: nút này chỉ mở ô tìm.
    event.stopPropagation();
    openFinder();
  } else if (event.target === finder()) finder().close();
  else if (event.target === peek() || event.target.closest("[data-close]")) peek().close();
  else if (event.target.closest("[data-peek]") && !(event.ctrlKey || event.metaKey || event.shiftKey)) {
    event.preventDefault();
    event.stopPropagation();
    open(event.target.closest("[data-peek]"));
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
  const box = target.closest?.(".writer, #tim-nhanh");
  const choices = [...(box?.querySelectorAll(".names button, .found a, .found button") ?? [])];
  if (!choices.length) return;
  const place = choices.indexOf(target);
  if (key === "ArrowDown" || key === "ArrowUp") {
    event.preventDefault();
    const next = place + (key === "ArrowDown" ? 1 : -1);
    if (next < 0) box.querySelector("textarea, input").focus();
    else choices[Math.min(next, choices.length - 1)].focus();
  } else if (key === "Enter" && place < 0 && target.matches("textarea, input")) {
    event.preventDefault();
    choices[0].click();
  } else if (key === "Escape" && box.matches(".writer")) {
    latest++;
    box.querySelector(".names").replaceChildren();
  }
}, true);
