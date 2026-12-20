# SPDX-License-Identifier: GPL-3.0-only
from math import cos, pi, sqrt
import numpy as np
from .wonderful_cbg2 import butterfly, tree
from .cbg1 import fail

def require(ok,message):
    if not ok:
        fail("variant",message)

ZIGZAG = tuple(sorted(range(64),key=lambda index:(
    (index//8+index%8),index//8 if (index//8+index%8)%2 else index%8)))
YCC = np.array(((1.,0.,1.402),(1.,-.34414,-.71414),(1.,1.772,0.)))
BIAS = np.array((-178.956,135.95984,-226.316))

INVERSE_BUTTERFLY = np.linalg.inv(butterfly(np.eye(8,dtype=np.float32),-1).astype(np.float64))
FACTORS = [1]+[sqrt(2)*cos(i*pi/16) for i in range(1,8)]
NORMALIZATION = np.outer(FACTORS,FACTORS)
NORMALIZATION[7,7] = .07612047
MAX_ERROR,MAX_MEAN = 32,12


def codes(count):
    nodes,root,_ = tree([1]*count)
    parents = [(root,'')]
    table = {}
    while parents:
        index,bits = parents.pop()
        node = nodes[index]
        if isinstance(node,int):
            table[node] = bits
        else:
            left,right = node
            parents.extend(((left,bits+'0'),(right,bits+'1')))
    return table


DC,AC = codes(16),codes(176)


def packed(bits,forward_pad=0):
    aligned = ''.join(bits)
    aligned += '0' * ((-len(aligned))%8+forward_pad)
    return int(aligned,2).to_bytes(len(aligned)//8,'big')


def amplitude_bits(number,width):
    if not width:
        return ''
    return format(number if number>=0 else number+(1<<width)-1,f'0{width}b')


def coded_strip(matrix):
    dc,ac = [],[]
    previous = 0
    for block in matrix:
        value = int(block[0])
        delta = value-previous
        previous = value
        width = abs(delta).bit_length()
        require(width in DC,'Edited CBG2 differential colours exceed the supported coding range')
        dc.extend((DC[width],amplitude_bits(delta,width)))
        skipped = 0
        for index in ZIGZAG[1:]:
            value = int(block[index])
            if value==0:
                skipped += 1
                continue
            while skipped>=16:
                skipped -= 16
                ac.append(AC[15])
            width = abs(value).bit_length()
            symbol = (width<<4)|skipped
            require(symbol in AC,'Edited CBG2 colours exceed the supported coefficient alphabet')
            ac.extend((AC[symbol],amplitude_bits(value,width)))
            skipped = 0
        if skipped:
            ac.append(AC[0])
    return packed(dc)+packed(ac,8)
