// Hình trong bài học kéo thử được. Tắt JavaScript thì hình tĩnh vẫn nói đủ ý, chỉ là không kéo được.
import { machine } from "./keep.js";
import { number, t } from "./words.js";

const calm = matchMedia("(prefers-reduced-motion: reduce)");
const clamp = (value, low, high) => Math.min(high, Math.max(low, value));
/** Số lẻ thì có một chữ số sau dấu phẩy, số tròn thì không. */
const short = (value) => number(value, value % 1 ? 1 : 0);
/** Chuỗi điểm của một đường cong, để đặt vào thuộc tính points. */
const curve = (f, from, to, count = 60) => Array.from({ length: count + 1 }, (_, i) => {
  const x = from + ((to - from) * i) / count;
  return `${x.toFixed(1)},${f(x).toFixed(1)}`;
}).join(" ");

const TOYS = {
  iceberg({ set, slider, say }) {
    const water = slider(t("Rút nước xuống"), 78, 250, 1, 147, () => "");
    return () => {
      set("cover", { y: water(), height: 250 - water() });
      say(water() < 145 ? t("Bạn đang chỉ thấy sự kiện: hết tiền lần này.")
        : water() < 212 ? t("Lộ ra khuôn mẫu: tháng nào cũng hết.")
          : t("Thấy tận gốc: chỉ có một tài khoản, tiền vào là tiêu."));
    };
  },

  pull({ all, button, say }) {
    const grains = all("grain"), parts = all("part"), arrows = all("arrow");
    const reset = () => {
      [...grains, ...parts, ...arrows].forEach((item) => item.classList.remove("gone"));
      say(t("Rút thử một phần ở mỗi bên."));
    };
    button(t("Bốc một hạt cát"), () => {
      const next = grains.findLast((grain) => !grain.classList.contains("gone"));
      next?.classList.add("gone");
      say(next ? t("Mất một hạt. Phần còn lại vẫn là một đống cát.") : t("Hết cát. Từng hạt không cần nhau."));
    });
    button(t("Rút một phần của hệ thống"), () => {
      reset();
      parts[1].classList.add("gone");
      const cut = arrows.filter((arrow) => /b/.test(arrow.dataset.ends));
      cut.forEach((arrow) => arrow.classList.add("gone"));
      say(t("Mất một phần nhưng đứt {n} kết nối. Cả hệ thống phải chạy khác đi.", { n: cut.length }));
    });
    button(t("Đặt lại"), reset);
    return reset;
  },

  tub({ part, set, slider, say, loop }) {
    const inflow = slider(t("Vòi vào"), 0, 10, 1, 6), outflow = slider(t("Lỗ thoát"), 0, 10, 1, 4);
    let level = 0.5;
    const TOP = 94, BOTTOM = 189;
    const draw = () => {
      const y = BOTTOM - level * (BOTTOM - TOP);
      const round = Math.min(18, BOTTOM - y);
      part("water").setAttribute("d", `M71 ${y}V${BOTTOM - round}Q71 ${BOTTOM} ${71 + round} ${BOTTOM}H${289 - round}Q289 ${BOTTOM} 289 ${BOTTOM - round}V${y}z`);
      set("in", { d: `M114 54V${Math.max(y, 60)}`, "stroke-width": inflow() * 1.4, visibility: inflow() ? "visible" : "hidden" });
      // Nước cạn thì nhãn nổi lên trên mặt nước, vì không còn chỗ bên trong.
      const deep = BOTTOM - y > 46;
      set("label", { class: deep ? "wet" : "", transform: `translate(0 ${deep ? y - 120 : y - 182})` });
      const running = outflow() && level > 0.005;
      set("out", { "stroke-width": outflow() * 1.4, visibility: running ? "visible" : "hidden" });
      const change = inflow() - outflow();
      say(level >= 1 && change > 0 ? t("Bồn đầy tràn. Vòi vẫn mở thì phần thêm vào chảy ra ngoài.")
        : level <= 0 && change <= 0 ? t("Bồn cạn. Vào bao nhiêu thoát hết bấy nhiêu.")
          : change > 0 ? t("Nước đang dâng: vào {in}, ra {out}.", { in: inflow(), out: outflow() })
            : change < 0 ? t("Nước đang cạn: vào {in}, ra {out}.", { in: inflow(), out: outflow() })
              : t("Nước đứng yên, dù cả hai vẫn đang chảy."));
    };
    loop((seconds) => {
      level = clamp(level + (inflow() - outflow()) * 0.014 * seconds, 0, 1);
      draw();
    });
    // Máy giảm chuyển động thì mỗi lần chỉnh là nhảy tới mức nước của ít lâu sau.
    return () => {
      if (calm.matches) level = clamp(level + (inflow() - outflow()) * 0.06, 0, 1);
      draw();
    };
  },

  interest({ part, set, slider, say }) {
    const rate = slider(t("Lãi mỗi năm"), 0, 12, 1, 10, (value) => `${value}%`);
    const y = (money) => 170 - money / 2;
    return () => {
      const grow = (year) => 10 * (1 + rate() / 100) ** year;
      set("curve", { points: curve((x) => y(grow(((x - 44) * 30) / 246)), 44, 290) });
      set("tip", { cy: y(grow(30)) });
      // Không lên quá 34, vì phía trên là dòng chú thích màu.
      set("total", { y: Math.max(34, Math.min(y(grow(30)), rate() < 6 ? y(40) - 18 : 170)) });
      part("total").textContent = number(grow(30));
      const values = { rate: rate(), end: number(grow(30)), early: number(grow(10)) };
      say(rate() < 5 ? t("Lãi {rate}%: sau 30 năm được {end} triệu. Cộng đều 1 triệu mỗi năm được 40 triệu.", values)
        : t("Lãi {rate}%: sau 30 năm được {end} triệu, trong khi 10 năm đầu mới tới {early}.", values));
    };
  },

  thermostat({ set, slider, button, say, redraw }) {
    const wanted = slider(t("Mức đặt"), 18, 22, 1, 20, (value) => `${value}°`);
    let open = false;
    const window_ = button(t("Mở cửa sổ một lúc"), () => {
      open = !open;
      window_.textContent = open ? t("Đóng cửa sổ lại") : t("Mở cửa sổ một lúc");
      redraw();
    });
    const y = (degrees) => 100 - (degrees - 20) * 12;
    return () => {
      const wave = (x) => {
        const since = open ? Math.max(0, x - 150) : 0;
        const cold = 8 * (1 - Math.exp(-since / 10)) * Math.exp(-since / 40);
        return y(wanted() + 3.5 * Math.sin(((x - 48) * Math.PI) / 70) - cold);
      };
      set("curve", { points: curve(wave, 48, 328, 110) });
      set("goal", { d: `M48 ${y(wanted())}H336` });
      set("degrees", { y: y(wanted()) }).textContent = `${wanted()}°`;
      set("labels", { transform: `translate(0 ${y(wanted()) - 100})`, visibility: open ? "hidden" : "visible" });
      say(open ? t("Gió lùa làm phòng lạnh hẳn đi, rồi nó tự về {degrees}°. Đẩy ra bao nhiêu cũng bị kéo lại.", { degrees: wanted() })
        : t("Đổi mức đặt thì cả phòng dời theo và ở lại: giờ là {degrees}°.", { degrees: wanted() }));
    };
  },

  shower({ set, slider, say, loop }) {
    const DELAY = 3.5, SPAN = 18, GOAL = 38;
    const tap = slider(t("Vòi nước nóng"), 15, 60, 1, 15, () => "", () => { started ||= true; });
    let started = false, clock = 0, water = 15, good = 0;
    const history = [];
    const y = (degrees) => 158 - (degrees - 15) * 2.7;
    const line = (pick) => history.map((h) => `${(336 - ((clock - h.at) * 292) / SPAN).toFixed(1)},${y(pick(h)).toFixed(1)}`).join(" ");
    loop((seconds) => {
      if (!started) return;
      clock += seconds;
      const past = history.findLast((h) => h.at <= clock - DELAY)?.tap ?? 15;
      water += (past - water) * Math.min(1, seconds * 2.2);
      history.push({ at: clock, tap: tap(), water });
      while (history[0].at < clock - SPAN - DELAY) history.shift();
      const seen = history.filter((h) => h.at >= clock - SPAN);
      history.splice(0, history.length - Math.max(seen.length, Math.ceil(DELAY / Math.max(seconds, 0.008)) + 2));
      set("still", { visibility: "hidden" });
      set("live", { visibility: "visible" });
      set("tapped", { points: line((h) => h.tap) });
      set("warm", { points: line((h) => h.water) });
      good = Math.abs(water - GOAL) <= 2.5 && Math.abs(tap() - GOAL) <= 2.5 ? good + seconds : 0;
      say(good > 3 ? t("Vừa rồi! Bạn đã chờ đủ lâu trước khi vặn tiếp.")
        : water > 42 ? t("Nóng quá! Lần vặn trước giờ mới tới nơi.")
          : water < 34 && tap() > 42 ? t("Vẫn lạnh nên muốn vặn thêm? Nước nóng đang trên đường tới.")
            : water < 34 ? t("Nước còn lạnh. Đích là 38 độ.") : t("Gần được rồi, giữ yên một lúc."));
    });
    return () => { if (!started) say(t("Vặn vòi để nước đạt 38 độ. Cẩn thận, nước tới chậm hơn tay bạn.")); };
  },

  limit({ set, slider, say }) {
    const effort = slider(t("Cố gắng"), 1, 3, 0.5, 1, (value) => `×${short(value)}`);
    const room = slider(t("Giới hạn"), 1, 2, 0.25, 1, (value) => `×${number(value, value % 1 ? 2 : 0)}`);
    return () => {
      const top = 156 - 58 * room();
      set("still", { visibility: "hidden" });
      set("goal", { d: `M44 ${top - 4}H336` });
      set("ceiling", { y: top - 18 });
      set("curve", { points: curve((x) => 156 - (156 - top) / (1 + Math.exp(-((x - 44) * effort() - 70 - 36 * room()) / 22)), 44, 336) });
      say(effort() === 1 && room() === 1 ? t("Kéo thử từng thanh, xem thanh nào làm đường đi cao hơn.")
        : room() === 1 ? t("Cố hơn thì chạm trần sớm hơn. Trần vẫn ở đúng chỗ đó.")
          : effort() === 1 ? t("Nới giới hạn thì đi cao hơn hẳn, dù không cố thêm.")
            : t("Nới giới hạn trước, rồi sức bỏ thêm mới có chỗ để tới."));
    };
  },

  kitchen({ all, set, button, say, redraw }) {
    const names = [t("Sơ chế"), t("Ướp"), t("Nướng"), t("Bày món"), t("Bưng ra")];
    let power = [40, 40, 15, 40, 40], left = 5;
    const buttons = names.map((name, i) => button(`${name} +10`, () => { power[i] += 10; left -= 1; redraw(); }));
    button(t("Làm lại"), () => { power = [40, 40, 15, 40, 40]; left = 5; redraw(); });
    return () => {
      const least = Math.min(...power);
      power.forEach((value, i) => {
        const bar = all("bar")[i], number = all("number")[i];
        bar.setAttribute("y", 160 - value * 2);
        bar.setAttribute("height", value * 2);
        bar.setAttribute("class", `o ${value === least ? "f-hot" : "f-tag"}`);
        number.setAttribute("y", 148 - value * 2);
        number.textContent = value;
        buttons[i].disabled = !left || value >= 60;
      });
      set("line", { d: `M14 ${160 - least * 2}H346` });
      set("total", {}).textContent = t("Cả bếp: {n} suất một giờ", { n: least });
      say(left === 5 ? t("Bạn có 5 lần nâng cấp. Làm sao để bếp ra nhiều suất nhất?")
        : left ? t("Cả bếp ra {meals} suất. Còn {n} lần nâng cấp.", { meals: least, n: left })
          : least >= 40 ? t("40 suất, nhiều nhất có thể. Nướng chỉ cần 3 lần, 2 lần còn lại đặt đâu cũng không thêm được suất nào.")
            : t("Hết lượt mà bếp mới ra {meals} suất. Thử lại, và chỉ nhìn cột thấp nhất.", { meals: least }));
    };
  },

  lever({ set, slider, say }) {
    const place = slider(t("Dời điểm tựa"), 90, 280, 2, 150, () => "");
    return () => {
      const x = place(), lift = (10 * (x - 36)) / (324 - x), up = lift >= 25;
      const slope = up ? -0.22 : 0.16, on = (at) => 100 + slope * (at - x);
      set("pivot", { d: `M${x} 102L${x - 24} 176H${x + 24}z` });
      set("pivotname", { x });
      set("plank", { d: `M36 ${on(36)}L324 ${on(324)}` });
      set("load", { y: on(297) - 55, transform: `rotate(${(Math.atan(slope) * 180) / Math.PI} 297 ${on(297)})` });
      set("push", { d: `M58 ${on(58) - 46}V${on(58) - 10}` });
      set("pushname", { y: on(58) - 58 });
      set("loadname", { y: on(297) - 69 });
      say(up ? t("Đẩy 10 ký nâng được {lift} ký. Sức không đổi, chỉ đổi chỗ đặt điểm tựa.", { lift: number(lift) })
        : t("Đẩy 10 ký chỉ nâng được {lift} ký, chưa nhấc nổi khối 25 ký.", { lift: number(lift) }));
    };
  },

  goal({ set, slider, say }) {
    const goal = slider(t("Mục tiêu"), 1, 10, 1, 6, (value) => t("cỡ {size}", { size: value }));
    const days = slider(t("Làm mỗi tuần"), 0, 7, 1, 3, (value) => t("{n} ngày", { n: value }));
    let before = goal();
    return () => {
      const end = 146 - days() * 13.4, line = 140 - goal() * 10;
      set("goal", { d: `M44 ${line}H336` });
      set("goalname", { y: line - 14 });
      set("curve", { d: `M44 152Q180 ${(152 * 2 + end) / 3} 332 ${end}` });
      set("tip", { cy: end });
      set("curvename", { visibility: "hidden" });
      say(goal() !== before ? t("Mục tiêu cỡ {size}. Đường kết quả không nhúc nhích.", { size: goal() })
        : days() ? t("Làm {n} ngày mỗi tuần thì một năm được {times} lần. Chỉ thanh này kéo được đường đi lên.", { n: days(), times: days() * 52 })
          : t("Không làm ngày nào thì mục tiêu to cỡ nào cũng vậy."));
      before = goal();
    };
  },

  steps({ all, set, slider, say }) {
    const count = slider(t("Số bước phải đi"), 1, 6, 1, 6);
    return () => {
      const done = Math.round(10 * 0.8 ** count());
      all("step").forEach((step, i) => step.classList.toggle("gone", i >= count()));
      all("evening").forEach((dot, i) => dot.setAttribute("class", `o ${i < done ? "f-go" : "f-none"}`));
      set("evenings", { visibility: "visible" });
      set("stepname", {}).textContent = t("{n} bước", { n: count() });
      set("fate", { class: `o ${done > 5 ? "f-hint" : "f-hot"}` });
      set("fatename", {}).textContent = done > 5 ? t("Làm xong") : t("Bỏ qua");
      say(t("{n} bước: khoảng {done} trong 10 buổi tối làm được. Giả định mỗi bước có 2 trong 10 lần bỏ dở.", { n: count(), done }));
    };
  },

  card({ all, slider, say }) {
    const rate = slider(t("Lãi thẻ mỗi tháng"), 0, 5, 1, 3, (value) => `${value}%`);
    const stop = slider(t("Hết hụt từ tháng"), 2, 7, 1, 7, (value) => (value === 7 ? t("chưa") : value));
    return () => {
      const owed = [];
      for (let month = 1; month <= 6; month++) owed.push((month < stop() ? 1 : 0) + (1 + rate() / 100) * (owed.at(-1) ?? 0));
      owed.forEach((value, i) => {
        const height = value * 19;
        all("bar")[i].setAttribute("y", 160 - height);
        all("bar")[i].setAttribute("height", height);
        all("number")[i].setAttribute("y", 148 - height);
        all("number")[i].textContent = number(value, 1);
      });
      const values = { month: stop(), rate: rate(), owed: number(owed[5], 1) };
      say(stop() < 7 ? t("Hết hụt từ tháng {month}: nợ ngừng phình, nhưng {owed} triệu vẫn còn đó.", values)
        : rate() === 0 ? t("Lãi 0% mà tháng 6 vẫn thiếu 6 triệu. Thủ phạm chính là khoản hụt lặp lại, lãi chỉ làm nó nhanh hơn.")
          : t("Lãi {rate}%: tháng 6 thiếu {owed} triệu, dù mỗi tháng chỉ hụt 1 triệu.", values));
    };
  },

  slack({ set, slider, say }) {
    const full = slider(t("Lịch đã kín"), 40, 100, 5, 55, (value) => `${value}%`);
    return () => {
      const height = (105 * full()) / 100, over = full() + 25 - 100;
      set("work", { y: 169 - height, height });
      set("surprise", { transform: `translate(0 ${57 - height})` });
      set("arrow", { d: `M270 8V${Math.max(20, 133 - height)}` });
      set("spill", { visibility: over > 0 ? "visible" : "hidden" });
      const values = { full: full(), over, free: 100 - full() };
      set("name", {}).textContent = t("Kín {full}%", values);
      say(over > 0 ? t("Kín {full}% rồi, chuyện bất ngờ cần 25%: tràn ra {over}%.", values) : t("Còn trống {free}%. Chuyện bất ngờ cần 25%, vẫn chứa được.", values));
    };
  },

  tom({ set, slider, say }) {
    const kept = slider(t("Tự chuyển đi ngày nhận lương"), 0, 600, 50, 0, (value) => t("{amount} đô", { amount: number(value) }));
    const y = (money) => 160 - ((money - 2800) * 130) / 1000;
    return () => {
      const most = 3600 - kept();
      set("curve", { points: curve((x) => {
        const month = ((x - 52) * 18) / 284;
        return y(month < 3 ? 3000 : most - (most - 3000) * Math.exp(-(month - 3) / 3));
      }, 52, 336, 72) });
      set("spend", { y: y(3000 + (most - 3000) * 0.63) + 24 });
      say(kept() ? t("Mỗi tháng {amount} đô đi trước. Một năm sau Tom có {saved} đô, và chi tiêu tự dừng ở {most}.", { amount: number(kept()), saved: number(kept() * 12), most: number(most) })
        : t("Không chuyển đi đồng nào: chi tiêu bò lên cho tới khi bằng thu nhập. Để dành được 0 đô."));
    };
  },

  anna({ all, set, slider, say }) {
    const days = (value) => t("{n} ngày", { n: value });
    const design = slider(t("Thiết kế"), 0.5, 2, 0.5, 1, days);
    const wait = slider(t("Chờ khách duyệt"), 1, 7, 1, 7, days);
    return () => {
      const spans = [1, design(), wait(), 1];
      let start = 0;
      spans.forEach((value, i) => {
        const x = 120 + start * 19, width = value * 19, inside = width > 55, last = i === 3;
        all("bar")[i].setAttribute("x", x);
        all("bar")[i].setAttribute("width", width);
        const label = all("days")[i];
        label.textContent = days(value);
        // Khâu cuối nằm sát mép phải, nên chữ của nó đứng bên trái.
        label.setAttribute("class", inside ? "" : last ? "r s" : "l s");
        label.setAttribute("x", inside ? x + width / 2 : last ? x - 6 : x + width + 6);
        start += value;
      });
      set("end", { x: 120 + start * 19 }).textContent = t("ngày {day}", { day: short(start) });
      const cut = 7 - wait();
      say(`${t("Một dự án mất {days} ngày.", { days: short(start) })} ${
        cut ? t("Rút khâu chờ {n} ngày là bớt đúng {n} ngày.", { n: cut }) : design() < 1 ? t("Thiết kế nhanh gấp đôi mà chỉ bớt được nửa ngày.") : t("Thử rút từng khâu xem khâu nào đáng công.")}`);
    };
  },

  trace({ svg, all, button, say }) {
    const arrows = all("arrow"), names = { luong: t("Lương"), them: t("Làm thêm"), nha: t("Tiền nhà"), an: t("Ăn ngoài"), no: t("Nợ thẻ"), tiet: t("Tiền tiết kiệm") };
    const show = (from) => {
      const mine = arrows.filter((arrow) => arrow.dataset.from === from);
      arrows.forEach((arrow) => arrow.classList.toggle("dim", from !== null && !mine.includes(arrow)));
      buttons.forEach(([id, item]) => item.setAttribute("aria-pressed", id === from));
      say(from === null ? t("Chọn một mục để xem nó tác động tới đâu.")
        : `${t("{name} tác động tới {n} mục: {list}.", { name: names[from], n: mine.length, list: mine.map((a) => names[a.dataset.to]).join(", ") })} ${mine.length > 1 ? t("Nhiều mũi tên đi ra nhất, nên đáng thử trước.") : ""}`);
    };
    const buttons = Object.entries(names).map(([id, name]) => [id, button(name, () => show(id))]);
    svg.addEventListener("click", ({ target }) => { if (target.closest("[data-item]")) show(target.closest("[data-item]").dataset.item); });
    return () => show(null);
  },

  stairs({ all, button, say }) {
    const levels = [
      [t("Lượng"), t("Tối nay cố ngủ sớm hơn 30 phút. Mai mệt là quên.")],
      [t("Thói quen"), t("22 giờ tắm rồi đọc vài trang sách, tối nào cũng vậy.")],
      [t("Quy tắc"), t("Điện thoại không vào phòng ngủ. Khỏi phải tranh luận mỗi tối.")],
      [t("Mục đích"), t("Ngủ là việc đầu tiên của ngày mai, không phải phần còn thừa của hôm nay.")],
    ];
    const show = (chosen) => {
      all("stair").forEach((stair, i) => stair.classList.toggle("dim", chosen >= 0 && i !== chosen));
      buttons.forEach((item, i) => item.setAttribute("aria-pressed", i === chosen));
      say(chosen < 0 ? t("Vấn đề: đêm nào cũng ngủ muộn. Chọn một bậc để xem cách sửa ở bậc đó.") : levels[chosen][1]);
    };
    const buttons = levels.map(([name], i) => button(name, () => show(i)));
    all("stair").forEach((stair, i) => stair.addEventListener("click", () => show(i)));
    return () => show(-1);
  },
};

