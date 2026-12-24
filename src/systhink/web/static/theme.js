/* Màu của trang, theo ý người dùng. Đây là script thường, chạy trước khi trang hiện ra, nên không có khoảnh khắc
   nào thấy màu cũ. Người dùng chỉ chọn hai màu: nền và nút. Mọi màu còn lại được tính từ hai màu đó, và chữ
   luôn được chỉnh cho tới khi đủ tương phản để đọc. Tắt JavaScript thì trang dùng màu mặc định trong app.css. */
window.theme = (() => {
  const KEY = "mau", root = document.documentElement, system = matchMedia("(prefers-color-scheme: dark)");
  // Mỗi bộ: nền sáng, nền tối, nút. Bộ "sky" là màu mặc định, nằm sẵn trong app.css.
  const LOOKS = {
    sky: null,
    paper: ["#faf7f0", "#1f1d1a", "#e58a5f"],
    graphite: ["#f4f4f5", "#151517", "#f2c14e"],
    forest: ["#edf6ee", "#11201a", "#f5b83d"],
    sea: ["#e6f7f7", "#0a2227", "#ff9e7a"],
    lavender: ["#f4f0ff", "#1b1630", "#b9a2ff"],
    sakura: ["#fff0f5", "#27121c", "#ff94b8"],
    sunset: ["#fff2e4", "#2a1610", "#ff9a5a"],
  };
  // Màu mang nghĩa giữ nguyên sắc ở mọi bộ: xanh là tăng, đỏ là giảm. Mỗi màu: nền sáng, nền tối, độ tương phản cần có.
  const SIGNALS = {
    up: ["#08693f", "#5fe3a8", 4.5], down: ["#c22b4f", "#ff8da6", 4.5], warn: ["#8a5700", "#ffd76a", 4.5],
    reinforcing: ["#c4204c", "#ff8da6", 4.5], balancing: ["#0f62b5", "#6db8ff", 4.5], plain: ["#5a6596", "#93a0d6", 3],
    changed: ["#1674d1", "#3d8fe0", 3], unchanged: ["#d1507a", "#d9608a", 3],
  };
  const HEX = /^#[0-9a-f]{6}$/;

  // Đổi qua lại giữa mã màu và OKLCH: độ sáng, độ đậm, sắc màu. Trong hệ này đổi sắc màu thì độ sáng vẫn giữ nguyên.
  const linear = (v) => (v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4);
  const curved = (v) => (v <= 0.0031308 ? v * 12.92 : 1.055 * v ** (1 / 2.4) - 0.055);
  const light = (hex) => [1, 3, 5].map((at) => linear(parseInt(hex.slice(at, at + 2), 16) / 255));
  function lch(hex) {
    const [r, g, b] = light(hex);
    const [l, m, s] = [[0.4122214708, 0.5363325363, 0.0514459929], [0.2119034982, 0.6806995451, 0.1073969566], [0.0883024619, 0.2817188376, 0.6299787005]].map((row) => Math.cbrt(row[0] * r + row[1] * g + row[2] * b));
    const [L, A, B] = [0.2104542553 * l + 0.793617785 * m - 0.0040720468 * s, 1.9779984951 * l - 2.428592205 * m + 0.4505937099 * s, 0.0259040371 * l + 0.7827717662 * m - 0.808675766 * s];
    return [L, Math.hypot(A, B), Math.atan2(B, A)];
  }
  function mixed(L, C, h) {
    const A = C * Math.cos(h), B = C * Math.sin(h);
    const [l, m, s] = [L + 0.3963377774 * A + 0.2158037573 * B, L - 0.1055613458 * A - 0.0638541728 * B, L - 0.0894841775 * A - 1.291485548 * B].map((v) => v ** 3);
    return [4.0767416621 * l - 3.3077115913 * m + 0.2309699292 * s, -1.2684380046 * l + 2.6097574011 * m - 0.3413193965 * s, -0.0041960863 * l - 0.7034186147 * m + 1.707614701 * s];
  }
  /** Màu đậm quá mức màn hình hiện được thì nhạt dần đi, chứ không đổi sang sắc khác. */
  function hex(L, C, h) {
    let found = mixed(L, C, h);
    while (C > 0 && found.some((v) => v < -0.0005 || v > 1.0005)) found = mixed(L, (C = Math.max(0, C - 0.004)), h);
    return `#${found.map((v) => Math.round(curved(Math.min(1, Math.max(0, v))) * 255).toString(16).padStart(2, "0")).join("")}`;
  }

  const shine = (color) => { const [r, g, b] = light(color); return 0.2126 * r + 0.7152 * g + 0.0722 * b; };
  /** Độ tương phản theo WCAG, từ 1 tới 21. Chữ thường cần ít nhất 4,5. */
  const contrast = (a, b) => { const [low, high] = [shine(a), shine(b)].sort((x, y) => x - y); return (high + 0.05) / (low + 0.05); };

  /** Toàn bộ màu của trang từ màu nền và màu nút. */
  function palette(page, go) {
    const [L, C, h] = lch(page), dark = contrast(page, "#ffffff") > contrast(page, "#000000");
    // Nền xám thì mọi thứ cũng xám. Nền có màu thì chữ, viền và bầu trời cùng tông với nó.
    const strength = Math.min(1, C / 0.02), tone = (l, c, turn = 0) => hex(l, c * strength, h + turn);
    /** Đẩy độ sáng ra xa nền cho tới khi đọc được trên mọi nền ở against. Hết cỡ thì là trắng hoặc đen tuyền. */
    const firm = (l, c, against, least, away = dark ? 0.01 : -0.01) => {
      for (; l > 0 && l < 1; l += away) {
        const color = tone(l, c);
        if (against.every((back) => contrast(color, back) >= least)) return color;
      }
      return dark ? "#ffffff" : "#000000";
    };
    // Nền tối vừa thì thẻ phải tối hơn nền, nếu không chữ trắng trên thẻ sẽ khó đọc.
    const card = dark ? tone(L < 0.36 ? L + 0.07 : L - 0.08, Math.max(C, 0.02)) : hex(L + (1 - L) * 0.82, C * 0.25, h);
    const ink = firm(dark ? 0.94 : 0.28, dark ? 0.03 : 0.09, [page, card], 7), soft = firm(dark ? 0.78 : 0.47, 0.06, [page, card], 4.6);
    /** Nền của nhãn và lời nhắc: xa dần thẻ, nhưng dừng lại khi chữ trên đó sắp khó đọc. */
    const stain = (l, c, turn) => {
      while ((contrast(ink, tone(l, c, turn)) < 5.5 || contrast(soft, tone(l, c, turn)) < 4.5) && l > 0 && l < 1) l += dark ? -0.01 : 0.01;
      return tone(l, c, turn);
    };
    const [goL, goC, goH] = lch(go), base = lch(card)[0];
    let focus = go;
    for (let l = goL; [page, card].some((back) => contrast(focus, back) < 3) && l > 0 && l < 1; l += dark ? 0.01 : -0.01) focus = hex(l, goC, goH);
    const tag = stain(dark ? base + 0.13 : base - 0.075, 0.05), hint = stain(dark ? base + 0.09 : base - 0.045, 0.045, 0.9);
    const signals = Object.entries(SIGNALS).map(([name, [day, dusk, least]]) => {
      let color = dark ? dusk : day, [l, c, turn] = lch(color);
      while ([page, card, tag, hint].some((back) => contrast(color, back) < least) && l > 0 && l < 1) color = hex((l += dark ? 0.01 : -0.01), c, turn);
      return [name, color];
    });
    const night = tone(0.17, 0.05), dim = tone(0.24, 0.08);
    return {
      dark,
      ...Object.fromEntries(signals),
      ink, soft, page, card, go, focus,
      "on-go": contrast(go, "#ffffff") > contrast(go, "#000000") ? "#ffffff" : contrast(go, dim) >= 5 ? dim : "#000000",
      shadow: dark ? tone(Math.max(0, Math.min(L, base) - 0.12), 0.04) : ink,
      edge: dark ? tone(0.1, 0.03) : ink,
      tag, hint,
      outline: dim,
      ...(dark
        ? { "sky-1": tone(0.26, 0.08), "sky-2": tone(0.47, 0.12, 0.25), "air-1": tone(0.28, 0.08), "air-2": tone(0.42, 0.11, 0.25) }
        : { "sky-1": tone(0.77, 0.12), "sky-2": tone(0.95, 0.035), "air-1": tone(0.84, 0.08), "air-2": tone(0.96, 0.02) }),
      "night-1": night, "night-2": tone(0.27, 0.1), "night-3": tone(0.41, 0.12, 0.25),
    };
  }

  /** Lựa chọn đang lưu. Thứ gì lạ, do bản cũ hay do ai đó sửa tay, thì coi như chưa chọn. */
  function saved() {
    let found = null;
    try { found = JSON.parse(localStorage.getItem(KEY)); } catch { /* Trình duyệt cấm lưu, hoặc chữ lưu bị hỏng. */ }
    const { look, mode, page, go } = found ?? {};
    if (look === "own" && HEX.test(page) && HEX.test(go)) return { look, page, go };
    return { look: Object.hasOwn(LOOKS, look ?? "") ? look : "sky", mode: ["light", "dark"].includes(mode) ? mode : "auto" };
  }

  /** Hai màu gốc của một lựa chọn: nền và nút. */
  function colors({ look, mode, page, go }) {
    if (look === "own") return [page, go];
    const dark = mode === "dark" || (mode !== "light" && system.matches), [day, night, button] = LOOKS[look] ?? ["#eaf6ff", "#11173a", "#ffd23f"];
    return [dark ? night : day, button];
  }

  /** Hai màu để vẽ mẫu. Nền của các bộ đều gần trắng hoặc gần đen, nên mẫu dùng màu của bầu trời. */
  function sample(choice) {
    const [page, go] = colors(choice), found = palette(page, go);
    return [choice.look !== "sky" ? found["sky-1"] : found.dark ? "#3a3f8f" : "#5cbcff", go];
  }

  let applied = [];
  function apply(choice = saved()) {
    for (const name of applied) root.style.removeProperty(name);
    applied = [];
    const set = (name, value) => { root.style.setProperty(name, value); applied.push(name); };
    if (choice.look !== "sky") {
      const { dark, ...found } = palette(...colors(choice));
      for (const [name, value] of Object.entries(found)) set(`--${name}`, value);
      set("color-scheme", dark ? "dark" : "light");
    } else if (choice.mode !== "auto") set("color-scheme", choice.mode);
    dispatchEvent(new Event("theme"));
  }
  function save(choice) {
    try { localStorage.setItem(KEY, JSON.stringify(choice)); } catch { /* Không lưu được thì vẫn đổi màu cho lần này. */ }
    apply(choice);
  }
  /** Các cảnh 3D cần biết trời đang sáng hay tối. */
  const isDark = () => (root.style.colorScheme ? root.style.colorScheme === "dark" : system.matches);

  apply();
  system.addEventListener("change", () => apply());
  // Đổi màu ở một thẻ thì các thẻ khác đang mở đổi theo.
  addEventListener("storage", ({ key }) => { if (key === KEY) apply(); });
  return { LOOKS, palette, contrast, saved, colors, sample, save, isDark };
})();
