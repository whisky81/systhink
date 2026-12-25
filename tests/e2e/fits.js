async () => {
  // Soi trang như một người khó tính: chữ thò ra ngoài, bị cụt, bị bẻ giữa từ, hai thứ đè lên nhau, nút quá nhỏ
  // để bấm trúng. Phần đang gập cũng tính, vì người dùng sẽ mở nó ra.
  await document.fonts.ready;
  for (const folded of document.querySelectorAll("details")) folded.open = true;
  await new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done)));
  const found = new Set(), slack = 1, styles = new Map();
  // Hộp đang mở nằm trên cùng, và che phần trang phía sau là đúng ý. Nên chỉ soi trong hộp đó.
  const root = [...document.querySelectorAll("dialog[open], [popover]:popover-open")].at(-1) ?? document.body;
  // Tranh vẽ và cảnh 3D có bài kiểm riêng. Dòng báo mất mạng thì cố ý nổi lên trên trang, còn .unseen là chữ chỉ
  // dành cho trình đọc màn hình.
  const SKIP = "svg, .stars, .stage, .shared, .twin, .toast, .unseen, script, style, template, noscript, option, datalist, [popover]:not(:popover-open), dialog:not([open])";
  const PARTS = "button, .button, input, select, textarea, .card, .tag, .pill, .round, .hint, article, table, output";
  const PRESSED = "button, a.button, input:not([type=radio], [type=checkbox]), select, textarea";
  const hasSpaces = !["ja", "zh"].includes(document.documentElement.lang.slice(0, 2));

  const look = (el) => styles.get(el) ?? styles.set(el, getComputedStyle(el)).get(el);
  const short = (words) => words.trim().replace(/\s+/g, " ").slice(0, 60);
  const shown = (el) => !el.closest(SKIP) && el.type !== "hidden" && el.checkVisibility({ visibilityProperty: true });
  const called = (el) => [el.localName, ...el.classList].join(".");
  // Cùng một kiểu chữ mà mỗi máy vẽ rộng hẹp khác nhau vài phần trăm. Tính dư ra thì máy nào soi cũng ra một kết quả.
  const SPARE = 1.05;
  const widthOf = (words, font) => {
    const pen = document.createElement("canvas").getContext("2d");
    pen.font = font;
    return pen.measureText(words).width * SPARE;
  };
  const isFramed = (el) => {
    const style = look(el);
    return style.display !== "inline" && (parseFloat(style.borderLeftWidth) > 0 || !/^(transparent|rgba\(.*, 0\))$/.test(style.backgroundColor));
  };
  // Cắt bớt bằng dấu ba chấm là cố ý.
  const isCutOnPurpose = (el) => look(el).textOverflow === "ellipsis" || look(el).webkitLineClamp !== "none";

  /** Phần nhìn thấy được của một ô, sau khi mọi khung cha đã che bớt. */
  function visible(el, { left, right, top, bottom }, from) {
    for (let up = from; up && up !== document.documentElement; up = up.parentElement) {
      const style = look(up);
      if (style.display === "inline") continue;
      if (style.overflowX !== "visible") {
        // Khung cuộn được thì phần bên phải vẫn kéo tới được, còn phần lọt ra bên trái thì mất hẳn.
        const frame = up.getBoundingClientRect(), hides = ["hidden", "clip"].includes(style.overflowX);
        const lost = Math.max(up.scrollLeft ? 0 : frame.left - left, hides ? right - frame.right : 0);
        if (lost > slack && !isCutOnPurpose(up)) found.add(`cụt ${Math.round(lost)} pixel trong ${called(up)}: ${short(el.textContent)}`);
        [left, right] = [Math.max(left, frame.left), Math.min(right, frame.right)];
        [top, bottom] = [Math.max(top, frame.top), Math.min(bottom, frame.bottom)];
      }
      if (style.position === "fixed") break;
    }
    return { left, right, top, bottom, width: right - left, height: bottom - top };
  }

  const extra = document.documentElement.scrollWidth - innerWidth;
  if (extra > 0) found.add(`trang rộng thừa ${extra} pixel`);

  // Từng dòng chữ, đo đúng chỗ nó hiện ra.
  const items = [], range = document.createRange();
  const texts = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
  while (texts.nextNode()) {
    const text = texts.currentNode, el = text.parentElement;
    if (!text.data.trim() || !shown(el)) continue;
    range.selectNodeContents(text);
    for (const line of [...range.getClientRects()].filter((box) => box.width > 0.5)) {
      const box = visible(el, line, el);
      if (box.width > 1 && box.height > 3) items.push({ el, box, words: short(text.data), isText: true });
    }
    for (const word of hasSpaces ? text.data.matchAll(/[\p{L}\p{N}]{2,}/gu) : []) {
      // Ngay sau dấu nối mềm thì xuống dòng ở đó là đúng ý người dịch.
      if (text.data[word.index - 1] === "\u00AD") continue;
      range.setStart(text, word.index);
      range.setEnd(text, word.index + word[0].length);
      const lines = new Set([...range.getClientRects()].filter((box) => box.width > 0.5).map((box) => Math.round(box.top)));
      if (lines.size > 1) found.add(`từ “${word[0]}” bị bẻ đôi trong ${called(el)}`);
    }
  }

  for (const el of [...root.querySelectorAll(PARTS)].filter(shown)) {
    const whole = el.getBoundingClientRect(), box = visible(el, whole, el.parentElement), style = look(el);
    const room = el.clientWidth - parseFloat(style.paddingLeft) - parseFloat(style.paddingRight);
    if (box.width > 1 && box.height > 1) items.push({ el, box, words: short(el.textContent || el.placeholder || el.name || "") });
    // 24 là cỡ nhỏ nhất mà WCAG 2.2 cho phép.
    if (el.matches(PRESSED) && Math.min(whole.width, whole.height) < 24) found.add(`nhỏ quá, khó bấm trúng: ${called(el)} ${short(el.textContent)}`);
    if (el.matches("input") && el.placeholder && !el.value && widthOf(el.placeholder, getComputedStyle(el, "::placeholder").font) > room) found.add(`gợi ý trong ô bị cụt: ${el.placeholder}`);
    // Mũi tên của ô chọn chiếm 16 pixel.
    if (el.matches("select") && !isCutOnPurpose(el) && widthOf(el.selectedOptions[0]?.textContent ?? "", style.font) > room - 16) found.add(`chữ trong ô chọn bị cụt: ${el.selectedOptions[0].textContent}`);
  }

  // Chữ trong hình co theo hình, nên cỡ ghi trong CSS chưa phải cỡ nhìn thấy. 11 là cỡ nhỏ nhất Apple khuyên dùng. Trên
  // máy hẹp hơn 390 thì hình nhỏ đi nữa, và người dùng phóng to được.
  const all = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
  while (innerWidth >= 390 && all.nextNode()) {
    const el = all.currentNode.parentElement, words = short(all.currentNode.data);
    if (!words || el.closest(".unseen, script, style, template, noscript, option, datalist") || !el.checkVisibility({ visibilityProperty: true })) continue;
    if (el.closest("text")) visible(el, el.getBoundingClientRect(), el.parentElement);
    const drawing = el.closest("foreignObject") ?? (el.closest("svg") && el);
    const size = parseFloat(look(el).fontSize) * (drawing ? drawing.getScreenCTM().a : 1);
    if (size < 11) found.add(`chữ nhỏ quá, ${size.toFixed(1)} pixel: ${words}`);
  }

  for (const { el, box, words, isText } of items) {
    if (box.left < -slack || box.right > innerWidth + slack) found.add(`ngoài màn hình: ${words}`);
    for (let up = isText ? el : el.parentElement; up && up !== document.body; up = up.parentElement) {
      const style = look(up), frame = up.getBoundingClientRect(), floats = ["absolute", "fixed"].includes(style.position);
      if (style.overflowX !== "visible") break;
      if (isFramed(up)) {
        const across = Math.max(frame.left - box.left, box.right - frame.right), down = Math.max(frame.top - box.top, box.bottom - frame.bottom);
        // Khung của dòng chữ cao hơn nét chữ vài pixel.
        if (across > slack || (!floats && down > (isText ? 6 : slack))) found.add(`thò ra khỏi ${called(up)}: ${words}`);
        break;
      }
      if (floats) break;
    }
  }

  // Trên điện thoại, thanh mục nằm đè lên mép dưới là đúng ý. Nhưng cuộn hết trang thì không chữ nào còn khuất sau nó.
  const bar = root.querySelector(".tabs"), pinned = bar && look(bar).position === "fixed";
  if (pinned) {
    const end = Math.max(...items.filter(({ el }) => !bar.contains(el)).map(({ box }) => box.bottom + scrollY));
    if (end > document.documentElement.scrollHeight - bar.offsetHeight + slack) found.add("thanh dưới che mất cuối trang");
  }

  // Danh sách gợi ý khi gõ [[ nổi lên trên chữ bên dưới nó là đúng ý. Nút Lưu luôn dính ở mép dưới cũng vậy, và cuộn
  // tới cuối ô viết thì nó về đúng chỗ của nó.
  const flat = items.filter(({ el, isText }) => (isText || el.matches(PRESSED)) && !el.closest(".names, .bar") && !(pinned && bar.contains(el))).sort((a, b) => a.box.top - b.box.top);
  flat.forEach((one, place) => {
    for (let next = place + 1; next < flat.length && flat[next].box.top < one.box.bottom; next += 1) {
      const other = flat[next];
      if (one.el.contains(other.el) || other.el.contains(one.el)) continue;
      const across = Math.min(one.box.right, other.box.right) - Math.max(one.box.left, other.box.left);
      const down = Math.min(one.box.bottom, other.box.bottom) - other.box.top;
      if (across > 2 && down > Math.min(one.box.height, other.box.height) * 0.3) found.add(`đè lên nhau: ${one.words} | ${other.words}`);
    }
  });
  return [...found];
}