customElements.define("lesson-toy", class extends HTMLElement {
  connectedCallback() {
    const svg = this.querySelector("svg"), panel = document.createElement("div"), said = document.createElement("output");
    panel.className = "toy";
    const part = (name) => svg.querySelector(`[data-p="${name}"]`);
    const all = (name) => [...svg.querySelectorAll(`[data-p="${name}"]`)];
    let draw = () => {};
    const redraw = () => draw();
    draw = TOYS[this.dataset.toy]({
      svg, part, all, redraw,
      set(name, values) {
        const element = part(name);
        for (const [key, value] of Object.entries(values)) {
          // Bề dày nét do CSS đặt, mà CSS thắng thuộc tính, nên phải đổi qua style.
          if (key === "stroke-width") element.style.strokeWidth = value;
          else element.setAttribute(key, value);
        }
        return element;
      },
      // Trình đọc màn hình đọc lại mỗi khi chữ đổi, nên không ghi lại cùng một câu.
      say(sentence) { if (said.textContent !== sentence) said.textContent = sentence; },
      slider(name, min, max, step, value, show = String, touched = () => {}) {
        const label = document.createElement("label"), input = document.createElement("input"), shown = document.createElement("strong");
        Object.assign(input, { type: "range", min, max, step, value });
        input.setAttribute("aria-label", name);
        const update = () => {
          shown.textContent = show(Number(input.value));
          // Thanh trượt không ghi số thì người nghe trang vẫn cần biết nó đang ở đâu.
          input.ariaValueText = shown.textContent || `${number((100 * (input.value - min)) / (max - min))}%`;
        };
        input.addEventListener("input", () => { touched(); update(); redraw(); });
        update();
        label.append(name, shown, input);
        panel.append(label);
        return () => Number(input.value);
      },
      button(name, act) {
        const element = document.createElement("button");
        Object.assign(element, { type: "button", className: "quiet", textContent: name });
        element.addEventListener("click", act);
        panel.append(element);
        return element;
      },
      /** Chạy đều theo thời gian, và chỉ khi hình đang nằm trên màn hình. */
      loop: (step) => { this.step = step; },
    });
    svg.after(panel);
    panel.after(said);
    draw();
    if (this.step && !(calm.matches && this.dataset.toy === "tub")) this.run();
  }

  run() {
    let request = 0, last = 0;
    const tick = (now) => {
      this.step(Math.min((now - last) / 1000, 0.1));
      last = now;
      request = requestAnimationFrame(tick);
    };
    this.watch = new IntersectionObserver(([entry]) => {
      cancelAnimationFrame(request);
      if (entry.isIntersecting) request = requestAnimationFrame((now) => { last = now; tick(now); });
    });
    this.watch.observe(this);
    this.halt = () => { this.watch.disconnect(); cancelAnimationFrame(request); };
  }

  disconnectedCallback() {
    this.halt?.();
  }
});

// Bài đã đọc chỉ ghi trong trình duyệt này, máy chủ không biết.
const READ = "systhink-read";
const finished = () => new Set(machine.get(READ).split(",").filter(Boolean));

customElements.define("lesson-end", class extends HTMLElement {
  connectedCallback() {
    this.watch = new IntersectionObserver(([entry]) => {
      if (entry.isIntersecting) machine.set(READ, [...finished().add(this.dataset.lesson)].join(","));
    });
    this.watch.observe(this);
  }

  disconnectedCallback() {
    this.watch.disconnect();
  }
});

customElements.define("lesson-trail", class extends HTMLElement {
  connectedCallback() {
    for (const number of finished()) this.querySelector(`[data-lesson="${CSS.escape(number)}"]`)?.classList.add("read");
  }
});
