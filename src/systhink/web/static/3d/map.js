// Vẽ lại bản đồ mà Python đã tính. File này không tự quyết định vị trí hay vòng lặp.
import {
  ConeGeometry, InstancedMesh, Object3D, QuadraticBezierCurve3, SphereGeometry, TubeGeometry, Vector3,
} from "./three-0.188.0.min.js";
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
  const tags = [];
  const islands = data.nodes.map((node, index) => {
    const group = island(index, node.stock);
    group.scale.setScalar(SIZE);
    group.position.copy(place(node.x, node.y, 0));
    if (!node.on) fade(group);
    const link = label(box, "a", `name3d${node.on ? "" : " dim"}`, node.name);
    link.href = node.url;
    link.dataset.node = node.id;
    tags.push({ element: link, at: () => group.position.clone().add(new Vector3(0, node.stock ? 1.75 : 1.85, 0)) });
    return group;
  });

  const beads = [];
  const arrows = data.arrows.map((arrow) => {
    const flow = arrow.relation === "flow", link = arrow.relation === "link";
    const start = place(arrow.x1, arrow.y1, 0.12), end = place(arrow.x2, arrow.y2, 0.12);
    const curve = new QuadraticBezierCurve3(start, place(arrow.cx, arrow.cy, 1.5), end);
    const color = COLORS[flow ? "flow" : arrow.loop];
    const group = inked(new TubeGeometry(curve, 28, flow ? 0.085 : 0.05, 8), color, 0.03);
    if (!flow) {
      const head = inked(new ConeGeometry(0.17, 0.42, 12).translate(0, -0.21, 0), color, 0.03);
      head.position.copy(end);
      head.quaternion.setFromUnitVectors(new Vector3(0, 1, 0), curve.getTangent(1));
      group.add(head);
    }
    // Liên kết giữa hai ghi chú không tăng cũng không giảm, nên không có dấu.
    if (!flow && !link) {
      const sign = label(box, "span", `sign3d ${arrow.loop}${arrow.on ? "" : " dim"}`, arrow.relation === "more" ? "+" : "−");
      if (arrow.delayed) sign.dataset.late = "trễ";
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
  // Các điểm ngoài cùng của mỗi đảo: hai bên, đáy và nhãn trên cùng.
  const reach = islands.flatMap(({ position: p }) => [[-1.6, 0, 0], [1.6, 0, 0], [0, -2.1, 0], [0, 2.1, 0]].map(([x, y, z]) => p.clone().add(new Vector3(x, y, z))));
  const aim = (distance, angle) => {
    const { camera } = world;
    camera.position.set(Math.sin(angle) * 0.82, 0.57, Math.cos(angle) * 0.82).multiplyScalar(distance).add(center);
    camera.lookAt(center);
    camera.updateMatrixWorld();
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
      for (distance = 9; distance < 450; distance *= 1.04) {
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
        group.position.y = Math.sin(time * 0.9 + i * 1.7) * 0.07;
        if (group.pool) group.pool.water.position.y = 0.15 + Math.sin(time * 1.6 + i) * 0.025;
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
      const { clientWidth, clientHeight } = box;
      for (const { element, at } of tags) {
        point.copy(at()).project(world.camera);
        element.style.transform = `translate(-50%, -50%) translate(${((point.x + 1) / 2) * clientWidth}px, ${((1 - point.y) / 2) * clientHeight}px)`;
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
    drag = { x: event.clientX, turn };
    world.canvas.setPointerCapture(event.pointerId);
  });
  world.canvas.addEventListener("pointermove", (event) => {
    if (!drag) return;
    turn = drag.turn - (event.clientX - drag.x) * 0.006;
    if (!moving) world.draw();
  });
  for (const name of ["pointerup", "pointercancel"]) world.canvas.addEventListener(name, () => { drag = null; });

  host.prepend(box);
  world.start(box);
  return {
    islands: islands.length,
    arrows: arrows.length,
    get triangles() { return world.triangles; },
    stop() {
      world.stop();
      box.remove();
    },
  };
}
