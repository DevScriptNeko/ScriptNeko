# SPDX-License-Identifier: GPL-3.0-only
"""Shared exact stock reads and C/X anchoring for Root Double SN.BIN."""
from . import delta
from .reader import require
from plugins.vn_yeti_regista_complete_text import sn_text

NAME = 'data/sn.bin'
STOCK_BYTES = 5044371
PROBE = 4096


def stock_copies(original,target):
    # Check for a full target block first so existing stock can be copied
    # directly. Short native carrier anchors also orient stock XOR blocks.
    anchors=[]
    for start in range(0,len(target),delta.BLOCK):
        block=target[start:start+delta.BLOCK]
        exact=original.find(block)
        if exact>=0:
            anchors.append((exact,start,len(block)))
            continue
        for inside in range(0,len(block)-PROBE+1,PROBE):
            offset=original.find(block[inside:inside+PROBE])
            if offset>=0:
                anchors.append((offset,start+inside,PROBE))
                break
    if not anchors:
        # A normal repack is expected to share at least one compressed
        # prefix/code fragment with the declared stock file.
        for start in range(0,len(target)-16+1,32):
            offset=original.find(target[start:start+16])
            if offset>=0:
                return [(offset,start,16)]
    require(anchors,'invalid_outputs')
    return anchors


def read_checked(stream,meta):
    require(stream.seek(0,2)==meta['size'],'source_changed')
    stream.seek(0)
    data=stream.read(meta['size'])
    require(len(data)==meta['size'] and sn_text.digest(data)==meta['sha256'],'source_changed')
    return data
