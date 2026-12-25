// Bầu trời ghi chú. Mỗi ghi chú là một ngôi sao, hai ghi chú nhắc tới nhau thì nối bằng một tia sáng.
// Khác hẳn bản đồ hệ thống: tia sáng chỉ nói "có nhắc tới", không nói cái này làm cái kia tăng hay giảm.
// Vẽ bằng canvas 2D với phép chiếu tự tính, nên máy không có WebGL vẫn xem được.
import { t } from "./words.js";

const calm = matchMedia("(prefers-reduced-motion: reduce)");
const clamp = (value, low, high) => Math.min(high, Math.max(low, value));
// Số "ngẫu nhiên" cố định theo thứ tự, nên cùng những ghi chú đó thì luôn cùng một bầu trời.
const chance = (seed) => Math.abs(Math.sin(seed * 12.9898 + 4.1414) * 43758.5453) % 1;

const STEPS = 260, LENGTH = 64, PUSH = 900, FINGER = 26;

/** Xếp chỗ: đẩy các sao ra xa nhau, kéo sao có nối lại gần. Tính hết một lần, luôn ra cùng một hình. */
function settle(stars, rays) {
  stars.forEach((star, i) => {
    // Rải đều trên một mặt cầu, để không có hai sao nào trùng chỗ lúc bắt đầu.
    const y = 1 - (2 * (i + 0.5)) / stars.length, around = i * 2.399963, wide = Math.sqrt(1 - y * y);
    const far = 26 * Math.cbrt(stars.length);
    Object.assign(star, { x: Math.cos(around) * wide * far, y: y * far, z: Math.sin(around) * wide * far, vx: 0, vy: 0, vz: 0 });
  });
  for (let step = 0, heat = 1; step < STEPS; step++, heat *= 0.977) {
    for (let i = 0; i < stars.length; i++) {
      const a = stars[i];
      for (let j = i + 1; j < stars.length; j++) {
        const b = stars[j], x = a.x - b.x, y = a.y - b.y, z = a.z - b.z;
        const force = (PUSH * heat * 0.02) / Math.max(x * x + y * y + z * z, 60);
        a.vx += x * force; a.vy += y * force; a.vz += z * force;
        b.vx -= x * force; b.vy -= y * force; b.vz -= z * force;
      }
      // Sao chưa nối với ai trôi ra rìa.
      const pull = (a.links ? 0.045 : 0.022) * heat;
      a.vx -= a.x * pull; a.vy -= a.y * pull * 1.35; a.vz -= a.z * pull * 1.2;
    }
    for (const [from, to] of rays) {
      const x = to.x - from.x, y = to.y - from.y, z = to.z - from.z, long = Math.hypot(x, y, z) || 1;
      const force = (((long - LENGTH) / long) * heat * 0.5) / Math.min(from.links, to.links);
      from.vx += x * force; from.vy += y * force; from.vz += z * force;
      to.vx -= x * force; to.vy -= y * force; to.vz -= z * force;
    }
    for (const star of stars) {
      star.vx *= 0.6; star.vy *= 0.6; star.vz *= 0.6;
      star.x += star.vx; star.y += star.vy; star.z += star.vz;
    }
  }
  // Ghi chú đang xem đứng giữa trời. Không có thì lấy trọng tâm của mọi ngôi sao.
  const middle = stars.filter((star) => star.center), core = middle.length ? middle : stars;
  for (const side of ["x", "y", "z"]) {
    const off = core.reduce((sum, star) => sum + star[side], 0) / core.length;
    for (const star of stars) star[side] -= off;
  }
}

/** Quầng sáng vẽ sẵn một lần, vì vẽ chuyển màu cho từng sao ở mỗi khung hình thì chậm. */
function glow(color) {
  const canvas = document.createElement("canvas");
  canvas.width = canvas.height = 128;
  const pen = canvas.getContext("2d"), light = pen.createRadialGradient(64, 64, 0, 64, 64, 64);
  for (const [at, strength] of [[0, 1], [0.12, 0.85], [0.28, 0.32], [0.6, 0.08], [1, 0]]) light.addColorStop(at, `rgb(${color} / ${strength})`);
  pen.fillStyle = light;
  pen.fillRect(0, 0, 128, 128);
  return canvas;
}

