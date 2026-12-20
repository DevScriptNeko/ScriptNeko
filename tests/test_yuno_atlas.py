# SPDX-License-Identifier: GPL-3.0-only
import json
from pathlib import Path
from dataclasses import replace
import struct
import unittest
from plugins.vn_yuno_clear.atlas import Atlas
from scriptneko.sdk import FormatError

def fixture(*indices):
    return struct.pack('<4sIII', b'SC3\0', 12, 16, 16) + b''.join(struct.pack('>H',32768+i) for i in indices) + b'\x03\xff'

class AtlasTest(unittest.TestCase):
    def setUp(self):
        path = Path(__file__).resolve().parents[1]/'plugins/games/steam-912450-yu-no/clear/profiles.json'
        profile = json.loads(path.read_bytes())['profiles'][0]
        self.cfg = profile['sources'][0]['rules'][0]['codec']['config']
        self.codec = Atlas()

    def test_literal_forms(self):
        for style in (269, 286):
            src = fixture(style,270,271,3649,3807,3817)
            doc = self.codec.parse(src,self.cfg)
            unit, = doc.units
            self.assertEqual(unit.source, '⑯ρ\u0305φ\u0305‐祓鑽')
            self.assertEqual(self.codec.render(doc,{},self.cfg), src)
            for x in (11,12):
                target = self.cfg['charset'][x]+unit.source
                changed = self.codec.render(doc,{unit.key:target},self.cfg)
                self.assertEqual(changed[len(src):], fixture(x,style,270,271,3649,3807,3817)[16:])
                src = changed
                doc = self.codec.parse(src,self.cfg)
                self.assertEqual(doc.units[0].source,target)
            clean = self.codec.render(doc,{unit.key:'ABC'},self.cfg)
            self.assertEqual(self.codec.parse(clean,self.cfg).units[0].source,'ABC')

    def test_guards(self):
        doc = self.codec.parse(fixture(271),self.cfg)
        unit, = doc.units
        for bad in ['\ufdd0','\ufdd1','\ufdd2','\u0305','⟦SC3:810F⟧']:
            with self.assertRaises(FormatError):
                self.codec.render(doc,{unit.key:bad},self.cfg)
        with self.assertRaises(FormatError):
            self.codec.parse(fixture(269,286),self.cfg)
        with self.assertRaises(FormatError):
            self.codec.render(replace(doc,units=(replace(unit,source='X'),)),{},self.cfg)
        with self.assertRaises(FormatError):
            self.codec.validate_config(dict(self.cfg,charset=self.cfg['charset']+'X'))
