async () => {
  // Trang có vừa màn hình không: không phần nào thò ra ngoài, không nút hay tiêu đề nào cụt chữ.
  // Phần đang gập cũng tính, vì người dùng sẽ mở nó ra.
  await document.fonts.ready;
  for (const folded of document.querySelectorAll("details")) folded.open = true;
  const found = [], extra = document.documentElement.scrollWidth - innerWidth;
  if (extra > 0) found.push(`trang rộng thừa ${extra} pixel`);
  for (const item of document.querySelectorAll("a, button, label, h1, h2, h3, p, summary")) {
    const box = item.getBoundingClientRect(), inside = getComputedStyle(item).display !== "inline";
    if (!box.width || item.closest("svg, .stars, [popover], dialog:not([open])")) continue;
    if (box.left < -1 || box.right > innerWidth + 1 || (inside && item.scrollWidth > item.clientWidth + 1)) {
      found.push(`cụt: ${item.textContent.trim().replace(/\s+/g, " ").slice(0, 60)}`);
    }
  }
  return found;
}
