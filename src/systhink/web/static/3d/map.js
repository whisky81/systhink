// Vẽ lại bản đồ mà Python đã tính. File này không tự quyết định vị trí hay vòng lặp.
import {
  ConeGeometry, InstancedMesh, Object3D, QuadraticBezierCurve3, SphereGeometry, TubeGeometry, Vector3,
} from "./three-0.188.0.min.js";
import { t } from "../words.js";
import { cloud, inked, island, stage, toon } from "./world.js";

const COLORS = { plain: 0x8d97c9, reinforcing: 0xff5c86, balancing: 0x3d9bff, flow: 0x46c8ff };
const SCALE_X = 0.021, SIZE = 1.3;
// Màn hình dọc thì kéo giãn theo chiều sâu, nếu không các nhãn chồng lên nhau.
const SCALE_Z = matchMedia("(max-width: 36rem)").matches ? 0.085 : 0.045;
const place = (x, y, height) => new Vector3(x * SCALE_X, height, y * SCALE_Z);

function label(box, tag, className, text) {
  const element = document.createElement(tag);
  element.className = className;
  element.textContent = text;
  box.append(element);
  return element;
}

function fade(group) {
  group.traverse((object) => {
    if (object.material) Object.assign(object.material, { transparent: true, opacity: 0.18 });
  });
}

