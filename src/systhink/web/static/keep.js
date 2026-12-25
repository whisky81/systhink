// Hai ngăn nhớ của trình duyệt. Trình duyệt cấm lưu, hoặc đã đầy, thì mọi thứ khác vẫn chạy, chỉ là không nhớ.
const safely = (work, otherwise) => {
  try {
    return work() ?? otherwise;
  } catch {
    return otherwise;
  }
};

/** open là hàm, vì chỉ cần nhắc tới ngăn nhớ là trình duyệt đã có thể báo lỗi. Giá trị rỗng nghĩa là quên đi. */
const shelf = (open) => ({
  get: (key) => safely(() => open().getItem(key), ""),
  set: (key, value) => safely(() => (value ? open().setItem(key, value) : open().removeItem(key))),
  keys: () => safely(() => Object.keys(open()), []),
});

/** Đóng thẻ là mất, và không gửi đi đâu. */
export const tab = shelf(() => sessionStorage);
/** Còn lại trên máy này. */
export const machine = shelf(() => localStorage);

/** Người đang đăng nhập, dưới dạng một mã. Khách thì rỗng. */
export const who = () => document.querySelector("[data-who]")?.dataset.who ?? "";
