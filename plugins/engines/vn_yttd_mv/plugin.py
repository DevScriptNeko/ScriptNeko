# SPDX-License-Identifier: GPL-3.0-only
"""RPG Maker MV event messages in plain Japanese JSON. No script execution."""
import json
import re
from collections.abc import Mapping

from scriptneko.sdk import (
    Document, FormatError, RasterImageCodec, SingleFileArchiveCodec, Unit,
)

CFG = {"variant": "yttd-ja-v1"}
MAX_BYTES = 16 * 1024**2
COMMAND = re.compile(rb'\{"code":(?:401|405|102|402),')
CONTROL = re.compile(r'\\(?:[A-Za-z]+(?:\[[^\]\r\n]*\]|<[^>\r\n]*>)?|.|$)|[\x00-\x1f]|<[^<>\r\n]+>|[%][0-9]+')
LABEL = re.compile(r'NameBoxSet ((?:\\[Cc]\[\d+\])?[\w・ーァ-ヶ一-龯ぁ-ん（）]+)')


def require(ok):
    if not ok:
        raise FormatError("layout", "Unexpected RPG Maker message data or changed control sequence")


def fields(pairs):
    item = dict(pairs)
    require(len(item) == len(pairs))
    return item


def encode(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode("utf-8")


def events(root):
    if type(root) is list:
        for index, event in enumerate(root):
            if event is not None:
                yield f"c{index}", event["list"]
    else:
        for index, event in enumerate(root["events"]):
            if event is not None:
                for page, data in enumerate(event["pages"]):
                    yield f"e{index}.p{page}", data["list"]


def role(previous, indent):
    if not previous or previous["code"] != 356 or previous["indent"] != indent:
        return None
    match = LABEL.fullmatch(previous["parameters"][0])
    if not match:
        return None
    return re.sub(r'^\\[Cc]\[\d+\]', '', match[1])


def scan(raw):
    root = json.loads(raw.decode("utf-8"), object_pairs_hook=fields)
    offsets = iter(COMMAND.finditer(raw))
    result, spans = [], []

    def add(key, text, actor, start):
        require(type(text) is str and not any(ch in text for ch in "\0\r\n"))
        if text.strip():
            result.append(Unit(key, text, speaker=actor, order=len(result)))
            spans.append((start, start + len(encode(text)), key))

    for prefix, commands in events(root):
        previous, actor = None, None
        branches = {}
        for pos, command in enumerate(commands):
            code, indent, args = command["code"], command["indent"], command["parameters"]
            require(type(code) is int and type(indent) is int and type(args) is list)
            key = f"{prefix}.m{pos}"
            if code == 101:
                actor = role(previous, indent)
            if code == 404:
                require(not branches.pop(indent, None))
            if code in (401, 405, 102, 402):
                match = next(offsets, None)
                require(match and raw.startswith(encode(command), match.start()))
                anchor = raw.index(b'"parameters":[', match.start()) + len(b'"parameters":[')
                if code in (401, 405):
                    require(len(args) == 1 and previous and previous["indent"] == indent)
                    require(previous["code"] in (code, code - 300))
                    add(key, args[0], actor if code == 401 else None, anchor)
                elif code == 102:
                    require(indent not in branches and type(args[0]) is list)
                    branches[indent] = {}
                    start = anchor + 1
                    for number, text in enumerate(args[0]):
                        uid = f"{key}.o{number}"
                        add(uid, text, None, start)
                        branches[indent][number] = (text, uid)
                        start += len(encode(text)) + 1
                else:
                    require(len(args) == 2 and type(args[0]) is int)
                    text, uid = branches[indent].pop(args[0])
                    require(args[1] == text)
                    if text.strip():
                        start = anchor + len(encode(args[0])) + 1
                        spans.append((start, start + len(encode(text)), uid))
            previous = command
        require(not branches)
    require(next(offsets, None) is None)
    lookup = {u.key: u.source for u in result}
    require(len(lookup) == len(result))
    end = 0
    for start, stop, key in spans:
        require(start >= end and raw[start:stop] == encode(lookup[key]))
        end = stop
    return tuple(result), tuple(spans)


class Messages:
    format_id = "vn_yttd_mv:events"
    api_version = 1
    version = "1.0.0"

    def validate_config(self, config):
        require(isinstance(config, Mapping) and dict(config) == CFG)

    def parse(self, raw, config):
        self.validate_config(config)
        require(type(raw) is bytes and 0 < len(raw) <= MAX_BYTES)
        try:
            units, spans = scan(raw)
        except (ValueError, KeyError, TypeError, RecursionError, IndexError, UnicodeError) as err:
            raise FormatError("layout", "Malformed event data") from err
        return Document(self.format_id, raw, units, spans)

    def render(self, document, translations, config):
        require(type(document) is Document and isinstance(translations, Mapping))
        original = self.parse(document.raw, config)
        require(original == document and original.state == document.state)
        values = {u.key: u.source for u in original.units}
        updates = dict(translations)
        require(len(updates) == len(translations) and updates.keys() <= values.keys())
        changes = {}
        for key, text in updates.items():
            source = values[key]
            require(type(text) is str and text.strip() and len(text) <= 65536)
            require(CONTROL.findall(text) == CONTROL.findall(source))
            if text != source:
                try:
                    changes[key] = encode(text)
                except UnicodeError as err:
                    raise FormatError("encoding", "Invalid Unicode") from err
        if not changes:
            return document.raw
        output, at = bytearray(), 0
        for start, end, key in original.state:
            if key in changes:
                require(len(output) + start - at + len(changes[key]) <= MAX_BYTES)
                output.extend(original.raw[at:start])
                output.extend(changes[key])
                at = end
        output.extend(original.raw[at:])
        result = bytes(output)
        check = self.parse(result, config)
        require([(u.key, u.source, u.speaker) for u in check.units] ==
                [(u.key, updates.get(u.key, u.source), u.speaker) for u in original.units])
        return result


def setup(context):
    context.register_archive_codec(SingleFileArchiveCodec("vn_yttd_mv:loose"))
    context.register_image_codec(RasterImageCodec("vn_yttd_mv:png"))
    context.register_format(Messages())
