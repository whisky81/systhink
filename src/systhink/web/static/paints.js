// Ô chọn màu: vẽ mẫu, đánh dấu màu đang dùng, và đổi màu ngay khi bấm. Phần tính màu nằm ở theme.js.
const { theme } = window;
const box = () => document.getElementById("mau-sac");
const inputs = () => box().querySelectorAll("input[type=color]");

function show() {
  if (!box()) return;
  const choice = theme.saved(), [page, go] = theme.colors(choice);
  document.querySelector("[popovertarget=mau-sac]").hidden = false;
  for (const button of box().querySelectorAll("[data-look]")) {
    const { look } = button.dataset, [back, front] = theme.sample({ look, mode: choice.mode ?? "auto" });
    button.style.setProperty("--back", back);
    button.style.setProperty("--front", front);
    button.setAttribute("aria-pressed", look === choice.look);
  }
  // Màu tự chọn thì sáng hay tối là do chính màu nền đó.
  for (const button of box().querySelectorAll("[data-mode]")) button.setAttribute("aria-pressed", button.dataset.mode === choice.mode);
  inputs()[0].value = page;
  inputs()[1].value = go;
  inputs()[0].closest(".own").toggleAttribute("aria-current", choice.look === "own");
}

document.addEventListener("click", ({ target }) => {
  const button = target.closest("#mau-sac button");
  if (!button) return;
  const { look, mode } = theme.saved(), picked = button.dataset;
  theme.save({ look: picked.look ?? (look === "own" ? "sky" : look), mode: picked.mode ?? mode ?? "auto" });
});
document.addEventListener("input", ({ target }) => {
  if (!target.matches("#mau-sac input[type=color]")) return;
  const [page, go] = [...inputs()].map((input) => input.value);
  theme.save({ look: "own", page, go });
});
addEventListener("theme", show);
matchMedia("(prefers-color-scheme: dark)").addEventListener("change", show);
document.addEventListener("htmx:afterSwap", show);
show();