export function build(host, moving) {
  const data = JSON.parse(host.querySelector("script[type='application/json']").textContent);
  const box = document.createElement("div");
  box.className = "stage";
  const tags = [], links = [], signs = [];
  const islands = data.nodes.map((node, index) => {
    const group = island(index, node.stock);
    group.scale.setScalar(SIZE);
    group.position.copy(place(node.x, node.y, 0));
    if (!node.on) fade(group);
    const link = label(box, node.url ? "a" : "span", `name3d${node.on ? "" : " dim"}`, node.name);
    link.dataset.node = node.id;
    if (node.url) Object.assign(link, { href: node.url }).dataset.peek = node.peek;
    if (node.notes) label(link, "small", "stuck", `★ ${node.notes}`).title = t("Số ghi chú gắn ở đây");
    links.push(link);
    tags.push({ element: link, at: () => group.position.clone().add(new Vector3(0, node.stock ? 1.75 : 1.85, 0)) });
    return group;
  });

  const beads = [], bends = [];
  const arrows = data.arrows.map((arrow, index) => {
    const flow = arrow.relation === "flow";
    const start = place(arrow.x1, arrow.y1, 0.12), end = place(arrow.x2, arrow.y2, 0.12);
    const curve = new QuadraticBezierCurve3(start, place(arrow.cx, arrow.cy, 1.5), end);
    bends.push(curve.getPoint(0.5).add(new Vector3(0, -0.45, 0)));
    const color = COLORS[flow ? "flow" : arrow.loop];
    const group = inked(new TubeGeometry(curve, 28, flow ? 0.085 : 0.05, 8), color, 0.03);
    if (!flow) {
      const head = inked(new ConeGeometry(0.17, 0.42, 12).translate(0, -0.21, 0), color, 0.03);
      head.position.copy(end);
      head.quaternion.setFromUnitVectors(new Vector3(0, 1, 0), curve.getTangent(1));
      group.add(head);
    }
    // Dòng chảy không phải tác động, nên không có dấu.
    if (!flow) {
      const sign = label(box, "span", `sign3d ${arrow.loop}${arrow.on ? "" : " dim"}`, arrow.relation === "more" ? "+" : "−");
      signs[index] = sign;
      if (arrow.delayed) sign.dataset.late = t("trễ");
      const middle = curve.getPoint(0.5).add(new Vector3(0, 0.1, 0));
      tags.push({ element: sign, at: () => middle });
    }
    const count = flow ? 5 : 3;
    const bead = new InstancedMesh(new SphereGeometry(flow ? 0.13 : 0.095, 10, 8), toon(flow ? 0xe5f8ff : 0xffffff), count);
    beads.push({ bead, curve, count, speed: arrow.delayed ? 0.09 : 0.26 });
    group.add(bead);
    if (!arrow.on) fade(group);
    return group;
  });

  let turn = 0, drag = null;
  const center = place(data.left + data.width / 2, data.top + data.height / 2, 0);
  const probe = new Object3D(), point = new Vector3();
  // Các điểm phải nằm trong khung: hai bên, đáy, nhãn của mỗi đảo, và chỗ cong nhất của mỗi mũi tên.
  // Đảo của vòng lặp chơi thử còn lớn lên, nên phải chừa thêm bên dưới.
  const floor = host.hasAttribute("data-plain") ? -2.7 : -2.1;
  const reach = bends.concat(islands.flatMap(({ position: p }) => [[-1.6, 0, 0], [1.6, 0, 0], [0, floor, 0], [0, 2.1, 0]].map(([x, y, z]) => p.clone().add(new Vector3(x, y, z)))));
  const aim = (distance, angle) => {
    const { camera } = world;
    camera.position.set(Math.sin(angle) * 0.82, 0.57, Math.cos(angle) * 0.82).multiplyScalar(distance).add(center);
    camera.lookAt(center);
    camera.updateMatrixWorld();
  };
  const onScreen = (at) => {
    point.copy(at).project(world.camera);
    return [((point.x + 1) / 2) * box.clientWidth, ((1 - point.y) / 2) * box.clientHeight];
  };
  /** Đảo nằm dưới điểm (x, y) của khung vẽ, hoặc -1. Hai đảo cùng gần thì lấy đảo gần hơn. */
  const pick = (x, y) => {
    let found = -1, nearest = 1;
    islands.forEach(({ position }, i) => {
      const [left, top] = onScreen(position);
      const radius = Math.max(24, top - onScreen(position.clone().add(new Vector3(0, 2, 0)))[1]);
      const far = Math.hypot(x - left, y - top) / radius;
      if (far < nearest) [found, nearest] = [i, far];
    });
    return found;
  };
  let distance = 10;
  const world = stage(host, moving, {
    // Góc nhìn hẹp để đảo gần và đảo xa có cỡ gần bằng nhau.
    angle: 18,
    fit() {
      world.camera.updateProjectionMatrix();
      // Lùi dần tới khi thấy đủ mọi đảo, để bản đồ lớn nhỏ đều vừa khung.
      const { clientWidth: wide, clientHeight: high } = box;
      world.camera.clearViewOffset();
      // Nhãn có bề rộng cố định theo pixel, nên khung hẹp phải chừa lề nhiều hơn.
      const roomX = 1 - 90 / wide, roomY = 0.94;
      // Mới có một đảo thì đứng xa ra một chút, nếu không nó choán hết khung.
      for (distance = islands.length > 1 ? 9 : 24; distance < 450; distance *= 1.04) {
        aim(distance, 0);
        const seen = reach.map((p) => point.copy(p).project(world.camera).toArray());
        const [left, right] = [Math.min(...seen.map((p) => p[0])), Math.max(...seen.map((p) => p[0]))];
        const [low, top] = [Math.min(...seen.map((p) => p[1])), Math.max(...seen.map((p) => p[1]))];
        if (right - left < 2 * roomX && top - low < 2 * roomY) {
          // Phối cảnh làm phần gần trông to hơn, nên dời khung để cảnh nằm đúng giữa.
          world.camera.setViewOffset(wide, high, ((left + right) / 4) * wide, (-(low + top) / 4) * high, wide, high);
          break;
        }
      }
    },
    frame(time) {
      aim(distance, turn + (drag ? 0 : Math.sin(time * 0.25) * 0.05));
      islands.forEach((group, i) => {
        // Vòng lặp chơi thử đổi cỡ của đảo. Nó lớn dần chứ không nhảy ngay.
        const size = SIZE * (host.sizes?.[i] ?? 1), now = group.scale.x;
        group.scale.setScalar(moving ? now + (size - now) * 0.08 : size);
        group.position.y = Math.sin(time * 0.9 + i * 1.7) * 0.07;
        if (group.pool) group.pool.water.position.y = 0.15 + Math.sin(time * 1.6 + i) * 0.025;
      });
      arrows.forEach((group, i) => {
        group.visible = host.cut !== i;
        signs[i]?.toggleAttribute("hidden", host.cut === i);
      });
      for (const { bead, curve, count, speed } of beads) {
        for (let i = 0; i < count; i++) {
          probe.position.copy(curve.getPoint((time * speed + i / count) % 1));
          probe.updateMatrix();
          bead.setMatrixAt(i, probe.matrix);
        }
        bead.instanceMatrix.needsUpdate = true;
      }
      clouds.forEach((c, i) => { c.position.x = center.x + ((((i * 9 + time * 0.15) % 36) + 36) % 36) - 18; });
      for (const { element, at } of tags) {
        const [x, y] = onScreen(at());
        element.style.transform = `translate(-50%, -50%) translate(${x}px, ${y}px)`;
      }
    },
  });
  const clouds = [0, 1, 2, 3].map((i) => {
    const puff = cloud(i * 11 + 2);
    puff.position.set(0, -4 - (i % 2), center.z - 9 + i * 4);
    return puff;
  });
  world.scene.add(...islands, ...arrows, ...clouds);

  world.canvas.addEventListener("pointerdown", (event) => {
    drag = { x: event.clientX, y: event.clientY, turn, moved: false };
    world.canvas.setPointerCapture(event.pointerId);
  });
  world.canvas.addEventListener("pointermove", (event) => {
    if (!drag) {
      world.canvas.style.cursor = pick(event.offsetX, event.offsetY) < 0 ? "" : "pointer";
      return;
    }
    // Ngón tay luôn run vài pixel. Dưới mức này thì vẫn là chạm, chưa phải kéo.
    drag.moved ||= Math.hypot(event.clientX - drag.x, event.clientY - drag.y) > 8;
    if (!drag.moved) return;
    turn = drag.turn - (event.clientX - drag.x) * 0.006;
    if (!moving) world.draw();
  });
  world.canvas.addEventListener("pointerup", (event) => {
    const tapped = drag && !drag.moved ? pick(event.offsetX, event.offsetY) : -1;
    drag = null;
    // Chạm vào đảo làm đúng việc mà nhãn của nó làm.
    if (tapped >= 0 && links[tapped].href) links[tapped].click();
  });
  world.canvas.addEventListener("pointercancel", () => { drag = null; });

  host.prepend(box);
  world.start(box);
  return {
    islands: islands.length,
    arrows: arrows.length,
    spot: (id) => onScreen(islands[data.nodes.findIndex((node) => node.id === id)].position),
    get triangles() { return world.triangles; },
    draw: world.draw,
    stop() {
      world.stop();
      box.remove();
    },
  };
}
