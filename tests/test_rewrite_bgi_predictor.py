# SPDX-License-Identifier: GPL-3.0-only
"""Independent scalar oracle for CBG-to-PNG prediction; owned bytes only."""
import random
import unittest

from plugins.vn_bgi.cbg1 import _unpredict
from scriptneko.sdk import Cancellation, PluginError


def scalar(residual,width,height,channels):
    values=list(residual)
    for y in range(height):
        for x in range(width):
            for channel in range(channels):
                offset=(y*width+x)*channels+channel
                left=values[offset-channels]if x else 0
                upper=values[offset-width*channels]if y else 0
                prediction=(left+upper)//2 if x and y else left+upper
                values[offset]=(values[offset]+prediction)%256
    output=bytearray()
    for offset in range(0,len(values),channels):
        pixel=values[offset:offset+channels]
        output.extend((pixel[0],pixel[0],pixel[0],255)if channels==1 else
                      (pixel[2],pixel[1],pixel[0],pixel[3]if channels==4 else 255))
    return bytes(output)


class BgiPredictorTests(unittest.TestCase):
    def test_png_mapping_equals_scalar_for_random_borders_channels_and_wraparound(self):
        generator=random.Random(20261028)
        dimensions=[(1,1),(1,31),(31,1),(2,2),(3,5),(17,19),(64,7)]
        dimensions.extend((generator.randint(1,33),generator.randint(1,27))for _ in range(40))
        for channels in (1,3,4):
            for width,height in dimensions:
                with self.subTest(width=width,height=height,channels=channels):
                    raw=bytes(generator.randrange(256)for _ in range(width*height*channels))
                    self.assertEqual(_unpredict(bytearray(raw),width,height,channels,lambda:None),
                                     scalar(raw,width,height,channels))

    def test_extreme_first_column_values_preserve_ceil_adjustment_modulo256(self):
        for channels in (1,3,4):
            for value in (0,1,127,128,254,255):
                with self.subTest(channels=channels,value=value):
                    raw=bytes([value])*(3*11*channels)
                    self.assertEqual(_unpredict(bytearray(raw),3,11,channels,lambda:None),
                                     scalar(raw,3,11,channels))

    def test_mapping_checks_cancellation_per_row(self):
        calls=[]
        def cancelled():
            calls.append(None)
            return len(calls)>2
        token=Cancellation(cancelled)
        with self.assertRaises(PluginError):_unpredict(bytearray(3*9*4),3,9,4,token.check)
        self.assertEqual(len(calls),3)


if __name__=='__main__':unittest.main()
