"""Synthetic qualification of a bounded explicit Ren'Py 6.99.14 dialect."""
import unittest
from dataclasses import replace
from unittest.mock import patch
from plugins.vn_renpy_container.compiled import CompiledRpycLiterals
from plugins.vn_renpy_container import compiled_graph
from plugins.vn_renpy_container.compiled_editable import EditableCompiledRpycLiterals, capture
from scriptneko.sdk import FormatError
from tests.test_rewrite_rpyc import fixture, say, text

VARIANT='rpyc-6.99.14.3.3347-unlocked-literals-v1'
CFG={'variant':VARIANT}

class StarnovaDialect(unittest.TestCase):
 def setUp(self): self.codec=CompiledRpycLiterals()
 def test_roundtrip_and_controls(self):
  raw=fixture([say(text('Hello [person].'))],variant=VARIANT)
  doc=self.codec.parse(raw,CFG); self.assertEqual(self.codec.render(doc,{},CFG),raw)
  unit=doc.units[0]
  changed=self.codec.render(doc,{unit.key:'Welcome [person].'},CFG)
  self.assertEqual(self.codec.parse(changed,CFG).units[0].source,'Welcome [person].')
  with self.assertRaises(FormatError): self.codec.render(doc,{unit.key:'Removed control'},CFG)
 def test_bounded_graph_still_rejects_excess(self):
  raw=fixture([say(text('Synthetic text.'))],variant=VARIANT)
  with patch.object(compiled_graph,'MAX_NODES',2),self.assertRaises(FormatError): self.codec.parse(raw,CFG)
 def test_unknown_variant_is_rejected(self):
  raw=fixture([say(text('Synthetic text.'))],variant=VARIANT)
  with self.assertRaises(FormatError): self.codec.parse(raw,{'variant':'rpyc-6.99.14-unqualified'})
 def test_editable_snapshot_orders_follow_graph_bound(self):
  raw=fixture([say(text('Synthetic text.'))],variant=VARIANT)
  doc=EditableCompiledRpycLiterals().parse(raw,CFG)
  capture(replace(doc,units=(replace(doc.units[0],order=500679),)))
  with self.assertRaises(FormatError):capture(replace(doc,units=(replace(doc.units[0],order=compiled_graph.MAX_NODES),)))

if __name__=='__main__': unittest.main()
