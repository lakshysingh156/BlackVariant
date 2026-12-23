"""UUIDv7 identifiers (RFC 9562) used as primary keys across the system.

Layout: 48-bit Unix millisecond timestamp, 4-bit version (7), 12-bit monotonic
sequence, 2-bit variant (10), 62-bit random. The sequence keeps ids generated in
the same millisecond strictly increasing within one process.
"""

import os
import threading
import time
import uuid

_MAX_SEQUENCE = 0x0FFF

_lock = threading.Lock()
_last_ms = -1
_last_sequence = -1


def uuid7() -> uuid.UUID:
    global _last_ms, _last_sequence

    with _lock:
        now_ms = time.time_ns() // 1_000_000
        if now_ms > _last_ms:
            _last_ms = now_ms
            _last_sequence = int.from_bytes(os.urandom(2), "big") & 0x0FFF
        else:
            sequence = _last_sequence + 1
            if sequence > _MAX_SEQUENCE:
                # Sequence exhausted within this millisecond: borrow the next one.
                _last_ms += 1
                sequence = 0
            _last_sequence = sequence
        timestamp_ms = _last_ms
        sequence_bits = _last_sequence

    value = (timestamp_ms & 0xFFFFFFFFFFFF) << 80
    value |= 0x7 << 76
    value |= sequence_bits << 64
    value |= 0b10 << 62
    value |= int.from_bytes(os.urandom(8), "big") & 0x3FFFFFFFFFFFFFFF
    return uuid.UUID(int=value)
