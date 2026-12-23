// Phần chung của mọi cảnh: vật liệu tô mảng, viền mực, đảo, mây, và vòng lặp vẽ.
import {
  AmbientLight, BackSide, BufferGeometry, Color, ConeGeometry, CylinderGeometry, DataTexture,
  DirectionalLight, Float32BufferAttribute, Group, IcosahedronGeometry, LatheGeometry, Mesh,
  MeshBasicMaterial, MeshToonMaterial, NearestFilter, PerspectiveCamera, RedFormat, Scene,
  SphereGeometry, TorusGeometry, Vector2, WebGLRenderer,
} from "./three-0.188.0.min.js";

const INK = 0x1c2452;
const dark = matchMedia("(prefers-color-scheme: dark)");

// Ba nấc sáng thay cho chuyển màu mượt: đó là thứ làm hình trông như vẽ tay.
const ramp = new DataTexture(new Uint8Array([120, 190, 255]), 3, 1, RedFormat);
ramp.minFilter = ramp.magFilter = NearestFilter;
ramp.needsUpdate = true;

export const toon = (color) => new MeshToonMaterial({ color, gradientMap: ramp });

/** Vẽ thêm một lớp vỏ quay ngược, phồng ra một chút, để thành nét viền. */
function outline(geometry, width) {
  const { position, normal } = geometry.attributes;
  const sums = new Map();
  const key = (i) => [position.getX(i), position.getY(i), position.getZ(i)].map((v) => v.toFixed(3)).join();
  for (let i = 0; i < position.count; i++) {
    const sum = sums.get(key(i)) ?? [0, 0, 0];
    sum[0] += normal.getX(i); sum[1] += normal.getY(i); sum[2] += normal.getZ(i);
    sums.set(key(i), sum);
  }
  // Phồng theo hướng trung bình tại mỗi đỉnh, nếu không viền sẽ hở ở các cạnh gãy.
  const swollen = [];
  for (let i = 0; i < position.count; i++) {
    const [x, y, z] = sums.get(key(i));
    const size = Math.hypot(x, y, z) || 1;
    swollen.push(position.getX(i) + (x / size) * width, position.getY(i) + (y / size) * width, position.getZ(i) + (z / size) * width);
  }
  const shell = new BufferGeometry();
  shell.setAttribute("position", new Float32BufferAttribute(swollen, 3));
  shell.setIndex(geometry.index);
  return new Mesh(shell, new MeshBasicMaterial({ color: INK, side: BackSide }));
}

export function inked(geometry, color, width = 0.035) {
  const group = new Group();
  group.add(new Mesh(geometry, toon(color)), outline(geometry, width));
  return group;
}

const put = (object, x, y, z) => (object.position.set(x, y, z), object);
const flat = (geometry) => {
  const split = geometry.toNonIndexed();
  split.computeVertexNormals();
  return split;
};
// Số "ngẫu nhiên" cố định theo thứ tự, để đảo không đổi hình mỗi lần mở trang.
const jitter = (seed) => Math.abs(Math.sin(seed * 12.9898) * 43758.5453) % 1;

function rock(seed) {
  const cone = new ConeGeometry(1.06, 1.5, 9, 3).rotateX(Math.PI);
  const { position } = cone.attributes;
  for (let i = 0; i < position.count; i++) {
    const x = position.getX(i), y = position.getY(i), z = position.getZ(i);
    // Lệch theo góc và độ cao, nên các đỉnh trùng chỗ vẫn dính liền nhau.
    const bump = 0.82 + 0.36 * jitter(seed + Math.round(Math.atan2(z, x) * 3) + Math.round(y * 2) * 7);
    if (y < 0.7) position.setXYZ(i, x * bump, y, z * bump);
  }
  return put(inked(flat(cone), 0xb98a6b), 0, -0.88, 0);
}

function blossom() {
  const tree = new Group();
  tree.add(put(inked(new CylinderGeometry(0.07, 0.1, 0.55, 7), 0x8a5a44), 0, 0.3, 0));
  for (const [x, y, z, size] of [[0, 0.78, 0, 0.36], [0.25, 0.66, 0.05, 0.25], [-0.25, 0.68, 0.08, 0.26]]) {
    tree.add(put(inked(new IcosahedronGeometry(size, 2), 0xff9fbd), x, y, z));
  }
  return tree;
}

function pine() {
  const tree = new Group();
  tree.add(put(inked(new CylinderGeometry(0.07, 0.08, 0.3, 7), 0x8a5a44), 0, 0.2, 0));
  tree.add(put(inked(new ConeGeometry(0.38, 0.55, 9), 0x2fae83), 0, 0.55, 0));
  tree.add(put(inked(new ConeGeometry(0.28, 0.45, 9), 0x46c997), 0, 0.86, 0));
  return tree;
}

function house() {
  const home = new Group();
  home.add(put(inked(new CylinderGeometry(0.34, 0.34, 0.36, 4, 1).rotateY(Math.PI / 4), 0xfff4dc), 0, 0.27, 0));
  home.add(put(inked(flat(new ConeGeometry(0.5, 0.36, 4).rotateY(Math.PI / 4)), 0xff6f61), 0, 0.63, 0));
  home.add(put(new Mesh(new CylinderGeometry(0.07, 0.07, 0.02, 12).rotateX(Math.PI / 2), toon(0x6fd6ff)), 0, 0.28, 0.25));
  return home;
}

