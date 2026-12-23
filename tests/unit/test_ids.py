import time
import uuid
from itertools import pairwise

from blackvariant.ids import uuid7


def test_version_and_variant() -> None:
    value = uuid7()
    assert value.version == 7
    assert value.variant == uuid.RFC_4122


def test_timestamp_encodes_current_time() -> None:
    before_ms = time.time_ns() // 1_000_000
    value = uuid7()
    after_ms = time.time_ns() // 1_000_000
    encoded_ms = value.int >> 80
    assert before_ms - 1 <= encoded_ms <= after_ms + 1


def test_ids_are_strictly_increasing_within_process() -> None:
    values = [uuid7() for _ in range(2000)]
    assert all(left < right for left, right in pairwise(values))
    assert len(set(values)) == len(values)


def test_ids_are_unique_across_threads() -> None:
    from concurrent.futures import ThreadPoolExecutor

    with ThreadPoolExecutor(max_workers=8) as pool:
        values = list(pool.map(lambda _: uuid7(), range(500)))
    assert len(set(values)) == 500
