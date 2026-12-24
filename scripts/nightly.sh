#!/usr/bin/env bash
# Việc ban đêm: explore | repeatable | mutation | audit. Xem .github/workflows/nightly.yml.
set -euo pipefail
cd "$(dirname "$0")/.."

explore() {
  # Bỏ addopts để pytest-randomly xáo trộn thứ tự test, và để Hypothesis sinh ca mới.
  SYSTHINK_HYPOTHESIS=explore uv run --locked pytest -o addopts="--import-mode=importlib" \
    tests/unit tests/integration tests/fuzz
  local corpus target seed="$RANDOM"
  echo "Atheris seed=$seed"
  for target in text markdown import; do
    corpus="$(mktemp -d)"
    cp "tests/fuzz/corpus/$target/"* "$corpus"
    FINGERPRINT_EVERY=1000000 uv run --locked --group rawfuzz python "tests/fuzz/fuzz_$target.py" \
      -seed="$seed" -max_total_time="${NIGHT_FUZZ_SECONDS:-300}" -max_len=4096 \
      -print_final_stats=1 "$corpus"
  done
}

repeatable() { scripts/check_repeatable.sh; }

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
  explore | repeatable | mutation | audit) "$1" ;;
  *) echo "Dùng: scripts/nightly.sh explore|repeatable|mutation|audit" >&2; exit 2 ;;
esac
