"""Dấu vân tay của bộ ca thử. Hai lần chạy cùng commit phải in ra giống hệt nhau."""

import os
from hashlib import sha256
from itertools import count

EVERY = int(os.environ.get("FINGERPRINT_EVERY", "10000"))
_digest = sha256()
_counter = count(1)


def seen(target: str, data: bytes) -> None:
    _digest.update(len(data).to_bytes(4) + data)
    number = next(_counter)
    if number % EVERY == 0:
        print(f"dấu vân tay {target} sau {number} ca: {_digest.hexdigest()[:16]}", flush=True)
