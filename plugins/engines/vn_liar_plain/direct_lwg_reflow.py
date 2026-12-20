# SPDX-License-Identifier: GPL-3.0-only
"""Reflow the exact dense 9002 LWG without creating an oversized appended intermediate."""

from collections.abc import Mapping
from hashlib import sha256

from . import lwg, wcg
from scriptneko.sdk import ImageDocument, decode_png_rgba


STOCK = 'bd2d590c229852777993d47d24ca7736da789b23f79f25c0d0e8c4b504171731'


def stock_slots(raw):
    payload,layers = lwg.inspect(raw)
    ordered = tuple(sorted(layers,key=lambda layer:layer.start))
    if sha256(raw).hexdigest()!=STOCK or len(ordered)!=81 or len(ordered)!=lwg.HEADER.unpack_from(raw)[3]:
        wcg.fail('source','Dense LWG reflow requires the verified fully native 81-layer source')
    cursor = payload
    for layer in ordered:
        if layer.start != cursor:
            wcg.fail('layout','Dense LWG has noncanonical stock layer placement')
        cursor += layer.size
    if cursor != len(raw):
        wcg.fail('layout','Dense LWG has data outside the verified layer directory')
    return payload,ordered


def encode_layer(original, width, height, rgba):
    old_width,old_height,old,hints = wcg.unpack(original,embedded=True)
    if (width,height)!=(old_width,old_height):
        wcg.fail('geometry','Dense LWG edits must retain native layer dimensions')
    if rgba == old:
        return original
    return wcg.pack(width,height,rgba,hints,magic=original[:8])


def reflow(raw, replacements):
    payload,slots = stock_slots(raw)
    if set(replacements)-{lwg.frame_key(layer) for layer in slots}:
        wcg.fail('key','Dense LWG replacement names a missing layer')
    parts = []
    header = bytearray(raw[:payload])
    cursor = 0
    for layer in slots:
        frame_id = lwg.frame_key(layer)
        stock = raw[layer.start:layer.start+layer.size]
        candidate = replacements.get(frame_id,stock)
        if type(candidate) is not bytes or candidate[:8]!=stock[:8]:
            wcg.fail('layout','Dense LWG replacement must use the exact native WCG header')
        if candidate is not stock:
            old_w,old_h,_,old_hints = wcg.unpack(stock,embedded=True)
            new_w,new_h,_,new_hints = wcg.unpack(candidate,embedded=True)
            if (old_w,old_h,old_hints)!=(new_w,new_h,new_hints):
                wcg.fail('metadata','Dense LWG replacement altered native WCG geometry or hints')
        lwg.U32.pack_into(header,layer.record+9,cursor)
        lwg.U32.pack_into(header,layer.record+13,len(candidate))
        cursor += len(candidate)
        if payload+cursor > lwg.LIMIT:
            wcg.fail('limit','Dense LWG result exceeds its native byte bound')
        parts.append(candidate)
    lwg.U32.pack_into(header,payload-4,cursor)
    return b''.join([bytes(header),*parts])


def encode_document(codec,document,replacements,config):
    if type(document) is not ImageDocument or not isinstance(replacements,Mapping):
        wcg.fail('snapshot','Dense LWG rebuild requires its native image snapshot and replacement mapping')
    baseline = codec.decode(document.raw,config)
    if document!=baseline or document.state!=baseline.state:
        wcg.fail('snapshot','Dense LWG source snapshot changed')
    changes = dict(replacements)
    _,slots = stock_slots(document.raw)
    if set(changes)-{lwg.frame_key(layer) for layer in slots}:
        wcg.fail('key','Dense LWG replacement names a missing layer')
    if not changes:
        return document.raw
    native = {}
    for layer in slots:
        frame_id = lwg.frame_key(layer)
        if frame_id in changes:
            width,height,rgba = decode_png_rgba(changes[frame_id])
            native[frame_id] = encode_layer(document.raw[layer.start:layer.start+layer.size],width,height,rgba)
    result = reflow(document.raw,native)
    fresh = codec.decode(result,config)
    expected = {frame.frame_id:decode_png_rgba(changes.get(frame.frame_id,frame.png)) for frame in baseline.frames}
    actual = {frame.frame_id:decode_png_rgba(frame.png) for frame in fresh.frames}
    if actual!=expected:
        wcg.fail('verify','Dense LWG resulting views differ from the approved edits')
    return result
