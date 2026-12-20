# SPDX-License-Identifier: GPL-3.0-only
"""Optional AGAR batch reader with the same native authority as single reads."""

from hashlib import sha256

from .archive import AgarWadCodec, MAX_FILES, _fail, _write


class BatchedAgarWadCodec(AgarWadCodec):
    batch_read_api_version = 1

    def _digest_member(self, source, offset, size, output=None):
        digest = sha256()
        for block in self._blocks(source,offset,size):
            digest.update(block)
            if output is not None:
                _write(output,block)
        return digest.digest()

    def read_members(self, source, index, member_keys, open_output, config):
        state = self._checked(source,index,config)
        if (type(member_keys) is not tuple or len(member_keys)>MAX_FILES
                or any(type(key) is not str for key in member_keys)
                or len(set(member_keys))!=len(member_keys) or not callable(open_output)):
            _fail('contract','AGAR batch requires bounded unique member keys and an output factory')
        captured_config = dict(config)
        extents = []
        for key in member_keys:
            member = self._member(state,key)
            extents.append((key,member.state.offset,member.size))
        baseline = tuple(self._digest_member(source,offset,size) for _,offset,size in extents)
        self._checked(source,index,config)
        primary = None
        try:
            for (key,offset,size),digest in zip(extents,baseline,strict=True):
                self._check()
                with open_output(key) as output:
                    if source is output:
                        _fail('stream','AGAR member output must differ from its source')
                    _write(output,b'')
                    if self._digest_member(source,offset,size,output)!=digest:
                        _fail('conflict','AGAR member changed during batch output')
            for (_,offset,size),digest in zip(extents,baseline,strict=True):
                if self._digest_member(source,offset,size)!=digest:
                    _fail('conflict','AGAR member changed during batch callbacks')
        except BaseException as error:
            primary = error
            raise
        finally:
            try:
                if dict(config)!=captured_config:
                    _fail('conflict','AGAR configuration changed during batch callbacks')
                self._checked(source,index,config)
            except BaseException as error:
                if primary is None:
                    raise
                primary.add_note('AGAR batch metadata closure also failed: '+type(error).__name__)
