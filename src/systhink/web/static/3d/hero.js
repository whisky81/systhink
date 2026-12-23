// Cảnh mở đầu: một hòn đảo có bể nước, hai đảo nhỏ, mây trôi và cánh hoa rơi.
import { InstancedMesh, Object3D, PlaneGeometry, Vector3 } from "./three-0.188.0.min.js";
import { cloud, island, stage, toon } from "./world.js";

const PETALS = 26;

export function build(host, moving) {
  const box = document.createElement("div");
  box.className = "stage";
  const main = island(0, true);
  const side = [island(1, false), island(2, false)];
  side[0].position.set(-5.2, 0.2, -4);
  side[1].position.set(5.4, 0.9, -5);
  const clouds = [0, 1, 2, 3, 4].map((i) => {
    const puff = cloud(i * 7 + 1);
    puff.position.set(0, -1.6 + (i % 3) * 1.1, -4 - i * 1.6);
    return puff;
  });
  const material = toon(0xffc2d6);
  material.side = 2;
  const petals = new InstancedMesh(new PlaneGeometry(0.1, 0.07), material, PETALS);
  const probe = new Object3D();
  const world = stage(host, moving, {
    fit() {
      // Màn hình hẹp thì lùi lại để hai đảo nhỏ không bị cắt mất.
      const back = Math.max(1, 1.5 / world.camera.aspect);
      world.camera.position.set(0, 2.6 * back, 8.6 * back);
      world.camera.lookAt(new Vector3(0, -0.15, 0));
    },
    frame(time) {
      [main, ...side].forEach((group, i) => {
        group.rotation.y = Math.sin(time * 0.2 + i) * 0.22;
        group.position.y = [0, 0.2, 0.9][i] + Math.sin(time * 0.8 + i * 2) * 0.08;
      });
      main.pool.water.position.y = 0.15 + Math.sin(time * 1.6) * 0.025;
      clouds.forEach((c, i) => { c.position.x = ((i * 6.3 + time * (0.12 + i * 0.03)) % 28) - 14; });
      for (let i = 0; i < PETALS; i++) {
        const age = (time * 0.11 + i / PETALS) % 1;
        probe.position.set(-0.8 + Math.sin(i * 2.4) * 1.6 + age * 3 + Math.sin(time + i) * 0.15, 1.2 - age * 3, Math.cos(i * 3.1) * 1.4);
        probe.rotation.set(time + i, time * 0.7 + i * 2, i);
        probe.updateMatrix();
        petals.setMatrixAt(i, probe.matrix);
      }
      petals.instanceMatrix.needsUpdate = true;
    },
  });
  world.scene.add(main, ...side, ...clouds, petals);
  host.prepend(box);
  world.start(box);
  return {
    stop() {
      world.stop();
      box.remove();
    },
  };
}
