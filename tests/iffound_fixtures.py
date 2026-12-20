"""Synthetic Unity fixtures for the If Found EN package; no game data."""
from io import BytesIO
import struct

from tests.test_rewrite_unity_serialized import fixture, texture
from plugins.vn_unity_container.serialized import SerializedArchiveCodec, VARIANT as SERIALIZED

RESOURCE = "iffound_Data/resources.assets.resS"
TEXT_CONFIG = {"variant": SERIALIZED, "unity_version": "2019.3.13f1"}


def string(text):
    raw = text.encode("utf8")
    return struct.pack("<i", len(raw)) + raw + b"\0" * (-len(raw) % 4)


def loca_fixture(locale="en"):
    values = ["A made up line", "[wait] unseen", "", "Another line"]
    return bytes(range(28)) + string(locale) + struct.pack("<i", len(values)) + b"".join(map(string, values))


def owned():
    pixels = bytes(range(16))
    image = texture(streamed=True, resource=RESOURCE, unity_version="2019.3.13f1", pixels=pixels)
    asset, _, _ = fixture([(695, 114, loca_fixture("en")), (696, 114, loca_fixture("pl")),
                           (697, 28, image), (698, 1, b"owned opaque")], version=21, unity_version="2019.3.13f1")
    return asset, b"GAP" + pixels + b"owned tail"


def member_bytes(asset, path_id):
    codec = SerializedArchiveCodec()
    source = BytesIO(asset)
    index = codec.inspect(source, TEXT_CONFIG)
    member = next(m for m in index.members if m.state.path_id == path_id)
    out = BytesIO()
    codec.read_member(source, index, member.key, out, TEXT_CONFIG)
    return out.getvalue()
