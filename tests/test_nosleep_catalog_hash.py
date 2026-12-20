# SPDX-License-Identifier: GPL-3.0-only
"""Owned vectors checked against the separate native SpookyHashV2 reference."""

import pytest
from plugins.vn_unity_container.catalog_hash import fingerprint
from scriptneko.sdk import GameAssetError


@pytest.mark.parametrize(
    "size,expected",
    (
        (192, "fd62e4764fe607094ba7cb3680f162da"),
        (193, "49e5027175aff2697954cd7d7a9e498d"),
        (287, "6711281afc6bf4b1d47b2d48677b1ed3"),
        (288, "4c4550efaba9a8cfb1af930a962be2dc"),
        (289, "7bd8976c1c43f2f9a361b47b07da2983"),
        (4095, "6bb045a8ed1691582c6cc0c34af44c5e"),
        (4096, "cd226054468253ab62a51a4bdc9c5c80"),
        (4097, "0cea3bf64748197e5d01163183bf1367"),
    ),
)
def test_long_fingerprint_matches_independent_native_reference(size, expected):
    raw = bytes((i * 37 + 11) % 256 for i in range(size))
    assert fingerprint(raw) == expected.encode("ascii")


@pytest.mark.parametrize(
    "raw",
    (b"x" * 191, bytearray(b"x" * 192), "not bytes", b"x" * (4 * 1024**2 + 1)),
    ids=("subminimum", "mutable", "not-bytes", "oversize"),
)
def test_only_bounded_immutable_long_catalogue_inputs_are_accepted(raw):
    with pytest.raises(GameAssetError):
        fingerprint(raw)
