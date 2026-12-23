#!/usr/bin/env bash
# Chạy lớp fuzz hai lần trên cùng code. Bộ ca thử phải giống hệt nhau.
set -euo pipefail
cd "$(dirname "$0")/.."
out="$(mktemp -d)"
trap 'rm -rf "$out"' EXIT
# Hai lần chạy cùng lúc để máy bận: thứ gì lén phụ thuộc vào thời gian sẽ lộ ra.
uv sync --locked --quiet --group rawfuzz
pids=()
for i in 1 2; do
  # Môi trường của mỗi lần dài ngắn khác nhau, giống như máy bạn và máy CI.
  PADDING="$(printf "%$((i * 700))s" "")" scripts/gate.sh fuzz >"$out/log$i" 2>&1 &
  pids+=($!)
done
for i in 1 2; do
  if ! wait "${pids[$((i - 1))]}"; then
    cat "$out/log$i"
    exit 1
  fi
  grep 'dấu vân tay' "$out/log$i" >"$out/$i"
done
if ! diff "$out/1" "$out/2"; then
  echo "Gate KHÔNG lặp lại được: hai lần chạy sinh ra ca thử khác nhau." >&2
  exit 1
fi
cat "$out/1"
echo "Hai lần chạy giống hệt nhau."
