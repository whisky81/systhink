#!/usr/bin/env bash
# Gate: cùng một commit thì luôn cùng một kết quả. CI và máy bạn chạy đúng file này.
#   scripts/gate.sh            chạy cả chín lớp
#   scripts/gate.sh unit       chạy một lớp: static | security | codeql | unit | integration | postgres
#                              | fuzz | screens | e2e
#   scripts/gate.sh fuzz:text  chạy một phần của fuzz: requests | sequences | text | markdown | import
#   scripts/gate.sh security:rules  chạy một phần của security: rules | tests
#   scripts/gate.sh screens:de  soi một ngôn ngữ, hoặc screens:colours để soi mọi bộ màu
set -euo pipefail
cd "$(dirname "$0")/.."
export PYTHONHASHSEED=0 TZ=UTC LC_ALL=C.UTF-8 SYSTHINK_HYPOTHESIS=gate

POSTGRES_IMAGE=postgres:18-alpine@sha256:8b91ad9fee480dd9c050dd82285299bd6922db2a7cf19afb00fdb936ec561ce5

run() { uv run --locked "$@"; }

static() {
  uv lock --check
  run ruff format --check .
  run ruff check .
  run mypy
  run lint-imports --no-logo
  run python scripts/words.py check
  # Lỗi cấy trỏ vào code đã đổi thì biết ngay ở đây, thay vì sau 20 phút.
  run python scripts/prove_gate.py --anchors
}

