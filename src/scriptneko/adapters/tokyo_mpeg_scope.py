# SPDX-License-Identifier: GPL-3.0-only
"""Bounded lazy loading of one reviewed Tokyo Babel geometry table."""
from array import array
from base64 import b85decode
from binascii import Error as DecodeError
from hashlib import sha256
from importlib import import_module
from sys import byteorder
from zlib import decompressobj, error as ZlibError

from scriptneko.game_assets.contracts import GameAssetError

from .tokyo_mpeg_scope_index import MOVIES


def geometry(name):
    stock = MOVIES[name]
    module = import_module("._tokyo_mpeg_scope_" + stock["module"], __package__)
    try:
        packed = b85decode(module.BODY)
        if sha256(packed).hexdigest() != stock["body_sha256"]:
            raise ValueError("compressed scope hash")
        raw = decompressobj()
        expected = 4 * (2 * stock["range_count"] + stock["header_count"])
        payload = raw.decompress(packed, expected + 1)
        if len(payload) != expected or not raw.eof or raw.unused_data or raw.unconsumed_tail:
            raise ValueError("scope extent")
        words = array("I")
        if words.itemsize != 4:
            raise ValueError("scope integer width")
        words.frombytes(payload)
        if byteorder == "big":
            words.byteswap()
        count = stock["range_count"]
        ranges, headers = [], []
        cursor = 0
        for i in range(0, 2 * count, 2):
            first = cursor + words[i]
            cursor = first + words[i + 1]
            if not first < cursor <= stock["size"]:
                raise ValueError("invalid picture extent")
            ranges.append((first, cursor))
        cursor = 0
        for delta in words[2 * count:]:
            cursor += delta
            if not delta or cursor >= stock["size"]:
                raise ValueError("invalid picture header extent")
            headers.append(cursor)
    except (ValueError, DecodeError, ZlibError) as error:
        raise GameAssetError("lineage", "The packaged Tokyo Babel movie scope differs from its reviewed data") from error
    return {**stock, "physical_picture_ranges": ranges, "picture_last_header_byte_mask_f8": headers}