function lantern() {
  const post = new Group();
  post.add(put(inked(new CylinderGeometry(0.05, 0.07, 0.55, 6), 0x7d86ad), 0, 0.35, 0));
  post.add(put(inked(new SphereGeometry(0.2, 12, 8), 0xffd23f), 0, 0.72, 0));
  post.add(put(inked(new ConeGeometry(0.26, 0.16, 6), 0x5b6596), 0, 0.93, 0));
  return post;
}

function pool() {
  const group = new Group();
  group.add(put(inked(new TorusGeometry(0.66, 0.09, 8, 28).rotateX(Math.PI / 2), 0xe8d9b8), 0, 0.14, 0));
  group.water = put(new Mesh(new CylinderGeometry(0.66, 0.66, 0.08, 28), toon(0x58ccff)), 0, 0.14, 0);
  group.add(group.water);
  const fall = new CylinderGeometry(0.17, 0.12, 1.05, 8);
  group.add(put(inked(fall, 0xb5ecff, 0.025), 0.35, -0.42, 1.02));
  return group;
}

const DECOR = [blossom, house, pine, lantern];

export function island(index, stock) {
  const group = new Group();
  const profile = [[0, 0.12], [0.95, 0.12], [1.14, 0.02], [1.16, -0.1], [1.02, -0.2], [0, -0.2]];
  group.add(inked(new LatheGeometry(profile.map(([x, y]) => new Vector2(x, y)).reverse(), 26), 0x62d49a), rock(index + 1));
  if (stock) {
    group.pool = pool();
    group.add(group.pool);
    group.add(Object.assign(blossom(), {}).translateX(-0.78).translateZ(-0.35));
  } else {
    group.add(DECOR[index % DECOR.length]());
  }
  return group;
}

export function cloud(seed) {
  const group = new Group();
  const white = toon(0xffffff);
  for (let i = 0; i < 4; i++) {
    const puff = new Mesh(new IcosahedronGeometry(0.45 + 0.35 * jitter(seed + i), 2), white);
    group.add(put(puff, (i - 1.5) * 0.62, 0.14 * jitter(seed + i * 3), 0.2 * jitter(seed + i * 5)));
  }
  group.scale.y = 0.62;
  return group;
}

/** Tạo khung vẽ. `frame(seconds)` chạy mỗi khung hình; `fit()` chạy khi đổi kích thước. */
export function stage(host, moving, { frame, fit, angle = 32 }) {
  const renderer = new WebGLRenderer({ antialias: true, alpha: true });
  renderer.setPixelRatio(Math.min(devicePixelRatio, 2));
  renderer.domElement.setAttribute("aria-hidden", "true");
  const scene = new Scene();
  const camera = new PerspectiveCamera(angle, 1, 0.1, 500);
  const ambient = new AmbientLight(0xffffff, 1.5);
  const sun = new DirectionalLight(0xffffff, 2.2);
  sun.position.set(4, 9, 6);
  scene.add(ambient, sun);

  const light = () => {
    ambient.color = new Color(dark.matches ? 0x9aa6ff : 0xffffff);
    ambient.intensity = dark.matches ? 1.1 : 1.5;
    sun.intensity = dark.matches ? 1.3 : 2.2;
    draw();
  };
  let seconds = 0, last = 0, request = 0, visible = true;
  const draw = () => {
    if (!host.clientWidth) return;
    frame(seconds);
    renderer.render(scene, camera);
  };
  const tick = (now) => {
    // Quay lại tab sau một giờ thì cảnh đi tiếp, không nhảy cóc một giờ.
    seconds += Math.min((now - last) / 1000, 0.1);
    last = now;
    draw();
    request = requestAnimationFrame(tick);
  };
  const run = () => {
    cancelAnimationFrame(request);
    if (moving && visible) request = requestAnimationFrame((now) => ((last = now), tick(now)));
  };
  const resize = new ResizeObserver(() => {
    const { clientWidth, clientHeight } = renderer.domElement.parentElement ?? host;
    if (!clientWidth || !clientHeight) return;
    renderer.setSize(clientWidth, clientHeight, false);
    camera.aspect = clientWidth / clientHeight;
    fit();
    camera.updateProjectionMatrix();
    draw();
  });
  const watch = new IntersectionObserver(([entry]) => ((visible = entry.isIntersecting), run()));

  return {
    scene, camera, draw,
    get triangles() { return renderer.info.render.triangles; },
    canvas: renderer.domElement,
    start(box) {
      box.prepend(renderer.domElement);
      resize.observe(box);
      watch.observe(box);
      dark.addEventListener("change", light);
      light();
      run();
    },
    stop() {
      moving = false;
      cancelAnimationFrame(request);
      resize.disconnect();
      watch.disconnect();
      dark.removeEventListener("change", light);
      scene.traverse((object) => {
        object.geometry?.dispose();
        object.material?.dispose();
      });
      renderer.dispose();
      // Trình duyệt chỉ cho một số ít ngữ cảnh WebGL, nên phải trả lại ngay.
      renderer.forceContextLoss();
      renderer.domElement.remove();
    },
  };
}