class NoteSky extends HTMLElement {
  connectedCallback() {
    const { stars, rays, center } = JSON.parse(this.querySelector("script").textContent);
    this.stars = stars.map((star, i) => ({ ...star, seed: i + 1, center: i === center, links: 0, near: new Set() }));
    this.rays = rays.map(([from, to]) => [this.stars[from], this.stars[to]]);
    for (const [from, to] of this.rays) {
      from.near.add(to); to.near.add(from);
      from.links++; to.links++;
    }
    this.box = document.createElement("div");
    this.box.className = "stars";
    this.canvas = document.createElement("canvas");
    this.canvas.setAttribute("aria-hidden", "true");
    this.box.append(this.canvas);
    for (const star of this.stars) {
      star.name = Object.assign(document.createElement("a"), { href: star.url, textContent: star.name, className: star.center ? "star here" : "star" });
      star.name.dataset.peek = star.peek;
      star.name.addEventListener("pointerenter", () => this.look(star));
      star.name.addEventListener("pointerleave", () => this.look(null));
      this.box.append(star.name);
    }
    this.append(this.box, this.controls());
    this.pen = this.canvas.getContext("2d");
    this.lights = { gold: glow("255 214 92"), blue: glow("150 196 255"), dim: glow("158 150 230") };
    settle(this.stars, this.rays);
    Object.assign(this, { turn: 0, tilt: 0.18, zoom: 1, seconds: 0, watched: null, drag: null, moving: !calm.matches });
    // Có chuyển động thì các sao bay từ giữa ra chỗ của mình.
    this.spread = this.moving ? 0 : 1;
    this.listen();
    this.dataset.state = "sky";
  }

  disconnectedCallback() {
    cancelAnimationFrame(this.request);
    this.resize.disconnect();
    this.watch.disconnect();
    this.box.remove();
    this.tools.remove();
    delete this.dataset.state;
  }

  controls() {
    this.tools = document.createElement("div");
    this.tools.className = "sky-tools";
    for (const [name, sign, by] of [[t("Lại gần"), "+", 1.3], [t("Ra xa"), "−", 1 / 1.3]]) {
      const button = Object.assign(document.createElement("button"), { type: "button", className: "quiet", textContent: sign });
      button.setAttribute("aria-label", name);
      button.addEventListener("click", () => {
        this.zoom = clamp(this.zoom * by, 0.6, 4);
        this.draw();
      });
      this.tools.append(button);
    }
    return this.tools;
  }

  look(star) {
    this.watched = star;
    this.canvas.style.cursor = star ? "pointer" : "";
    if (!this.moving) this.draw();
  }

  listen() {
    const { canvas } = this;
    canvas.addEventListener("pointerdown", (event) => {
      this.drag = { x: event.clientX, y: event.clientY, turn: this.turn, tilt: this.tilt, moved: false };
      canvas.setPointerCapture(event.pointerId);
    });
    canvas.addEventListener("pointermove", (event) => {
      if (!this.drag) return this.look(this.nearest(event.offsetX, event.offsetY));
      const x = event.clientX - this.drag.x, y = event.clientY - this.drag.y;
      // Ngón tay luôn run vài pixel. Dưới mức này thì vẫn là chạm, chưa phải kéo.
      this.drag.moved ||= Math.hypot(x, y) > 8;
      if (!this.drag.moved) return;
      this.turn = this.drag.turn + x * 0.006;
      this.tilt = clamp(this.drag.tilt + y * 0.004, -0.9, 0.9);
      if (!this.moving) this.draw();
    });
    canvas.addEventListener("pointerup", (event) => {
      const star = this.drag && !this.drag.moved ? this.nearest(event.offsetX, event.offsetY) : null;
      this.drag = null;
      // Chạm vào sao làm đúng việc mà tên của nó làm.
      star?.name.click();
    });
    canvas.addEventListener("pointercancel", () => { this.drag = null; });
    canvas.addEventListener("pointerleave", () => { if (!this.drag) this.look(null); });
    this.resize = new ResizeObserver(() => {
      const ratio = Math.min(devicePixelRatio, 2);
      Object.assign(canvas, { width: this.box.clientWidth * ratio, height: this.box.clientHeight * ratio });
      this.ratio = ratio;
      if (!this.faced) this.face();
      this.draw();
    });
    this.resize.observe(this.box);
    let last = 0;
    const tick = (now) => {
      this.seconds += Math.min((now - last) / 1000, 0.1);
      last = now;
      this.spread = Math.min(1, this.seconds / 1.3);
      if (!this.drag && !this.watched) this.turn += 0.0007;
      this.draw();
      this.request = requestAnimationFrame(tick);
    };
    this.watch = new IntersectionObserver(([entry]) => {
      cancelAnimationFrame(this.request);
      if (this.moving && entry.isIntersecting) this.request = requestAnimationFrame((now) => { last = now; tick(now); });
    });
    this.watch.observe(this);
  }

