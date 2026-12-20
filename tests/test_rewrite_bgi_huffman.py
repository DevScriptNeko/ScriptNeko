# SPDX-License-Identifier: GPL-3.0-only
"""Independent tree/codeword oracles for the CBG byte-transition decoder."""
import random
import unittest

from plugins.vn_bgi.cbg1 import _huffman
from scriptneko.sdk import Cancellation, GameAssetError, PluginError


def make_tree(count, generator, *, deep=False):
    nodes=list(range(count));active=list(range(count))
    while len(active)>1:
        if deep:left,right=active.pop(0),active.pop(0)
        else:
            left=active.pop(generator.randrange(len(active)))
            right=active.pop(generator.randrange(len(active)))
        nodes.append((left,right))
        if deep:active.insert(0,len(nodes)-1)
        else:active.append(len(nodes)-1)
    root=active[0];codes={}
    def walk(node,path):
        if type(nodes[node])is int:codes[nodes[node]]=path
        else:walk(nodes[node][0],path+'0');walk(nodes[node][1],path+'1')
    walk(root,'')
    return nodes,root,codes


def pack(symbols,codes):
    bits=''.join(codes[value]for value in symbols);unused=(-len(bits))%8;bits+='0'*unused
    return bytes(int(bits[n:n+8],2)for n in range(0,len(bits),8)),unused


class BgiHuffmanTests(unittest.TestCase):
    def test_owned_codewords_cross_bytes_deep_states_and_last_byte_overshoot(self):
        generator=random.Random(728104)
        trees=[make_tree(count,generator)for count in (2,3,4,7,16,256)]
        trees.append(make_tree(33,generator,deep=True))
        self.assertEqual(max(map(len,trees[-1][2].values())),32)
        for number,(nodes,root,codes)in enumerate(trees):
            for amount in (1,2,7,16,129):
                symbols=bytes(generator.choice(tuple(codes))for _ in range(amount))
                encoded,_=pack(symbols,codes)
                for padding in range(4):
                    with self.subTest(tree=number,amount=amount,padding=padding):
                        prefix=b'Owned prefix';raw=prefix+encoded+bytes(padding)
                        self.assertEqual(_huffman(raw,len(prefix),amount,nodes,root,lambda:None),symbols)
        nodes,root,codes=trees[0]
        # One compressed zero byte emits eight short symbols; only one is asked
        # for. The decoder must replay its final byte before checking padding.
        symbol=next(value for value,code in codes.items()if code=='0')
        self.assertEqual(_huffman(b'\0\0\0\0',0,1,nodes,root,lambda:None),bytes([symbol]))

    def test_nonzero_unused_bits_and_four_alignment_bytes_are_rejected(self):
        nodes,root,codes=make_tree(2,random.Random(1));symbol=next(value for value,code in codes.items()if code=='0')
        raw,_=pack(bytes([symbol]),codes)
        for value in (raw+bytes(4),raw[:-1]+bytes([raw[-1]^1]),raw+b'\1'):
            with self.subTest(raw=value),self.assertRaises(GameAssetError):_huffman(value,0,1,nodes,root,lambda:None)

    def test_missing_bytes_and_incomplete_deep_symbols_are_truncated(self):
        for count,deep in ((256,False),(33,True)):
            nodes,root,codes=make_tree(count,random.Random(1),deep=deep)
            symbol=max(codes,key=lambda value:len(codes[value]));symbols=bytes([symbol])*3
            raw,_=pack(symbols,codes)
            with self.assertRaises(GameAssetError)as raised:_huffman(raw[:-1],0,len(symbols),nodes,root,lambda:None)
            self.assertEqual(raised.exception.code,'truncated')

    def test_immediate_and_block_boundary_cancellation_remain_active(self):
        nodes,root,codes=make_tree(256,random.Random(1));symbols=bytes(range(256))*80;raw,_=pack(symbols,codes)
        with self.assertRaises(PluginError):_huffman(raw,0,len(symbols),nodes,root,Cancellation(lambda:True).check)
        calls=[]
        def cancelled():calls.append(None);return len(calls)>3
        with self.assertRaises(PluginError):_huffman(raw,0,len(symbols),nodes,root,Cancellation(cancelled).check)
        self.assertEqual(len(calls),4)


if __name__=='__main__':unittest.main()
