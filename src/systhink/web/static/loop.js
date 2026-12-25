// Vòng lặp chơi thử ở trang đầu. Hai lần bấm là đủ thấy điều cả app nói tới: chuyện lặp lại vì có một cái
// vòng, và cắt đúng một chỗ thì cả vòng yếu đi.
import { t } from "./words.js";

const GROWN = [[1, 1, 1], [1.1, 1.18, 1.12], [1.24, 1.32, 1.26]], CALM = [0.82, 0.8, 0.78];
// Mũi tên từ cà phê tới khó ngủ.
const CUT = 1;

class LoopDemo extends HTMLElement {
  connectedCallback() {
    this.map = this.querySelector("anime-map");
    this.told = this.querySelector("[role=status]");
    this.row = Object.assign(document.createElement("div"), { className: "row" });
    this.told.after(this.row);
    this.cups = 0;
    this.offer([t("Uống thêm một ly"), () => this.drink()]);
  }

  disconnectedCallback() {
    this.row.remove();
  }

  offer(...choices) {
    const had = this.row.contains(document.activeElement);
    this.row.replaceChildren(...choices.map(([name, act], i) => {
      const button = Object.assign(document.createElement("button"), { type: "button", textContent: name, className: "quiet" });
      button.addEventListener("click", act);
      if (i === 0 && had) queueMicrotask(() => button.focus());
      return button;
    }));
  }

  /** Cỡ của từng mục, và mũi tên nào vừa bị cắt. Bản phẳng và bản 3D cùng đọc từ đây. */
  show(sizes, cut) {
    Object.assign(this.map, { sizes, cut });
    this.querySelectorAll(".node").forEach((node, i) => node.style.setProperty("--size", sizes[i]));
    this.querySelectorAll(".arrow").forEach((arrow, i) => arrow.classList.toggle("gone", i === cut));
    this.map.world?.draw();
  }

  drink() {
    this.cups = Math.min(this.cups + 1, GROWN.length - 1);
    this.show(GROWN[this.cups]);
    if (this.cups < 2) {
      this.told.textContent = t("Tỉnh được một lúc. Nhưng tối khó ngủ hơn, và mai mệt hơn.");
      return;
    }
    this.told.textContent = t("Mai lại cần thêm một ly nữa. Không phải bạn yếu, mà là cái vòng này đang chạy.");
    this.offer([t("Thôi uống sau 2 giờ chiều"), () => this.stop()]);
  }

  stop() {
    this.show(CALM, CUT);
    this.told.textContent = t("Cắt đúng một mũi tên là cả vòng yếu đi: dễ ngủ hơn, mai đỡ mệt, và đỡ cần cà phê.");
    this.offer([t("Tìm vòng của bạn"), () => document.querySelector("[data-story]").focus()], [t("Làm lại"), () => this.again()]);
  }

  again() {
    this.cups = 0;
    this.show(GROWN[0]);
    this.told.textContent = t("Mệt thì uống cà phê. Uống nhiều thì khó ngủ. Khó ngủ thì mai lại mệt.");
    this.offer([t("Uống thêm một ly"), () => this.drink()]);
  }
}

customElements.define("loop-demo", LoopDemo);