  nearest(x, y) {
    let found = null, least = FINGER;
    for (const star of this.stars) {
      const far = Math.hypot(star.sx - x, star.sy - y) - star.size;
      if (far < least) [found, least] = [star, far];
    }
    return found;
  }

  /** Chỗ của một ghi chú trên khung vẽ, để test chạm đúng vào sao. */
  spot(id) {
    const { sx, sy } = this.stars.find((star) => star.id === id);
    return [sx, sy];
  }

  /** Quay tới góc mà không sao nào che sao nào. */
  face() {
    this.faced = true;
    const { spread } = this;
    this.spread = 1;
    let best = 0, widest = -1;
    for (let i = 0; i < 24; i++) {
      this.turn = (i * Math.PI) / 12;
      this.project();
      let gap = Infinity;
      this.stars.forEach((a, k) => { for (let j = k + 1; j < this.stars.length; j++) gap = Math.min(gap, Math.hypot(a.sx - this.stars[j].sx, (a.sy - this.stars[j].sy) * 1.6)); });
      if (gap > widest) [best, widest] = [this.turn, gap];
    }
    Object.assign(this, { turn: best, spread });
  }

  project() {
    const wide = this.box.clientWidth, high = this.box.clientHeight;
    const across = Math.max(40, ...this.stars.map((s) => Math.hypot(s.x, s.z * 0.8))), up = Math.max(30, ...this.stars.map((s) => Math.abs(s.y)));
    const unit = Math.min((wide / 2 - Math.min(120, wide * 0.17)) / across, (high / 2 - 54) / up, 5) * this.zoom * (1 - (1 - this.spread) ** 3);
    const [ct, st, cl, sl] = [Math.cos(this.turn), Math.sin(this.turn), Math.cos(this.tilt), Math.sin(this.tilt)];
    for (const star of this.stars) {
      const x = star.x * ct + star.z * st, deep = star.z * ct - star.x * st;
      const y = star.y * cl - deep * sl, z = deep * cl + star.y * sl;
      const near = 520 / (520 + z * 0.8);
      const wave = this.moving ? Math.sin(this.seconds * 0.7 + star.seed) * 1.6 : 0;
      star.sx = wide / 2 + x * unit * near;
      star.sy = high / 2 + y * unit * near + wave;
      star.near3d = near;
      star.size = (3 + 2.1 * Math.sqrt(star.links)) * clamp(near, 0.7, 1.35) * clamp(this.zoom, 0.9, 1.5) * (star.center ? 1.25 : 1);
    }
  }

  draw() {
    const { pen, stars, rays, watched } = this;
    const wide = this.box.clientWidth, high = this.box.clientHeight;
    if (!wide || !high) return;
    this.project();
    pen.setTransform(this.ratio, 0, 0, this.ratio, 0, 0);
    pen.clearRect(0, 0, wide, high);
    this.backdrop(pen, wide, high);
    const lit = (star) => !watched || star === watched || watched.near.has(star);
    pen.lineCap = "round";
    for (const [from, to] of rays) {
      const mine = watched && (from === watched || to === watched);
      pen.strokeStyle = mine ? "rgb(255 222 120 / .95)" : `rgb(168 190 255 / ${watched ? 0.12 : clamp(0.62 * from.near3d * to.near3d - 0.12, 0.22, 0.7)})`;
      pen.lineWidth = mine ? 2.2 : 1.3;
      pen.beginPath();
      pen.moveTo(from.sx, from.sy);
      pen.lineTo(to.sx, to.sy);
      pen.stroke();
    }
    pen.globalCompositeOperation = "lighter";
    // Sao xa vẽ trước, sao gần đè lên.
    for (const star of [...stars].sort((a, b) => a.near3d - b.near3d)) {
      const beat = this.moving ? 0.88 + 0.12 * Math.sin(this.seconds * 1.7 + star.seed * 2.3) : 1;
      pen.globalAlpha = (lit(star) ? 1 : 0.18) * beat;
      const light = star.center || star.links > 2 ? this.lights.gold : star.links ? this.lights.blue : this.lights.dim;
      const around = star.size * 5.2;
      pen.drawImage(light, star.sx - around, star.sy - around, around * 2, around * 2);
      pen.fillStyle = "#fffdf2";
      pen.beginPath();
      pen.arc(star.sx, star.sy, star.size * 0.62, 0, 7);
      pen.fill();
      if (star.links > 2 || star.center) this.sparkle(pen, star.sx, star.sy, star.size * 2.6);
    }
    pen.globalAlpha = 1;
    pen.globalCompositeOperation = "source-over";
    this.label(wide, high, lit);
  }

