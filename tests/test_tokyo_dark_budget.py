"""Synthetic parser resource and cancellation tests against R2 staging."""
from pathlib import Path
import sys,unittest,os
root=Path(os.environ.get('SCRIPTNEKO_TEST_ROOT',Path(__file__).resolve().parents[1]))
sys.path[:0]=[str(root),str(root/'src')]
from tests.profile_paths import use_staged_plugins
use_staged_plugins(project_stage=True)
from plugins.vn_tokyo_dark_selected.xml_dialogue import TokyoDarkXml,VARIANT
from plugins.vn_tokyo_dark_selected import selector
from scriptneko.sdk import FormatError

class Cancel:
 def __init__(self):self.count=0
 def check(self):
  self.count+=1
  if self.count>=8:raise InterruptedError('synthetic cancellation')

class Tests(unittest.TestCase):
 def test_many_reference_fragments_refused_before_unbounded_list(self):
  raw=b'<textscript><levels><a>'+b'&amp;'*9000+b'</a></levels></textscript>'
  with self.assertRaises(FormatError) as result:TokyoDarkXml().parse(raw,{'variant':VARIANT})
  self.assertEqual(result.exception.diagnostic.code,'limit')
 def test_cancellation_checked_inside_character_data(self):
  raw=b'<textscript><levels><a>'+b'&amp;'*5000+b'</a></levels></textscript>'
  cancel=Cancel()
  with self.assertRaises(InterruptedError):TokyoDarkXml(cancel).parse(raw,{'variant':VARIANT})
  self.assertGreaterEqual(cancel.count,8)
 def test_ordinary_escaped_leaf_still_parseable(self):
  raw=b'<textscript><levels><a>Text &amp; text</a></levels></textscript>'
  self.assertEqual(TokyoDarkXml().parse(raw,{'variant':VARIANT}).units[0].source,'Text & text')
 def test_selector_iteration_checks_cancellation(self):
  raw=b'['+b'0,'*50000+b'0]';cancel=Cancel()
  with self.assertRaises(InterruptedError):selector.derive(raw,cancellation=cancel)
  self.assertGreaterEqual(cancel.count,8)

if __name__=='__main__':unittest.main(verbosity=2)
