// Giữ cho app đứng vững khi mạng chậm và tay nhanh.
const LOST = "#mat-mang";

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
  // Xóa một thứ rồi vẫn ở trang đó thì trang đứng yên, chỉ thứ đó biến mất.
  const landed = detail.xhr.getResponseHeader("hx-push-url") ?? new URL(detail.xhr.responseURL).pathname;
  if (elt.matches(".ask") && landed === location.pathname) detail.swapOverride = "show:none";
  else if (place) detail.swapOverride = `show:${place}:top`;
});

// Mất mạng thì HTMX im lặng. Người dùng cần biết là chưa gửi được, và chữ mình gõ còn nguyên.
const tell = (lost) => { const note = document.querySelector(LOST); if (note) note.hidden = !lost; };
for (const kind of ["htmx:sendError", "htmx:timeout"]) document.addEventListener(kind, () => tell(true));
document.addEventListener("htmx:beforeRequest", () => tell(false));

// Quay lại thì về đúng chỗ đang đọc. HTMX chỉ nhớ chỗ khi nó chép cả trang, mà app đã tắt việc chép.
const places = new Map();
document.addEventListener("htmx:beforeHistorySave", ({ detail }) => places.set(detail.path, scrollY));
document.addEventListener("htmx:historyRestore", ({ detail }) => scrollTo(0, places.get(detail.path) ?? 0));

// Trang nhập mã nói được là mở hộp thư nào, và điền nhầm thì quay lại sửa chứ không gõ lại từ đầu.
// Email chỉ nằm trong thẻ đang mở, không gửi đi thêm lần nào, và mất khi mở một trang khác.
const mailbox = () => {
  const box = document.querySelector("#email"), named = document.querySelector("[data-typed]");
  const typed = sessionStorage.getItem("email") ?? "";
  if (box) {
    box.value ||= typed;
    box.form.addEventListener("submit", () => sessionStorage.setItem("email", box.value.trim()));
  } else if (named && typed) {
    named.querySelector("strong").textContent = typed;
    named.hidden = false;
    named.nextElementSibling.hidden = true;
  } else if (!named) sessionStorage.removeItem("email");
};
mailbox();
document.addEventListener("htmx:afterSwap", mailbox);