  /** Bốn cánh nhọn, kiểu lấp lánh trong anime. */
  sparkle(pen, x, y, long) {
    pen.fillStyle = "rgb(255 250 225 / .9)";
    pen.beginPath();
    for (let i = 0; i < 8; i++) {
      const angle = (i * Math.PI) / 4, far = i % 2 ? long * 0.13 : long;
      pen.lineTo(x + Math.cos(angle) * far, y + Math.sin(angle) * far);
    }
    pen.fill();
  }

  backdrop(pen, wide, high) {
    for (let i = 0; i < 130; i++) {
      const slide = this.turn * (18 + 40 * chance(i + 900));
      const x = (((chance(i) * wide + slide) % wide) + wide) % wide, y = chance(i + 300) * high * 0.94;
      const beat = this.moving ? 0.6 + 0.4 * Math.sin(this.seconds * (0.6 + chance(i + 50) * 1.6) + i) : 0.8;
      pen.fillStyle = `rgb(214 224 255 / ${(0.16 + 0.42 * chance(i + 600)) * beat})`;
      const size = 0.7 + 1.1 * chance(i + 77);
      pen.fillRect(x, y, size, size);
    }
    if (!this.moving) return;
    // Cứ chín giây có một ngôi sao băng.
    const round = Math.floor(this.seconds / 9), part = (this.seconds % 9) / 0.9;
    if (part > 1 || round === 0) return;
    const x = wide * (0.25 + 0.6 * chance(round)) - part * 190, y = high * (0.06 + 0.25 * chance(round + 40)) + part * 82;
    const tail = pen.createLinearGradient(x, y, x + 92, y - 40);
    tail.addColorStop(0, `rgb(255 255 255 / ${0.95 * Math.sin(part * Math.PI)})`);
    tail.addColorStop(1, "rgb(255 255 255 / 0)");
    Object.assign(pen, { strokeStyle: tail, lineWidth: 2.2 });
    pen.beginPath();
    pen.moveTo(x, y);
    pen.lineTo(x + 92, y - 40);
    pen.stroke();
  }

  /** Sao nối nhiều được hiện tên trước, rồi tới ghi chú mới hơn: vừa viết xong thì phải thấy nó trên trời. Tên nào đè
      lên tên khác thì ẩn, chạm vào sao vẫn mở được. */
  label(wide, high, lit) {
    const first = (star) => (star === this.watched ? 1e6 : 0) + (star.center ? 1e5 : 0) + (this.watched?.near.has(star) ? 1e4 : 0) + star.links;
    // Chừa chỗ cho hai nút ở góc.
    const taken = [[wide - 125, high - 75, wide, high]];
    for (const star of [...this.stars].sort((a, b) => first(b) - first(a) || b.seed - a.seed)) {
      star.width ??= star.name.offsetWidth;
      star.height ??= star.name.offsetHeight;
      const x = clamp(star.sx, star.width / 2 + 4, wide - star.width / 2 - 4), away = star.size + 6 + star.height / 2;
      // Dưới sao không đủ chỗ thì đặt tên lên trên.
      const place = lit(star) && [star.sy + away, star.sy - away]
        .map((y) => ({ y, box: [x - star.width / 2, y - star.height / 2, x + star.width / 2, y + star.height / 2] }))
        .find(({ box }) => box[1] > 0 && box[3] < high && taken.every((o) => box[2] < o[0] - 3 || box[0] > o[2] + 3 || box[3] < o[1] || box[1] > o[3]));
      const free = Boolean(place), y = free ? place.y : star.sy;
      if (free) taken.push(place.box);
      star.name.style.transform = `translate(-50%, -50%) translate(${x}px, ${y}px)`;
      star.name.style.visibility = free ? "visible" : "hidden";
    }
  }
}

customElements.define("note-sky", NoteSky);
