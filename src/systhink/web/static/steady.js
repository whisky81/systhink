// Giữ cho app đứng vững khi mạng chậm và tay nhanh.
import { tab, who } from "./keep.js";

/** Bấm đúp thì vẫn chỉ gửi một lần. HTMX đánh dấu form đang gửi bằng lớp htmx-request. Form mà
    trình duyệt tự gửi thì tự đánh dấu ở đây. */
document.addEventListener("submit", (event) => {
  const form = event.target;
  if (form.matches(".htmx-request, [data-sent]")) {
    event.preventDefault();
    event.stopPropagation();
  } else if (form.closest("[hx-boost='false']")) {
    form.dataset.sent = "";
    // Người dùng có thể bấm dừng giữa chừng rồi muốn gửi lại.
    setTimeout(() => delete form.dataset.sent, 8000);
  }
}, true);
// Bấm quay lại thì trình duyệt có thể đưa ra đúng trang cũ, với dấu vẫn còn.
addEventListener("pageshow", () => document.querySelectorAll("[data-sent]").forEach((form) => delete form.dataset.sent));

// Máy chủ trả về /problems/…#ghi-chu, nhưng khi HTMX đi theo thì mất phần sau dấu #, và trang nhảy lên
// đầu. Phần nào của trang ghi data-stay thì gửi form ở đó xong vẫn ở lại đó, thấy ngay thứ vừa lưu.
document.addEventListener("htmx:beforeSwap", ({ detail }) => {
  const { elt, verb, boosted } = detail.requestConfig, place = elt.closest("[data-stay]")?.dataset.stay;
  if (!boosted || verb !== "post" || detail.isError) return;
  // Xóa một thứ, hay trả lời một câu, mà vẫn ở trang đó thì trang đứng yên, chỉ thứ vừa đổi là đổi.
  const pushed = detail.xhr.getResponseHeader("hx-push-url");
  const landed = pushed === "false" ? location.pathname : pushed ?? new URL(detail.xhr.responseURL).pathname;
  if (elt.matches(".ask, [data-still] *") && landed === location.pathname) detail.swapOverride = "show:none";
  else if (place) detail.swapOverride = `show:${place}:top`;
});

// HTMX thay cả trang thì bàn phím và trình đọc màn hình rơi về đầu trang mà không nghe thấy gì. Đưa chúng tới
// câu đang hỏi nếu vừa gửi một form, còn không thì tới tên của trang vừa mở.
document.addEventListener("htmx:afterSettle", ({ detail: { target, requestConfig } }) => {
  if (target !== document.body || document.activeElement !== document.body) return;
  const asked = requestConfig?.verb === "post" && document.querySelector("[data-start]");
  const place = asked || document.querySelector("h1");
  if (!place) return;
  place.tabIndex = -1;
  place.focus({ preventScroll: true });
});

// Lời nhắn ở mép dưới. Trang vẫn đứng yên, nên chữ vừa gõ còn nguyên.
const tell = (id, shown) => { const note = document.getElementById(id); if (note) note.hidden = !shown; };
document.addEventListener("htmx:beforeRequest", () => { for (const id of ["mat-mang", "nguoi-khac"]) tell(id, false); });
// Mất mạng thì HTMX im lặng, nhưng người dùng cần biết là chưa gửi được.
for (const kind of ["htmx:sendError", "htmx:timeout"]) document.addEventListener(kind, () => tell("mat-mang", true));
// Lần gửi nào cũng nói trang này đang là của ai: một thẻ khác đã đăng nhập tài khoản khác thì máy chủ không lưu.
// Và nói máy này đang ở múi giờ nào: ngày giờ theo nơi người dùng ở, chứ không theo nơi đặt máy chủ.
document.addEventListener("htmx:configRequest", ({ detail }) => {
  if (who()) detail.headers["X-Who"] = who();
  detail.headers["X-Zone"] = Intl.DateTimeFormat().resolvedOptions().timeZone;
});
document.addEventListener("htmx:beforeSwap", ({ detail }) => {
  if (!detail.xhr.getResponseHeader("x-who")) return;
  detail.shouldSwap = false;
  tell("nguoi-khac", true);
});

