# SPDX-License-Identifier: Apache-2.0
"""The slow-file override is disjoint; other shard counts retain their hash."""
import zlib

from tests.g6_shard import SLOW_SHARDS, shard_of


def test_known_slow_files_use_distinct_eight_way_shards():
    assert sorted(SLOW_SHARDS.values()) == list(range(1, 9))
    for name, expected in SLOW_SHARDS.items():
        assert shard_of(name, 8) == expected
        assert shard_of(name, 4) == zlib.crc32(name.encode("utf-8")) % 4 + 1


def test_ordinary_files_keep_one_stable_shard():
    for index in range(100):
        name = f"tests/core/test_fixture_{index}.py"
        assert shard_of(name, 8) == zlib.crc32(name.encode("utf-8")) % 8 + 1
