"""Đỏ nếu tỉ lệ lỗi cấy tự động (mutant) bị test phát hiện thấp hơn ngưỡng."""

import json
import sys
from pathlib import Path


def main(stats_file: str, minimum: str) -> int:
    stats = json.loads(Path(stats_file).read_text(encoding="utf-8"))
    total = stats["total"]
    caught = stats["killed"] + stats["timeout"]
    score = 100 * caught / total if total else 0.0
    print(f"{caught}/{total} mutant bị phát hiện ({score:.1f}%), cần {minimum}%")
    return int(score < float(minimum))


if __name__ == "__main__":
    raise SystemExit(main(*sys.argv[1:3]))
