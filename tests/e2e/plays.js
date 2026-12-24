async () => {
  // Đẩy mọi thanh tới hai đầu và bấm mọi nút, sau mỗi lần thì tìm chữ bị tràn. Chạy ngay trong
  // trang, vì gọi từng bước từ Python cho đủ các ngôn ngữ thì mất nhiều phút.
  const look = SPILLS, found = [], frame = () => new Promise(requestAnimationFrame);
  const toy = document.querySelector("lesson-toy");
  while (!toy.querySelector("output")?.textContent) await frame();
  const check = async (after) => {
    await frame();
    found.push(...look().map((wrong) => `${after}: ${wrong}`));
  };
  for (const slider of toy.querySelectorAll("input")) {
    for (const end of ["max", "min"]) {
      slider.value = slider[end];
      slider.dispatchEvent(new Event("input", { bubbles: true }));
      await check(end);
    }
  }
  for (const button of toy.querySelectorAll("button")) {
    if (button.disabled) continue;
    button.click();
    await check("bấm nút");
  }
  return found;
}
