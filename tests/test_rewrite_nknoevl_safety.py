# SPDX-License-Identifier: GPL-3.0-only
"""Owned NKNOEVL filesystem-alias and concurrent-cache regressions."""
from io import BytesIO
from pathlib import Path
import sys
import tempfile
from threading import Barrier, Thread
import unittest
from unittest.mock import patch

from plugins.vn_nknoevl import archive
from tests.test_rewrite_nknoevl import fixture, CONFIG
from scriptneko.sdk import GameAssetError


class NKIndependentSafetyTests(unittest.TestCase):
    def test_separately_opened_source_replacement_file_alias_refuses_before_output(self):
        raw=fixture()
        with tempfile.TemporaryDirectory(prefix='scriptneko-owned-nk-alias-')as directory:
            path=Path(directory)/'owned.nkpack';path.write_bytes(raw)
            with path.open('rb')as source,path.open('rb')as replacement:
                codec=archive.NKArchiveCodec();index=codec.inspect(source,CONFIG);output=BytesIO()
                with self.assertRaises(GameAssetError)as raised:
                    codec.rebuild(source,index,{index.members[0].key:replacement},output,CONFIG)
                self.assertEqual(raised.exception.code,'stream');self.assertEqual(output.getvalue(),b'')
            self.assertEqual(path.read_bytes(),raw)

    def test_fileno_callback_cannot_redirect_captured_member_extent(self):
        raw=fixture();codec=archive.NKArchiveCodec();source=BytesIO(raw);index=codec.inspect(source,CONFIG)
        member=index.members[0];original=member.state.offset
        class Output(BytesIO):
            def fileno(self):
                object.__setattr__(member.state,'offset',index.members[1].state.offset)
                raise OSError('Owned output has no filesystem handle')
            def write(self,value):
                if value:object.__setattr__(member.state,'offset',original)
                return super().write(value)
        output=Output();codec.read_member(source,index,member.key,output,CONFIG)
        self.assertEqual(output.getvalue(),b'Owned first')

    def test_concurrent_cache_commits_keep_private_facts_within_aggregate_budget(self):
        raws=[fixture([(letter,b'Owned')])for letter in ('a','b','c','d')]
        probe=archive.NKArchiveCodec();probe.inspect(BytesIO(raws[0]),CONFIG);limit=probe._cache_bytes+16
        codec=archive.NKArchiveCodec();barrier=Barrier(4);errors=[];results=[]
        lines=Path(archive.__file__).read_text('utf-8').splitlines()
        injection=next(n for n,line in enumerate(lines,1)if line.strip()=='if weight<=MAX_METADATA:')
        def trace(frame,event,arg):
            if event=='line'and frame.f_code.co_filename==archive.__file__ and frame.f_lineno==injection:
                barrier.wait(timeout=5)
            return trace
        def run(raw):
            sys.settrace(trace)
            try:results.append(codec.inspect(BytesIO(raw),CONFIG).members[0].name)
            except BaseException as error:errors.append(repr(error))
            finally:sys.settrace(None)
        with patch.object(archive,'MAX_METADATA',limit):
            threads=[Thread(target=run,args=(raw,))for raw in raws]
            for thread in threads:thread.start()
            for thread in threads:thread.join(10)
            self.assertFalse(any(thread.is_alive()for thread in threads));self.assertEqual(errors,[])
            self.assertEqual(set(results),set('abcd'));self.assertEqual(len(codec._cache),1)
            self.assertLessEqual(codec._cache_bytes,limit)
            self.assertEqual(codec._cache_bytes,sum(value[0]for value in codec._cache.values()))


if __name__=='__main__':unittest.main()
