// Ô viết ghi chú: gợi ý ghi chú để nối tới, và các nút tắt. Tắt JavaScript thì vẫn là một ô chữ bình thường.
import { t } from "./words.js";

const SHOWN = 8, NEAR = 5;
const OPEN_LINK = /\[\[([^\[\]|#\n]*)$/, LINKS = /\[\[([^\[\]|#\n]*)[^\[\]\n]*(?:\]\])?/g;
// Chữ Latin và chữ số dính liền thì thành một từ: "An" không nằm trong "Anh". Tiếng Nhật hay tiếng Trung
// không có dấu cách, nên không xét như vậy được.
const LETTER = "[\\p{Script=Latin}\\p{M}\\p{N}]";
// Con trỏ của ô chưa ai chạm vào nằm ở đầu ô, nhưng người ta muốn thêm vào cuối.
const touched = new WeakSet(), lists = new WeakMap();

// Giống hàm key và fold của máy chủ.
const key = (name) => name.normalize("NFC").toLowerCase().replace(/\s+/g, " ").trim();
const fold = (text) => key(text).normalize("NFD").replace(/\p{M}/gu, "").replaceAll("\u0111", "d");
const areaOf = (part) => part.closest(".writer").querySelector("textarea");
const opened = (area) => OPEN_LINK.exec(area.value.slice(0, area.selectionStart));

/** Tên các ghi chú khác. Chúng đi kèm trang, nên gợi ý hiện ra ngay mà không phải hỏi máy chủ. */
function known(area) {
  const writer = area.closest(".writer"), own = key(area.form.elements.title?.value ?? "");
  if (!lists.has(writer)) {
    const names = [...writer.querySelectorAll(".known option")].map((option) => option.value);
    lists.set(writer, names.map((name) => ({ name, key: key(name), plain: fold(name) })));
  }
  return lists.get(writer).filter((note) => note.key !== own);
}

let count = 0;
function choice(name, aside = "") {
  const item = document.createElement("li"), button = document.createElement("button");
  Object.assign(button, { type: "button", className: "quiet", textContent: name, id: `goi-y-${++count}` });
  button.dataset.title = name;
  if (aside) {
    const small = Object.assign(document.createElement("span"), { className: "meta", textContent: aside });
    button.append(" ", small);
  }
  item.append(button);
  return item;
}

/** Con trỏ vẫn ở ô chữ, nên trình đọc màn hình chỉ biết đang chọn dòng nào nhờ aria-activedescendant. */
function mark(area, picked) {
  for (const one of area.closest(".writer").querySelectorAll(".names button")) one.setAttribute("aria-selected", one === picked);
  if (picked) area.setAttribute("aria-activedescendant", picked.id);
  else area.removeAttribute("aria-activedescendant");
}

function close(area) {
  area.closest(".writer").querySelector(".names").replaceChildren();
  mark(area);
}

/** Đang gõ dở [[ thì mở danh sách tên khớp, ngay tại con trỏ. Tên bắt đầu bằng đúng chữ đang gõ đứng trước. */
function suggest(area) {
  const typed = opened(area);
  if (!typed) return close(area);
  const name = typed[1].trim(), asked = fold(name), list = area.closest(".writer").querySelector(".names");
  const found = known(area).filter((note) => asked.split(" ").every((word) => note.plain.includes(word)));
  found.sort((a, b) => b.plain.startsWith(asked) - a.plain.startsWith(asked));
  const items = found.slice(0, SHOWN).map((note) => choice(note.name));
  if (name && !found.some((note) => note.key === key(name))) items.push(choice(name, t("chưa có, vẫn nối được")));
  if (!items.length) items.push(Object.assign(document.createElement("li"), { className: "meta", textContent: t("Gõ tên ghi chú muốn nối tới") }));
  for (const item of items) {
    item.role = "presentation";
    item.querySelector("button")?.setAttribute("role", "option");
  }
  list.replaceChildren(...items);
  list.id ||= `ds-${++count}`;
  area.setAttribute("aria-autocomplete", "list");
  area.setAttribute("aria-controls", list.id);
  mark(area, list.querySelector("button"));
  settle(list, area, typed[0].length);
}

/** Đặt danh sách ngay dưới con trỏ, hoặc phía trên nếu bên dưới hết chỗ. Trình duyệt không nói con trỏ đang ở
    đâu trong ô chữ, nên dựng một bản sao vô hình của ô rồi đo trên đó. */
function settle(list, area, back) {
  const twin = document.createElement("div"), mark = document.createElement("span"), look = getComputedStyle(area);
  for (const name of ["font", "letter-spacing", "word-break", "overflow-wrap", "padding", "border", "width"]) twin.style.setProperty(name, look.getPropertyValue(name));
  twin.className = "twin";
  mark.textContent = "[[";
  twin.append(area.value.slice(0, area.selectionStart - back), mark);
  area.closest(".writer").append(twin);
  const box = area.getBoundingClientRect(), home = twin.offsetParent.getBoundingClientRect();
  const x = box.left - home.left + mark.offsetLeft, line = box.top - home.top + mark.offsetTop - area.scrollTop;
  const y = line + mark.offsetHeight + 4, bottom = visualViewport.offsetTop + visualViewport.height;
  const above = home.top + y + list.offsetHeight > bottom && home.top + line > list.offsetHeight;
  list.style.setProperty("--x", `${Math.max(0, Math.min(x, home.width - list.offsetWidth))}px`);
  list.style.setProperty("--y", `${above ? line - list.offsetHeight - 4 : y}px`);
  twin.remove();
}

// Che một đoạn đi mà mọi chữ còn lại vẫn đứng đúng vị trí.
const hide = (text, part) => text.replace(part, (found) => "\n".repeat(found.length));

/** Những chỗ nhắc tới một cái tên. */
const calls = (name) => new RegExp(`(?<!${LETTER})${name.replace(/[.*+?^${}()|[\]\\/]/g, "\\$&")}(?!${LETTER})`, "giu");

/** Ghi chú được nhắc tên mà chưa nối. Tên dài xét trước: nhắc "Nợ xấu" thì không phải là nhắc "Nợ". */
function named(area, notes) {
  const found = [];
  let text = hide(area.value, LINKS);
  for (const note of notes.toSorted((a, b) => b.name.length - a.name.length)) {
    // Xét nhanh trước, vì có thể có hàng nghìn cái tên.
    if (!key(text).includes(note.key)) continue;
    const place = calls(note.name).exec(text);
    if (place) found.push({ note, start: place.index, end: place.index + place[0].length });
    text = hide(text, calls(note.name));
  }
  return found.sort((a, b) => a.start - b.start);
}

/** Hàng ghi chú có thể nối tới, luôn hiện dưới ô viết: thứ vừa được nhắc tên đứng trước, rồi tới thứ mới nhất. */
function offer(area) {
  const row = area.closest(".writer").querySelector(".near");
  if (!row) return;
  const linked = new Set([...area.value.matchAll(LINKS)].map((link) => key(link[1])));
  const isFree = (note) => !linked.has(note.key), all = known(area), free = all.filter(isFree);
  const said = named(area, all).map(({ note }) => note).filter(isFree);
  const shown = [...new Set([...said, ...free])].slice(0, NEAR);
  row.hidden = !shown.length;
  row.querySelector("ul").replaceChildren(...shown.map((note) => {
    const item = choice(note.name);
    item.firstElementChild.classList.toggle("named", said.includes(note));
    return item;
  }));
}

/** Nối tới một ghi chú: điền nốt chỗ đang gõ dở, hoặc bọc chỗ vừa nhắc tên, hoặc thêm vào chỗ con trỏ. */
function connect(area, name) {
  const typed = opened(area), found = named(area, known(area)).find(({ note }) => note.name === name);
  const end = touched.has(area) ? area.selectionEnd : area.value.length;
  if (typed) {
    // Con trỏ đang ở giữa một liên kết có sẵn thì thay cả tên cũ, tới hết dấu ]].
    const after = /^[^\[\]\n]*\]\]/.exec(area.value.slice(end))?.[0].length ?? 0;
    area.setRangeText(`${name}]]`, end - typed[1].length, end + after, "end");
  } else if (found) area.setRangeText(`[[${area.value.slice(found.start, found.end)}]]`, found.start, found.end, "end");
  else area.setRangeText(`${/\S$/.test(area.value.slice(0, end)) ? " " : ""}[[${name}]]`, end, end, "end");
  area.focus();
  area.dispatchEvent(new Event("input", { bubbles: true }));
}

function wrap(button) {
  const area = areaOf(button), [before, after] = button.dataset.wrap.split("|");
  const { selectionStart: start, selectionEnd: end } = area;
  // Danh sách phải bắt đầu ở đầu dòng.
  const lead = before === "- " && start > 0 && area.value[start - 1] !== "\n" ? `\n${before}` : before;
  area.setRangeText(lead + area.value.slice(start, end) + after, start, end, "end");
  if (start === end) area.selectionStart = area.selectionEnd = start + lead.length;
  area.focus();
  area.dispatchEvent(new Event("input", { bubbles: true }));
}

// Thanh nút chỉ hiện khi có script để chạy chúng.
function reveal() {
  for (const tools of document.querySelectorAll(".tools[hidden]")) {
    tools.hidden = false;
    offer(areaOf(tools));
  }
}
document.addEventListener("htmx:load", reveal);
reveal();

const isArea = (target) => target.matches?.("textarea[data-wiki]");
document.addEventListener("focusin", ({ target }) => { if (isArea(target)) touched.add(target); });
document.addEventListener("focusout", ({ target }) => { if (isArea(target)) close(target); });
// Bàn phím điện thoại vừa mở ra, hoặc màn hình vừa xoay: danh sách đang mở phải tìm lại chỗ của nó.
visualViewport.addEventListener("resize", () => { if (isArea(document.activeElement)) suggest(document.activeElement); });
document.addEventListener("input", ({ target }) => {
  if (!isArea(target)) return;
  suggest(target);
  offer(target);
});
// Con trỏ có thể rời khỏi hoặc quay lại một liên kết đang gõ dở mà không gõ thêm chữ nào.
document.addEventListener("keyup", ({ target, key: pressed }) => { if (isArea(target) && /^(Arrow(Left|Right)|Home|End)$/.test(pressed)) suggest(target); });
// Giữ con trỏ ở lại ô chữ. Nếu không, bàn phím trên điện thoại đóng lại mỗi lần chọn.
document.addEventListener("mousedown", (event) => { if (event.target.closest(".names, .near, .tools")) event.preventDefault(); });
document.addEventListener("click", ({ target }) => {
  const title = target.closest(".writer [data-title]"), tool = target.closest("[data-wrap]");
  if (title) connect(areaOf(title), title.dataset.title);
  else if (tool) wrap(tool);
  else if (isArea(target)) suggest(target);
});

document.addEventListener("keydown", (event) => {
  const { key: pressed, target } = event;
  // Bộ gõ tiếng Việt, tiếng Nhật… cũng dùng phím Enter và mũi tên để chọn chữ.
  if (!isArea(target) || event.isComposing) return;
  if (pressed === "Enter" && (event.ctrlKey || event.metaKey)) {
    event.preventDefault();
    return target.form.requestSubmit();
  }
  const choices = [...target.closest(".writer").querySelectorAll(".names button")];
  if (!choices.length) return;
  const place = choices.findIndex((one) => one.ariaSelected === "true");
  if (pressed === "ArrowDown" || pressed === "ArrowUp") {
    const next = choices.at((place + (pressed === "ArrowDown" ? 1 : -1)) % choices.length);
    mark(target, next);
    next.scrollIntoView({ block: "nearest" });
  } else if (pressed === "Enter" || pressed === "Tab") choices[place].click();
  else if (pressed === "Escape") close(target);
  else return;
  event.preventDefault();
}, true);
