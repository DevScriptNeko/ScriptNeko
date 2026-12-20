# SPDX-License-Identifier: GPL-3.0-only
"""Edit prose after the exact reviewed bold header without interpreting control atoms."""

from collections.abc import Mapping
import re

from .literal_runs import BgiLiteralRuns, Run
from .scenario import _literal, fail


SLOT = 76980
KEY_PREFIX = f'message-{SLOT:08x}-part-'
HEADER = re.compile(r'<B>[\w ]{1,24}</B>')


class FurerabaBoldHeaderRuns(BgiLiteralRuns):
    format_id = 'vn_bgi:scenario1-fureraba-bold-header'

    @staticmethod
    def validate_config(config):
        if not isinstance(config,Mapping) or set(config)!={'variant','envelope','bold_header_slot'}:
            fail('config','Select the exact Fureraba bold header operand')
        if config['bold_header_slot']!=f'{SLOT:08x}' or config['envelope']!='dsc1':
            fail('config','The Fureraba bold header position is outside the reviewed route')
        BgiLiteralRuns.validate_config({key:config[key] for key in ('variant','envelope')})

    def parts(self,text,raw,relative,config):
        if relative!=SLOT:
            return super().parts(text,raw,relative,config)
        header = HEADER.match(text)
        if header is None or text.encode('cp932',errors='strict')!=raw:
            return ()
        tail = text[header.end():]
        core = tail.strip(' \u3000')
        if not core or not _literal(core):
            return ()
        leading = tail[:len(tail)-len(tail.lstrip(' \u3000'))]
        left = len((header.group()+leading).encode('cp932'))
        return ((Run(KEY_PREFIX+'000',left,left+len(core.encode('cp932'))),core),)

    def parse(self,raw,config):
        parsed = super().parse(raw,config)
        if not any(unit.key.startswith(KEY_PREFIX) for unit in parsed.units):
            fail('structure','The reviewed Fureraba bold header does not precede text')
        return parsed
