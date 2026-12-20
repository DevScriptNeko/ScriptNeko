# SPDX-License-Identifier: GPL-3.0-only
"""Preserve native LZF tokens that still describe an edited MGR frame."""

from .mgr import MAX_NATIVE, PropellerMgr, fail, pack_literals


def stock_repack(stock,target):
    if type(stock) is not bytes or type(target) is not bytes or not 54<=len(target)<=MAX_NATIVE:
        fail('limit','Stock LZF rewriting requires bounded immutable frame bytes')
    if not stock or len(stock)>MAX_NATIVE:
        fail('limit','Stock LZF token stream exceeds its byte budget')
    input_size,output_size = len(stock),len(target)
    consumed,written = 0,0
    output = bytearray()
    while consumed<input_size:
        token = consumed
        control = stock[consumed]
        consumed += 1
        if control<32:
            length = control+1
            if consumed+length>input_size or written+length>output_size:
                fail('layout','Stock literal crosses its native LZF extent')
            output.append(control)
            output.extend(target[written:written+length])
            consumed += length
        else:
            length = control>>5
            if length==7:
                if consumed==input_size:
                    fail('truncated','Stock LZF extended length is missing')
                length += stock[consumed]
                consumed += 1
            if consumed==input_size:
                fail('truncated','Stock LZF distance is missing')
            distance = ((control&31)<<8)+stock[consumed]+1
            consumed += 1
            length += 2
            if distance>written or written+length>output_size:
                fail('layout','Stock LZF distance or repeated span exceeds its bounds')
            desired = target[written:written+length]
            source = written-distance
            if desired==target[source:source+length]:
                output.extend(stock[token:consumed])
            else:
                output.extend(pack_literals(desired))
        written += length
    if written!=output_size:
        fail('layout','Stock LZF tokens did not describe the complete edited frame extent')
    literal_bound = output_size+(output_size+31)//32
    return bytes(output) if len(output)<=literal_bound else pack_literals(target)


class CompactStockMgr(PropellerMgr):
    codec_id = 'vn_propeller_plain:mgr-compact-stock'
    pack_frame = staticmethod(stock_repack)


from .large_mgr import PropellerLargeMgr


class CompactLargeStockMgr(PropellerLargeMgr):
    codec_id = 'vn_propeller_plain:mgr-large-compact-stock'
    pack_frame = staticmethod(stock_repack)
