# SPDX-License-Identifier: GPL-3.0-only
"""Explicit, conservative projection over the separately attributed MGScript parser."""
from collections.abc import Mapping
from dataclasses import dataclass
from hashlib import sha256
import re
import unicodedata

from scriptneko.sdk import Cancellation, Document, FormatError, Unit
from .base_mgscript import MGScriptSource, tokens

VARIANT = 'outputline-plain-safe-v1'
URL = re.compile(r'(?i)(?:https?://|www\.)')
MAX_TEXT, MAX_SOURCE_BYTES = 1000000, 512 * 1024


def fail(code, message):
    raise FormatError(code, message)


def plain(value):
    return (type(value) is str and 0 < len(value) <= MAX_TEXT and value.strip()
            and not any(c in value for c in '[]<>\\{}%$@#|^~')
            and URL.search(value) is None
            and not any(unicodedata.category(c) in ('Cc', 'Cf', 'Zl', 'Zp') for c in value))


@dataclass(frozen=True)
class Snapshot:
    digest: str
    language: str
    keys: tuple


class GuardedMGScript:
    api_version, version, format_id = 1, '1.0.0', 'vn_mgscript_guard:source'

    def __init__(self, cancellation=None):
        self.cancellation = cancellation if cancellation is not None else Cancellation()
        self.base = MGScriptSource()

    def config(self, config):
        if (not isinstance(config, Mapping) or set(config) != {'variant','language'}
                or config['variant'] != VARIANT or config['language'] not in ('en','ja')):
            fail('config', 'Select the exact plain MGScript variant and one source language')
        return {'variant':'outputline-source-v1','language':config['language']}

    def validate_config(self, config):
        self.config(config)

    def parse(self, raw, config):
        base_config = self.config(config); self.cancellation.check()
        if type(raw) is not bytes or len(raw)>MAX_SOURCE_BYTES:
            fail('limit','Guarded MGScript source exceeds 512 KiB')
        try:
            lexical=tokens(raw.decode('utf-8-sig','strict'))
        except UnicodeError:
            fail('encoding','MGScript source must be UTF-8')
        self.cancellation.check()
        for i, token in enumerate(lexical[:-1]):
            if i % 1024 == 0:self.cancellation.check()
            if (token.kind=='name' and token.text in ('OutputLine','OutputLineAll') and lexical[i+1].text=='('
                    and i and (lexical[i-1].kind!='symbol' or lexical[i-1].text not in (';','{','}'))):
                fail('syntax','Only standalone MGScript output calls are admitted')
        source = self.base.parse(raw, base_config)
        self.cancellation.check()
        units = tuple(Unit(u.key,u.source,u.target,u.speaker,u.gender,n)
                      for n,u in enumerate(u for u in source.units if plain(u.source)))
        state = Snapshot(sha256(raw).hexdigest(),config['language'],tuple(u.key for u in units))
        return Document(self.format_id, raw, units, state, source.diagnostics)

    def render(self, document, translations, config):
        if type(document) is not Document or type(document.raw) is not bytes or not isinstance(translations,Mapping):
            fail('snapshot','Expected original MGScript snapshot and mapping')
        base_config=self.config(config);checked=self.parse(document.raw,config)
        if (document.format_id!=self.format_id or document.api_version!=1 or document.units!=checked.units
                or type(document.state) is not Snapshot or document.state!=checked.state
                or document.diagnostics!=checked.diagnostics):
            fail('snapshot','MGScript snapshot or selected language changed')
        known={u.key:u.source for u in checked.units}
        if any(type(k) is not str or k not in known for k in translations):
            fail('unknown_key','Unknown or opaque MGScript source key')
        for value in translations.values():
            self.cancellation.check()
            if not plain(value):fail('text','Target contains a potentially significant control or is blank')
            try:value.encode('utf-8','strict')
            except UnicodeError:fail('text','Target must be valid UTF-8')
        base=self.base.parse(document.raw,base_config)
        result=self.base.render(base,translations,base_config)
        self.cancellation.check()
        fresh=self.parse(result,config)
        if [(u.key,u.source,u.speaker) for u in fresh.units] != [(u.key,translations.get(u.key,u.source),u.speaker) for u in checked.units]:
            fail('structure','Edited script changed the admitted projection')
        return result
