# SPDX-License-Identifier: GPL-3.0-only
"""Rebuild an XFL into a separate stream, reusing a member's own space when possible."""

from collections.abc import Mapping
from dataclasses import dataclass
from hashlib import sha256
from struct import pack_into
from typing import BinaryIO

from . import xfl


@dataclass(frozen=True)
class Placement:
    position: int
    size: int
    content: BinaryIO
    digest: bytes


def plan(codec, original, index, replacements, output):
    state = index.state
    metadata = bytearray(state.metadata)
    at_end = state.length
    fitting, appended = [], []
    for key, content in replacements.items():
        member = index.member(key)
        if xfl.aliases(original, content) or xfl.aliases(output, content):
            xfl.fail('stream', 'XFL replacement aliases another native stream')
        size = xfl.extent(content)
        if not 0 < size <= xfl.MAX_MEMBER:
            xfl.fail('limit', 'XFL replacement exceeds the native member bounds')
        digest = codec.transfer(content, 0, size)
        previous = member.state.position
        if size == member.size and digest == codec.transfer(original, previous, size):
            continue
        if size <= member.size:
            fitting.append(Placement(previous, size, content, digest))
            position = previous
        else:
            position = at_end
            at_end += size
            if at_end > xfl.MAX_SOURCE:
                xfl.fail('limit', 'XFL rebuilt archive exceeds its native extent')
            appended.append(Placement(position, size, content, digest))
        pack_into('<II', metadata, member.state.record + 32, position - len(metadata), size)
    return bytes(metadata), sorted(fitting, key=lambda member: member.position), appended


def stream_stock(codec, source, start, end, digest, output=None):
    while start < end:
        codec.check()
        block = xfl.read(source, start, min(xfl.CHUNK, end - start))
        digest.update(block)
        if output is not None:
            xfl.emit(output, block)
        start += len(block)


def transfer_placement(codec, output, placement):
    if output.tell() != placement.position:
        xfl.fail('layout', 'XFL replacement position does not match the output cursor')
    if codec.transfer(placement.content, 0, placement.size, output) != placement.digest:
        xfl.fail('conflict', 'XFL replacement changed during output')
    if xfl.extent(placement.content) != placement.size:
        xfl.fail('conflict', 'XFL replacement size changed during output')


def rebuild(codec, original, index, replacements, output, config):
    if not isinstance(replacements, Mapping) or xfl.aliases(original, output) or xfl.extent(output):
        xfl.fail('stream', 'XFL needs a replacement mapping and an empty independent output')
    checked = codec.checked(original, index, config)
    metadata, fitting, appended = plan(codec, original, checked, replacements, output)
    body = len(metadata)
    length = checked.state.length
    initial = codec.transfer(original, body, length - body)
    codec.checked(original, checked, config)
    xfl.emit(output, metadata)
    copied_stock = sha256()
    cursor = body
    for placement in fitting:
        stream_stock(codec, original, cursor, placement.position, copied_stock, output)
        transfer_placement(codec, output, placement)
        cursor = placement.position + placement.size
        stream_stock(codec, original, placement.position, cursor, copied_stock)
    stream_stock(codec, original, cursor, length, copied_stock, output)
    if copied_stock.digest() != initial:
        xfl.fail('conflict', 'XFL original changed during compact rebuild')
    for placement in appended:
        transfer_placement(codec, output, placement)
    codec.checked(original, checked, config)
