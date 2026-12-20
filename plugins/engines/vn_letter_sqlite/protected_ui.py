# SPDX-License-Identifier: GPL-3.0-only
"""English UI/journal with observed bold/newline/email packets kept verbatim."""
import re
from .format import LetterSQLiteFormat, plain, config, fail, MAX_FIELD

VARIANT='letter-sqlite-protected-english-ui-v1'
CONFIG={'variant':VARIANT,'dataset':'ui','column':'en'}
# Fixed repetition bounds avoid unbounded email backtracking on hostile fields.
TOKEN=re.compile(r'\r\n|\r|\n|</?b>|(?<![A-Za-z0-9._%+-])[A-Za-z0-9._%+-]{1,64}@[A-Za-z0-9.-]{1,253}\.[A-Za-z]{2,63}(?![A-Za-z0-9_-])')


class LetterProtectedUI(LetterSQLiteFormat):
    format_id='vn_letter_sqlite:protected-ui'
    variant=VARIANT

    def _config(self,value):
        result=config(value,variant=self.variant)
        if result['dataset']!='ui' or result['column']!='en':
            fail('config','Select the qualified English UI column')
        return result

    def admits_source(self,value):
        if type(value) is not str or not 0<len(value)<=MAX_FIELD:
            return False
        return plain(TOKEN.sub('',value))

    def valid_target(self,source,value):
        return self.admits_source(value) and TOKEN.findall(value)==TOKEN.findall(source)
