() => {
  const found = [], slack = 1.5;
  document.querySelectorAll(".fig svg").forEach((svg) => {
    const frame = svg.getBoundingClientRect();
    const shown = [...svg.querySelectorAll("text")]
      .filter((item) => item.textContent.trim() && getComputedStyle(item).visibility !== "hidden")
      .map((item) => ({ words: item.textContent, box: item.getBoundingClientRect() }));
    shown.forEach(({ words, box }, i) => {
      if (box.left < frame.left - slack || box.right > frame.right + slack
        || box.top < frame.top - slack || box.bottom > frame.bottom + slack) found.push(`tràn: ${words}`);
      for (const other of shown.slice(i + 1)) {
        // Khung chữ cao hơn nét chữ, nên hai dòng sát nhau chạm khung một chút là bình thường.
        const across = Math.min(box.right, other.box.right) - Math.max(box.left, other.box.left);
        const down = Math.min(box.bottom, other.box.bottom) - Math.max(box.top, other.box.top);
        if (across > slack && down > 4) found.push(`đè: ${words} | ${other.words}`);
      }
    });
  });
  return found;
}
