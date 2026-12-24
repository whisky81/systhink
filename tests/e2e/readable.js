() => {
  // Chữ nào có tương phản với nền phía sau nó thấp hơn mức WCAG 2.2 AA thì kể ra.
  const pen = document.createElement("canvas").getContext("2d", { willReadFrequently: true });
  pen.canvas.width = pen.canvas.height = 1;
  /** Trình duyệt viết màu theo nhiều kiểu, nên vẽ ra một điểm rồi đọc lại. */
  const rgba = (color) => {
    pen.clearRect(0, 0, 1, 1);
    pen.fillStyle = color;
    pen.fillRect(0, 0, 1, 1);
    const [r, g, b, a] = pen.getImageData(0, 0, 1, 1).data;
    return [r, g, b, a / 255];
  };
  const over = (top, under) => [0, 1, 2].map((i) => top[i] * top[3] + under[i] * (1 - top[3])).concat(1);
  const linear = (v) => (v / 255 <= 0.04045 ? v / 255 / 12.92 : ((v / 255 + 0.055) / 1.055) ** 2.4);
  const shine = ([r, g, b]) => 0.2126 * linear(r) + 0.7152 * linear(g) + 0.0722 * linear(b);
  const contrast = (a, b) => {
    const [low, high] = [shine(a), shine(b)].sort((x, y) => x - y);
    return (high + 0.05) / (low + 0.05);
  };
  /** Nền thật phía sau một chữ. Nền chuyển màu hay tranh vẽ thì không có một màu để so. */
  const behind = (el) => {
    const layers = [];
    for (let up = el; up; up = up.parentElement) {
      const style = getComputedStyle(up), color = rgba(style.backgroundColor);
      if (style.backgroundImage !== "none") return null;
      if (color[3]) layers.unshift(color);
      if (color[3] === 1) break;
    }
    return layers.reduce((under, top) => over(top, under), [255, 255, 255, 1]);
  };

  const wrong = new Set(), texts = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  while (texts.nextNode()) {
    const text = texts.currentNode, el = text.parentElement;
    if (!text.data.trim() || el.closest("svg, script, template, option, .motto, :disabled") || !el.checkVisibility({ opacityProperty: true, visibilityProperty: true })) continue;
    const back = behind(el), style = getComputedStyle(el), size = parseFloat(style.fontSize);
    if (!back) continue;
    const isLarge = size >= 24 || (size >= 18.66 && style.fontWeight >= 700), ratio = contrast(over(rgba(style.color), back), back);
    // Trình duyệt làm tròn màu tới 1/255, nên chừa một chút.
    if (ratio < (isLarge ? 3 : 4.5) - 0.02) wrong.add(`${ratio.toFixed(2)} ${[el.localName, ...el.classList].join(".")} “${text.data.trim().slice(0, 40)}”`);
  }
  return [...wrong];
}
