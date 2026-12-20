"""Bounded regex execution: real worker, timeout cleanup and output limits."""
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import scriptneko.adapters.bounded_replace as worker_module
from scriptneko.adapters.bounded_replace import bounded_replace, transform, _SLOTS
from scriptneko.services.edits import EditError


class BoundedReplaceTests(unittest.TestCase):
    def options(self,**values):
        return dict(find_text='cat',replace_with_text='dog',case_sensitive=False,whole_word=False,use_regex=False)|values

    def test_python_substitution_semantics_and_no_match_replacement_errors(self):
        import re
        for pattern,replacement,text in [('(a)',r'\1!', 'Aa a'),('x*','-', 'abxd'),('a|','X','a'),('(?P<n>a)',r'\g<n>\n','aba')]:
            options=self.options(find_text=pattern,replace_with_text=replacement,use_regex=True)
            self.assertEqual(bounded_replace([text],options),[re.sub(pattern,replacement,text,flags=re.IGNORECASE)])
        with self.assertRaises(EditError):bounded_replace(['no matches'],self.options(replace_with_text=r'\g<bad>'))
        self.assertEqual(bounded_replace(['Cat catfish cat'],self.options(whole_word=True)),['dog catfish dog'])

    def test_pathological_regex_is_terminated_and_next_preview_works(self):
        with self.assertRaises(EditError) as caught:
            bounded_replace(['a'*10000+'!'],self.options(find_text='(a+)+$',use_regex=True),timeout=.3)
        self.assertEqual(caught.exception.code,'invalid')
        self.assertEqual(bounded_replace(['cat'],self.options()),['dog'])

    def test_result_expansion_and_concurrency_are_bounded(self):
        with patch('scriptneko.adapters.bounded_replace.MAX_TEXT',5):
            with self.assertRaises(OverflowError):transform(['catcat'],self.options(replace_with_text='long'))
        self.assertTrue(_SLOTS.acquire(False));self.assertTrue(_SLOTS.acquire(False))
        try:
            with self.assertRaises(EditError) as caught:bounded_replace([],self.options())
            self.assertEqual(caught.exception.code,'unavailable')
        finally:_SLOTS.release();_SLOTS.release()

    def test_real_isolated_worker_does_not_write_import_bytecode(self):
        # Redirect even the failing legacy child's caches into our own fixture.
        # -I ignores PYTHONDONTWRITEBYTECODE; exercise the actual child flags.
        with TemporaryDirectory(prefix='owned-regex-bytecode-') as directory:
            root = Path(directory)
            library, cache = root / 'library', root / 'cache'
            library.mkdir()
            (library / 'owned_bytecode_probe.py').write_text('VALUE = 1\n', encoding='utf8')
            prologue = ('import sys\n' + f'sys.pycache_prefix = {str(cache)!r}\n'
                        + f'sys.path.insert(0, {str(library)!r})\nimport owned_bytecode_probe\n')
            worker = root / 'worker.py'
            worker.write_text(prologue + Path(worker_module.__file__).read_text('utf8'), encoding='utf8')
            with patch.object(worker_module, '__file__', str(worker)):
                self.assertEqual(bounded_replace(['cat'], self.options()), ['dog'])
            self.assertEqual(list(cache.rglob('*.pyc')), [])
