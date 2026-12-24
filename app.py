"""Điểm vào cho Vercel. Vercel tìm một biến tên app trong file này. Nơi khác dùng build()."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent / "src"))

from systhink.web.main import build

app = build()
