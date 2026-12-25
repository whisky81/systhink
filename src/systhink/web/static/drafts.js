// Chữ đang viết dở không mất khi bấm nhầm sang trang khác, tải lại trang, hay hết phiên đăng nhập.
import { tab, who } from "./keep.js";
import { t } from "./words.js";

const DRAFT = "nhap:", FIELD = "textarea[name], input[name]:not([type]), input[name][type=text]";
const LEAVING = "[action='/logout'], [action='/account/sessions/end'], [action='/account/delete']";

/** Hai thẻ cùng sửa một ghi chú thì bản tới sau được giữ riêng ra, nhưng vẫn dùng chỗ cất của bản gốc. */
const actionOf = (form) => form.dataset.instead ?? form.getAttribute("action");

/** Chỗ cất chữ của một form: của ai, trang nào, form nào. Người dùng khác trên cùng máy thì khác chỗ. */
const home = (form) => `${DRAFT}${who()} ${location.pathname} ${actionOf(form)}`;
/** Chỗ cất chữ của một ô trong form đó. Hai form có thể gửi tới cùng một nơi, nên phải đếm thêm là ô thứ mấy. */
function place(field) {
  const action = actionOf(field.form), same = (one) => one.name === field.name && one.form && actionOf(one.form) === action;
  return `${home(field.form)} ${field.name} ${[...document.querySelectorAll(FIELD)].filter(same).indexOf(field)}`;
}
/** Chữ viết dở này viết trên bản nào của ghi chú. */
const version = (form) => `${home(form)} seen`;

const isDraft = (field) => who() && field.matches?.(FIELD) && field.form?.method === "post";
const isChanged = (field) => isDraft(field) && field.value !== field.defaultValue;

/** Điền lại chữ viết dở, và nói rõ đó là chữ chưa lưu để không ai tưởng nó đã nằm trên máy chủ. */
function restore(field) {
  const written = tab.get(place(field)), { form } = field, { seen } = form.elements;
  if (!written || form.dataset.instead || field.value !== field.defaultValue || written === field.value) return;
  field.value = written;
  if (seen) {
    // Gửi đi thì vẫn phải nói đúng bản đó, để máy chủ biết nếu nơi khác đã sửa.
    seen.dataset.now ??= seen.value;
    seen.value = tab.get(version(form)) || seen.value;
  }
  const note = document.createElement("p"), drop = document.createElement("button");
  note.className = "meta draft";
  Object.assign(drop, { type: "button", className: "link", textContent: t("Bỏ đi") });
  drop.addEventListener("click", () => {
    field.value = field.defaultValue;
    note.remove();
    if (seen && !form.querySelector(".draft")) seen.value = seen.dataset.now;
    field.dispatchEvent(new Event("input", { bubbles: true }));
  });
  note.append(t("Chữ bạn viết dở, chưa lưu."), " ", drop);
  (field.closest("label") ?? field).after(note);
  field.closest("details:not([open])")?.setAttribute("open", "");
  field.dispatchEvent(new Event("input", { bubbles: true }));
}

// Đóng thẻ là mất chữ, nên trình duyệt hỏi lại một câu.
const isWriting = () => [...document.querySelectorAll("textarea")].some(isChanged);
const ask = (event) => event.preventDefault();
function watch() {
  const writing = isWriting();
  removeEventListener("beforeunload", ask);
  if (writing) addEventListener("beforeunload", ask);
  document.querySelectorAll("[data-unsaved]").forEach((mark) => { mark.hidden = !writing; });
}

let day = "";
function open() {
  const me = who(), mine = `${DRAFT}${me} `;
  day = new Date().toDateString();
  if (!me) return;
  for (const key of tab.keys()) if (key.startsWith(DRAFT) && !key.startsWith(mine)) tab.set(key, "");
  document.querySelectorAll(FIELD).forEach((field) => { if (isDraft(field)) restore(field); });
  document.querySelectorAll("[data-owed]").forEach((note) => { note.hidden = !tab.keys().some((key) => key.startsWith(mine + note.dataset.owed)); });
  watch();
}

document.addEventListener("input", ({ target }) => {
  if (!isDraft(target)) return;
  const { form } = target, { seen } = form.elements;
  tab.set(place(target), isChanged(target) ? target.value : "");
  if (seen) tab.set(version(form), [...form.elements].some(isChanged) ? seen.value : "");
  watch();
});

document.addEventListener("submit", ({ target }) => {
  removeEventListener("beforeunload", ask);
  // Tự đăng xuất thì không để lại gì cho người dùng máy sau mình.
  if (target.matches(LEAVING)) for (const key of tab.keys()) if (key.startsWith(DRAFT) || ["last", "tim"].includes(key)) tab.set(key, "");
}, true);

// Chỉ quên khi máy chủ đã nhận. Bị đưa về trang đăng nhập nghĩa là chưa lưu.
document.addEventListener("htmx:beforeSwap", ({ detail: { xhr, requestConfig: { verb, elt: form } } }) => {
  if (verb !== "post" || xhr.status >= 400 || !form.matches("form")) return;
  if (new URL(xhr.responseURL).pathname === "/login") return;
  for (const field of form.elements) if (isDraft(field)) tab.set(place(field), "");
  tab.set(version(form), "");
});

// Để trang mở qua đêm thì chữ "hôm nay" trên trang đã là hôm qua. Quay lại thì mở ngày mới, trừ khi đang viết dở.
document.addEventListener("visibilitychange", () => {
  if (!document.hidden && day !== new Date().toDateString() && document.querySelector("[name=day]") && !isWriting()) location.reload();
});

open();
document.addEventListener("htmx:afterSwap", open);