// Gõ tên một mục rồi bấm Enter thì chưa biết là tăng hay giảm, nên đưa bàn phím tới hai lựa chọn đó.
document.addEventListener("keydown", (event) => {
  const { target, key, isComposing } = event, choice = target.matches("input[list]") && target.form.querySelector(".pick button:enabled");
  if (!choice || key !== "Enter" || isComposing) return;
  event.preventDefault();
  if (target.reportValidity()) choice.focus();
});

// Gõ hay dán đủ số thì vào luôn.
document.addEventListener("input", ({ target }) => {
  if (target.matches(".code") && target.value.replace(/\D/g, "").length === 8) target.form.requestSubmit();
});

// Quay lại thì về đúng chỗ đang đọc. HTMX chỉ nhớ chỗ khi nó chép cả trang, mà app đã tắt việc chép.
const places = new Map();
document.addEventListener("htmx:beforeHistorySave", ({ detail }) => places.set(detail.path, scrollY));
document.addEventListener("htmx:historyRestore", ({ detail }) => scrollTo(0, places.get(detail.path) ?? 0));

// Trang nhập mã nói được là mở hộp thư nào, và điền nhầm thì quay lại sửa chứ không gõ lại từ đầu.
// Email chỉ nằm trong thẻ đang mở, không gửi đi thêm lần nào, và mất khi mở một trang khác.
const mailbox = () => {
  const box = document.querySelector("#email"), named = document.querySelector("[data-typed]"), typed = tab.get("email");
  if (box) {
    box.value ||= typed;
    box.form.addEventListener("submit", () => tab.set("email", box.value.trim()));
  } else if (named && typed) {
    named.querySelector("strong").textContent = typed;
    named.hidden = false;
    named.nextElementSibling.hidden = true;
  } else if (!named) tab.set("email", "");
};

// Khách gõ chuyện của mình ngay ở trang đầu, rồi mới đăng nhập. Chuyện đó chờ trong thẻ đang mở, và chỉ tới
// máy chủ cùng lúc với mã đăng nhập.
const story = () => {
  const box = document.querySelector("[data-story]"), echo = document.querySelector("[data-told]"), told = tab.get("story");
  if (box) {
    box.value ||= told;
    box.form.addEventListener("submit", () => tab.set("story", box.value.trim()));
  } else if (who()) tab.set("story", "");
  if (echo && told) {
    echo.querySelector("strong").textContent = told;
    echo.hidden = false;
  }
  const form = document.querySelector("form[action='/login/code']");
  if (form) [form.elements.story.value, form.elements.back.value] = [told, tab.get("last")];
  // Hết phiên giữa chừng thì đăng nhập xong quay lại đúng trang đang mở.
  if (who()) tab.set("last", location.pathname + location.search);
};

// Tìm, mở một ghi chú, rồi quay lại: kết quả vẫn phải còn đó. Chữ đang tìm không bao giờ nằm trong địa chỉ trang,
// nên nó chờ trong thẻ đang mở và được gửi lại.
const RESULTS = "/notes/search";
document.addEventListener("submit", ({ target, submitter }) => {
  if (target.getAttribute("action") === RESULTS) tab.set("tim", JSON.stringify([who(), target.elements.q.value, submitter?.value]));
}, true);
// HTMX lắp từng phần của trang rồi mới báo từng phần đã xong. Gửi sớm hơn thì trình duyệt tự gửi, và lùi lại bị kẹt.
document.addEventListener("htmx:load", ({ target }) => {
  const form = target.querySelector("form[role=search]");
  if (location.pathname !== RESULTS || !form || form.elements.q.value) return;
  const [owner, q, page] = JSON.parse(tab.get("tim") || "[]");
  if (!q || owner !== who()) return;
  form.elements.q.value = q;
  if (page) form.append(Object.assign(document.createElement("input"), { type: "hidden", name: "page", value: page }));
  form.requestSubmit();
});

for (const ready of [mailbox, story]) {
  ready();
  document.addEventListener("htmx:afterSwap", ready);
}
