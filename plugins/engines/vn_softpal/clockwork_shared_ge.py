# SPDX-License-Identifier: GPL-3.0-only
"""Rebase qualified Softpal crops while preserving the complete displayed overlays."""

from collections import defaultdict
from struct import unpack_from

from scriptneko.sdk import GameAssetError

from .graphics import GE, PGD, build_overlay, ge_plane, pgd_plane


def windows(source, records, dependencies, read):
    rectangles = defaultdict(list)
    for overlay, base in dependencies.items():
        extent = records[overlay]
        header = read(source, extent.start, 14)
        if header[:4] != PGD:
            raise GameAssetError('dependency', 'The shared-base member no longer carries a PGD3 header')
        x, y, width, height, channels = unpack_from('<5H', header, 4)
        if not width or not height or channels != 32:
            raise GameAssetError('dependency', 'The shared-base crop geometry differs')
        rectangles[base].append((x, y, x + width, y + height))
    result = {}
    for base, children in rectangles.items():
        extent = records[base]
        header = read(source, extent.start, 40)
        if header[:4] != GE or unpack_from('<H', header, 28) != (3,):
            raise GameAssetError('dependency', 'The expected shared GE mode-3 canvas differs')
        width, height = unpack_from('<2I', header, 12)
        if any(right > width or bottom > height for _, _, right, bottom in children):
            raise GameAssetError('dependency', 'A dependent crop exceeds its shared canvas')
        left = max(row[0] for row in children)
        top = max(row[1] for row in children)
        right = min(row[2] for row in children)
        bottom = min(row[3] for row in children)
        if left < right and top < bottom:
            result[base] = (left, top, right, bottom)
    return result


def shared_planes(old, new, rectangle):
    original, edited = ge_plane(old), ge_plane(new)
    if (old[:32] != new[:32] or original.inner != edited.inner or original.channels != 4 or edited.channels != 4
            or (original.width, original.height) != (edited.width, edited.height)):
        raise GameAssetError('dependency', 'Preserve the original shared GE image layout')
    left, top, right, bottom = rectangle
    pitch = original.width * original.channels
    for y in range(original.height):
        start = y * pitch
        end = start + pitch
        if top <= y < bottom:
            parts = (slice(start, start + left * original.channels), slice(start + right * original.channels, end))
        else:
            parts = (slice(start, end),)
        if any(original.pixels[part] != edited.pixels[part] for part in parts):
            raise GameAssetError('dependency', 'The shared base edit extends beyond the common area of the dependent images')
    return original, edited


def rebase(source, records, dependencies, changes, bases, read):
    for base, rectangle in bases.items():
        base_entry = records[base]
        old = read(source, base_entry.start, base_entry.length)
        replacement, length = changes[base]
        new = read(replacement, 0, length)
        original, edited = shared_planes(old, new, rectangle)
        for overlay, linked_base in dependencies.items():
            if linked_base != base:
                continue
            overlay_entry = records[overlay]
            supported = changes.get(overlay)
            raw = supported if supported is not None else read(source, overlay_entry.start, overlay_entry.length)
            target = pgd_plane(raw, original)
            rebased = build_overlay(raw, edited, target)
            if pgd_plane(rebased, edited) != target:
                raise GameAssetError('dependency', 'The fresh dependent crop differs from the requested image')
            changes[overlay] = rebased
