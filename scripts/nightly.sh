#!/usr/bin/env bash
# Việc ban đêm: explore | mutation | audit. Xem .github/workflows/nightly.yml.
set -euo pipefail
cd "$(dirname "$0")/.."

explore() {
  # Bỏ addopts để pytest-randomly xáo trộn thứ tự test, và để Hypothesis sinh ca mới.
  SYSTHINK_HYPOTHESIS=explore uv run --locked pytest -o addopts="--import-mode=importlib" \
    tests/unit tests/integration tests/fuzz
  local corpus seed="$RANDOM"
  corpus="$(mktemp -d)"
  cp tests/fuzz/corpus/* "$corpus"
  echo "Atheris seed=$seed"
  uv run --locked --group rawfuzz python tests/fuzz/fuzz_text.py \
    -seed="$seed" -runs="${NIGHT_FUZZ_RUNS:-5000000}" -max_len=4096 -print_final_stats=1 "$corpus"
}

mutation() {
  uv run --locked --group nightly mutmut run
  uv run --locked --group nightly mutmut results
  uv run --locked --group nightly mutmut export-cicd-stats
  uv run --locked python scripts/mutation_score.py mutants/mutmut-cicd-stats.json 85
}

audit() {
  local requirements
  requirements="$(mktemp)"
  uv export --locked --no-default-groups --no-emit-project -o "$requirements" >/dev/null
  uv run --locked --group nightly pip-audit --require-hashes --disable-pip -r "$requirements"
}

case "${1:-}" in
  explore | mutation | audit) "$1" ;;
  *) echo "Dùng: scripts/nightly.sh explore|mutation|audit" >&2; exit 2 ;;
esac
