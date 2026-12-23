#!/usr/bin/env bash
# Đóng gói phần Three.js mà app dùng thành một file. Chỉ chạy khi nâng phiên bản hoặc cần thêm lớp.
# Kết quả nằm trong repo, nên Docker và CI không cần Node. Test so hash để biết file không bị sửa tay.
set -euo pipefail
THREE=0.188.0 ESBUILD=0.28.2
out="$(cd "$(dirname "$0")/.." && pwd)/src/systhink/web/static/3d/three-$THREE.min.js"
work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT
cd "$work"
npm init -y >/dev/null
npm install --silent --ignore-scripts --save-exact "three@$THREE" "esbuild@$ESBUILD" "@esbuild/linux-x64@$ESBUILD"
cat >entry.js <<'JS'
export {
  AmbientLight, BackSide, BufferGeometry, CatmullRomCurve3, Color, ConeGeometry, CylinderGeometry,
  DataTexture, DirectionalLight, DoubleSide, Float32BufferAttribute, Group, IcosahedronGeometry,
  InstancedMesh, LatheGeometry, Mesh, MeshBasicMaterial, MeshToonMaterial, NearestFilter,
  Object3D, PerspectiveCamera, PlaneGeometry, QuadraticBezierCurve3, RedFormat, Scene,
  SphereGeometry, TorusGeometry, TubeGeometry, Vector2, Vector3, WebGLRenderer,
} from "three";
JS
node_modules/@esbuild/linux-x64/bin/esbuild entry.js --bundle --minify --format=esm \
  --target=es2022 --legal-comments=eof --outfile="$out"
sha256sum "$out"