# Mỗi phần nhìn thấy một kiểu lỗ hổng khác nhau. Xem docs/security.md.
security() {
  if [[ $# -gt 0 ]]; then "security_$1"; else
    security_rules
    security_tests
  fi
}

security_rules() {
  run python scripts/security.py
  # Đọc workflow như kẻ phá: quyền thừa, lệnh ghép từ chữ của người lạ, khóa bị để lại trên máy.
  run zizmor --offline --persona=auditor --quiet .github
}

security_tests() {
  run pytest tests/security --allow-hosts=127.0.0.1 --allow-unix-socket
}

codeql() {
  if [[ "$(uname -sm)" != "Linux x86_64" ]]; then
    echo "Bản CodeQL đã ghim cần Linux x86_64 (WSL cũng được). Lớp codeql KHÔNG chạy được ở đây." >&2
    return 1
  fi
  run python scripts/codeql.py
}

unit() {
  # Chỉ đo domain, và chỉ tính những dòng được unit test chạm tới.
  run pytest tests/unit --disable-socket \
    --cov=systhink.domain --cov-branch --cov-report=term-missing --cov-fail-under=100
}

integration() {
  # Test client của FastAPI cần socket nội bộ của event loop, nên chỉ chặn đường ra ngoài.
  run pytest tests/integration --allow-hosts=127.0.0.1 --allow-unix-socket
}

# Cùng bộ test của lớp integration và cùng request của lớp fuzz, nhưng trên Postgres như ở Vercel.
postgres() {
  local name="systhink-postgres-$$" port status=0
  docker run -d --name "$name" -e POSTGRES_PASSWORD=gate -p 127.0.0.1::5432 \
    --tmpfs /var/lib/postgresql "$POSTGRES_IMAGE" -c fsync=off -c max_connections=300 >/dev/null
  # shellcheck disable=SC2064
  trap "docker rm -f '$name' >/dev/null" EXIT
  # -h: lúc khởi tạo, Postgres chạy tạm một bản chỉ nghe ở socket. Bản đó chưa tính là sẵn sàng.
  timeout 60 bash -c "until docker exec '$name' pg_isready -q -h 127.0.0.1; do sleep 0.3; done"
  port="$(docker port "$name" 5432/tcp | cut -d: -f2)"
  export SYSTHINK_TEST_POSTGRES="postgresql://postgres:gate@127.0.0.1:$port/postgres"
  together postgres_app postgres_requests || status=$?
  return "$status"
}

postgres_app() {
  run pytest tests/integration/test_{access,journal,maps,moving,notebook,trips,web,simulate}.py \
    --allow-hosts=127.0.0.1 --allow-unix-socket
}

postgres_requests() {
  run pytest tests/fuzz/test_api.py --allow-hosts=127.0.0.1 --allow-unix-socket
}

fuzz() {
  if [[ "$(uname -sm)" != "Linux x86_64" ]]; then
    echo "Fuzz byte thô cần Linux x86_64 (WSL cũng được). Lớp fuzz KHÔNG chạy được ở đây." >&2
    return 1
  fi
  uv sync --locked --quiet --group rawfuzz
  if [[ $# -gt 0 ]]; then "fuzz_$1"; else
    together fuzz_requests fuzz_sequences fuzz_text fuzz_markdown fuzz_import
  fi
}

fuzz_text() { raw_fuzz text 50000; }
fuzz_markdown() { raw_fuzz markdown 10000; }
fuzz_import() { raw_fuzz import 20000; }

fuzz_requests() {
  run --group rawfuzz pytest tests/fuzz/test_api.py --allow-hosts=127.0.0.1 --allow-unix-socket
}

fuzz_sequences() {
  run --group rawfuzz pytest tests/fuzz --ignore=tests/fuzz/test_api.py \
    --allow-hosts=127.0.0.1 --allow-unix-socket
}

# Chạy các phần độc lập cùng lúc, rồi in kết quả theo đúng thứ tự đã khai báo.
together() {
  local logs part pids=() status=0
  logs="$(mktemp -d)"
  for part in "$@"; do
    $part >"$logs/${#pids[@]}" 2>&1 &
    pids+=($!)
  done
  for part in "${!pids[@]}"; do
    wait "${pids[$part]}" || status=1
    cat "$logs/$part"
  done
  rm -rf "$logs"
  return "$status"
}

raw_fuzz() {
  local corpus status=0
  corpus="$(mktemp -d /tmp/systhink-corpus-XXXXXX)"
  cp "tests/fuzz/corpus/$1/"* "$corpus"
  # libFuzzer nhận diện nhánh theo địa chỉ bộ nhớ, nên địa chỉ cũng phải lặp lại được:
  #   setarch -R  tắt ASLR, thứ xếp lại bộ nhớ mỗi lần chạy
  #   env -i      biến môi trường nằm trên stack, nên máy có biến dài hơn sẽ sinh ra ca khác
  # -runs dừng theo số ca, -seed cố định. Không dùng -max_total_time vì phụ thuộc tốc độ máy.
  # -reload=0: mặc định libFuzzer đọc lại corpus sau mỗi giây, nên máy bận sinh ra bộ ca khác.
  env -i PYTHONHASHSEED=0 TZ=UTC LC_ALL=C.UTF-8 \
    setarch -R .venv/bin/python "tests/fuzz/fuzz_$1.py" \
    -seed=1 -reload=0 -runs="$2" -max_len=1024 -artifact_prefix="$corpus/" "$corpus" || status=$?
  rm -rf "$corpus"
  return "$status"
}

# Mọi trạng thái của mọi trang: vừa màn hình, và đọc được dưới mọi bộ màu.
screens() {
  if [[ $# -gt 0 ]]; then look_at "$1"; else
    together "look_at 1/4" "look_at 2/4" "look_at 3/4" "look_at 4/4"
  fi
}

look_at() {
  SYSTHINK_SCREENS="$1" run --group e2e pytest tests/e2e/test_screens.py
}

e2e() {
  local image="${SYSTHINK_IMAGE:-systhink:gate}" name="systhink-gate-$$" port status=0
  # shellcheck disable=SC2086
  docker build ${DOCKER_BUILD_ARGS:-} -t "$image" .
  docker run -d --name "$name" -p 127.0.0.1::8000 "$image" >/dev/null
  # shellcheck disable=SC2064
  trap "docker rm -f '$name' >/dev/null" EXIT
  port="$(docker port "$name" 8000/tcp | cut -d: -f2)"
  if ! curl -fsS --retry 30 --retry-delay 1 --retry-all-errors "http://127.0.0.1:$port/healthz" -o /dev/null; then
    docker logs "$name"
    return 1
  fi
  # shellcheck disable=SC2086
  # Bản chạy trên máy chủ dùng đúng image vừa build.
  SYSTHINK_IMAGE="$image" run --group e2e pytest tests/e2e --ignore=tests/e2e/test_screens.py --base-url "http://127.0.0.1:$port" ${E2E_ARGS:-} || status=$?
  return "$status"
}

if [[ $# -eq 0 ]]; then
  set -- static security codeql unit integration postgres fuzz screens e2e
fi
for layer in "$@"; do
  case "$layer" in
    static | security | codeql | unit | integration | postgres | fuzz | screens | e2e) ;;
    security:rules | security:tests | screens:*) ;;
    fuzz:requests | fuzz:sequences | fuzz:text | fuzz:markdown | fuzz:import) ;;
    *) echo "Không có lớp '$layer'." >&2; exit 2 ;;
  esac
  echo "=== $layer"
  # "fuzz:text" thành lời gọi: fuzz text
  # shellcheck disable=SC2086
  ${layer/:/ }
done
echo "=== Gate xanh: $*"
