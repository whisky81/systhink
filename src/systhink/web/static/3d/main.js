// Lớp 3D nằm chồng lên trang đã dùng được. Hỏng ở bất kỳ đâu thì bản phẳng vẫn còn nguyên.
import { machine } from "../keep.js";
import { t } from "../words.js";

const KEY = "systhink-3d";
const calm = matchMedia("(prefers-reduced-motion: reduce)");

// Người dùng đã chọn thì theo họ. Chưa chọn thì tôn trọng cài đặt giảm chuyển động của máy.
let chosen = machine.get(KEY);
const wanted = () => (chosen || (calm.matches ? "off" : "on")) === "on";

function hasWebGL() {
  const context = document.createElement("canvas").getContext("webgl2");
  context?.getExtension("WEBGL_lose_context")?.loseContext();
  return Boolean(context);
}

class Scene3D extends HTMLElement {
  connectedCallback() {
    this.button = document.createElement("button");
    this.button.type = "button";
    this.button.className = "quiet toggle";
    this.button.addEventListener("click", () => {
      chosen = this.world ? "off" : "on";
      machine.set(KEY, chosen);
      document.querySelectorAll("anime-map, anime-hero").forEach((scene) => scene.sync());
    });
    // Cảnh để ngắm thì không cần thêm một nút để người mới phải nghĩ. Nút chỉ có ở hình vẽ của hệ thống.
    if (this.matches("anime-map:not([data-plain])")) this.append(this.button);
    this.sync();
  }

  disconnectedCallback() {
    this.stop();
    this.button.remove();
  }

  async sync() {
    if (!wanted()) return this.stop();
    if (this.world || this.loading) return;
    this.loading = true;
    try {
      if (!hasWebGL()) throw new Error("Trình duyệt không có WebGL");
      const { build } = await import(this.source);
      // Người dùng có thể đã sang trang khác hoặc tắt 3D trong lúc tải.
      if (this.isConnected && wanted()) this.world = build(this, !calm.matches);
    } catch (reason) {
      console.warn("Không dựng được 3D, dùng bản phẳng.", reason);
      this.button.hidden = true;
    }
    this.loading = false;
    this.show();
  }

  stop() {
    this.world?.stop();
    this.world = null;
    this.show();
  }

  show() {
    this.dataset.state = this.world ? "3d" : "flat";
    this.button.textContent = this.world ? t("Xem phẳng") : t("Xem 3D");
  }
}

// HTMX lưu HTML của trang trước khi rời đi. Dọn khung vẽ trước, để bấm quay lại không gặp xác cảnh cũ.
document.addEventListener("htmx:beforeHistorySave", () => {
  document.querySelectorAll("anime-map, anime-hero").forEach((scene) => scene.disconnectedCallback());
});

customElements.define("anime-map", class extends Scene3D { source = "./map.js"; });
customElements.define("anime-hero", class extends Scene3D { source = "./hero.js"; });
