# SPDX-License-Identifier: GPL-3.0-only
"""Keep fitting edited WCG layers at their original offsets in an LWG bundle."""

from . import lwg, wcg


def compact(stock, appended):
    if stock == appended:
        return stock
    old_payload, old_layers = lwg.inspect(stock)
    new_payload, new_layers = lwg.inspect(appended)
    if old_payload != new_payload or len(old_layers) != len(new_layers) or stock[old_payload:] != appended[new_payload:len(stock)]:
        wcg.fail('layout', 'Compact LWG needs an intact original body and native directory')
    allowed_header = bytearray(stock[:old_payload])
    allowed_header[-4:] = appended[new_payload - 4:new_payload]
    changed = []
    for before, after in zip(old_layers,new_layers,strict=True):
        if (before.ordinal,before.record)!=(after.ordinal,after.record):
            wcg.fail('layout', 'Compact LWG requires stable native layer order')
        if before == after:
            continue
        if after.start < len(stock):
            wcg.fail('layout', 'Expected appended LWG layer changes from the established codec')
        offset = before.record + 9
        allowed_header[offset:offset + 8] = appended[offset:offset + 8]
        changed.append((before,after))
    if bytes(allowed_header)!=appended[:new_payload] or not changed:
        wcg.fail('layout', 'Unexpected metadata changes in appended LWG source')
    append_cursor = len(stock)
    for _, after in sorted(changed,key=lambda pair: pair[1].start):
        if after.start != append_cursor:
            wcg.fail('layout', 'Unexpected gap or unrelated appended bytes in LWG source')
        append_cursor += after.size
    if append_cursor != len(appended):
        wcg.fail('layout', 'LWG appended body has unrelated data')

    result = bytearray(stock)
    for before,after in changed:
        native = appended[after.start:after.start + after.size]
        if after.size <= before.size:
            new_at = before.start
            result[new_at:new_at + after.size] = native
        else:
            new_at = len(result)
            result.extend(native)
        lwg.U32.pack_into(result,before.record + 9,new_at-old_payload)
        lwg.U32.pack_into(result,before.record + 13,after.size)
    lwg.U32.pack_into(result,old_payload-4,len(result)-old_payload)
    return bytes(result)
