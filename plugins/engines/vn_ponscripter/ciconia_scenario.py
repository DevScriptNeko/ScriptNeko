# SPDX-License-Identifier: GPL-3.0-only
"""Explicit native XOR0x84 serialization around the unchanged WH text lexer.

Primary format facts: sekaiproject.github.io/ponscripter-fork/doc/rn01re01.html.
The author describes spoiler avoidance, not security. No author engine code,
game source, key table, activation path or automatic format detection is used.
"""
from collections.abc import Mapping
from dataclasses import dataclass
from hashlib import sha256

from scriptneko.sdk import Document,FormatError,Unit
from .scenario import UminekoWHScenario,LITERAL_HASH_CONFIG

VARIANT='ciconia-wh-en-xor84-literal-hash-v1'
CONFIG={'variant':VARIANT}
MAX_BYTES=64*1024**2
MAX_UNITS=100000
_SERIALIZATION=bytes(value^0x84 for value in range(256))


def _bad(code,message):
    raise FormatError(code,message)


def _configuration(config):
    if not isinstance(config,Mapping):
        _bad('config','Select the explicit Ciconia native-text variant')
    copied={}
    for n,key in enumerate(config):
        if n>=1 or type(key) is not str or key!='variant' or key in copied:
            _bad('config','Ciconia accepts one fixed variant; keys and autodetection are unsupported')
        value=config[key]
        if type(value) is not str or value!=VARIANT:
            _bad('config','Unknown Ciconia native-text variant')
        copied[key]=value
    if copied!={'variant':VARIANT}:
        _bad('config','Select the explicit Ciconia native-text variant')


@dataclass(frozen=True)
class _Snapshot:
    native_digest:str
    plain_digest:str
    variant:str


def _capture(document):
    if (type(document) is not Document or type(document.raw) is not bytes or len(document.raw)>MAX_BYTES
            or type(document.format_id) is not str or type(document.api_version) is not int or document.api_version!=1
            or type(document.units) is not tuple or len(document.units)>MAX_UNITS
            or type(document.diagnostics) is not tuple or document.diagnostics or type(document.state) is not _Snapshot):
        _bad('snapshot','Ciconia requires its original native document snapshot')
    state=document.state
    if (type(state.native_digest) is not str or len(state.native_digest)!=64
            or type(state.plain_digest) is not str or len(state.plain_digest)!=64
            or type(state.variant) is not str or state.variant!=VARIANT):
        _bad('snapshot','Ciconia native snapshot fields were changed')
    rows=[];total=0
    for unit in document.units:
        if (type(unit) is not Unit or type(unit.key) is not str or not 1<=len(unit.key)<=128
                or type(unit.source) is not str or len(unit.source)>1000000
                or unit.target is not None or unit.speaker is not None or type(unit.gender) is not str or unit.gender!='unknown'
                or type(unit.order) is not int or not 0<=unit.order<MAX_UNITS):
            _bad('snapshot','Ciconia unit fields were changed')
        total+=len(unit.source)
        if total>MAX_BYTES:
            _bad('snapshot','Ciconia snapshot text exceeds its native budget')
        rows.append((unit.key,unit.source,unit.target,unit.speaker,unit.gender,unit.order))
    return (document.raw,document.format_id,document.api_version,tuple(rows),
        state.native_digest,state.plain_digest,state.variant)


def _identity(document):
    try:
        return _capture(document)
    except AttributeError as error:
        raise FormatError('snapshot','Ciconia snapshot has missing required fields') from error


def _targets(translations,known):
    if not isinstance(translations,Mapping):
        _bad('text','Ciconia targets require a bounded text mapping')
    copied={};total=0
    for n,key in enumerate(translations):
        if n>=MAX_UNITS or type(key) is not str or len(key)>128 or key not in known or key in copied:
            _bad('unknown_key','Ciconia target refers to an unknown or repeated text key')
        value=translations[key]
        if type(value) is not str or len(value)>1000000:
            _bad('text','Ciconia target exceeds its literal text budget')
        total+=len(value)
        if total>MAX_BYTES:
            _bad('limit','Ciconia targets exceed the aggregate text-work budget')
        copied[key]=value
    return copied


class CiconiaXor84Scenario:
    api_version=1
    format_id='vn_ponscripter:ciconia-wh-en-xor84'
    version='1.0.0'

    def __init__(self,cancellation=None):
        self.cancellation=cancellation

    def _check(self):
        if self.cancellation is not None:
            self.cancellation.check()

    @staticmethod
    def validate_config(config):
        _configuration(config)

    def _serialize(self,raw):
        if type(raw) is not bytes or len(raw)>MAX_BYTES:
            _bad('limit','Ciconia native text must be immutable bytes up to64 MiB')
        result=[]
        for at in range(0,len(raw),65536):
            self._check();result.append(raw[at:at+65536].translate(_SERIALIZATION))
        self._check()
        return b''.join(result)

    def parse(self,raw,config):
        _configuration(config);self._check()
        plain=self._serialize(raw)
        inner=UminekoWHScenario().parse(plain,LITERAL_HASH_CONFIG)
        self._check()
        return Document(self.format_id,raw,inner.units,
            _Snapshot(sha256(raw).hexdigest(),sha256(plain).hexdigest(),VARIANT))

    def render(self,document,translations,config):
        captured=_identity(document)
        _configuration(config);self._check()
        raw,identity,_,rows,native_digest,plain_digest,_=captured
        if identity!=self.format_id or sha256(raw).hexdigest()!=native_digest:
            _bad('snapshot','Ciconia native source identity was changed')
        plain=self._serialize(raw)
        if sha256(plain).hexdigest()!=plain_digest:
            _bad('snapshot','Ciconia decoded source identity was changed')
        delegate=UminekoWHScenario()
        canonical=delegate.parse(plain,LITERAL_HASH_CONFIG)
        actual=tuple((u.key,u.source,u.target,u.speaker,u.gender,u.order) for u in canonical.units)
        if actual!=rows:
            _bad('snapshot','Ciconia public units differ from their canonical native source')
        targets=_targets(translations,{u.key:u.source for u in canonical.units})
        if _identity(document)!=captured:
            _bad('snapshot','Caller changed Ciconia snapshot during mapping callbacks')
        self._check()
        output=delegate.render(canonical,targets,LITERAL_HASH_CONFIG)
        native=raw if output==plain else self._serialize(output)
        fresh=self.parse(native,CONFIG)
        expected=[(u.key,targets.get(u.key,u.source),u.speaker,u.gender)
            for u in canonical.units if targets.get(u.key,u.source)]
        if [(u.key,u.source,u.speaker,u.gender) for u in fresh.units]!=expected:
            _bad('structure','Ciconia native serialization changed text keys or controls')
        self._check()
        if _identity(document)!=captured:
            _bad('snapshot','Ciconia native snapshot changed before output')
        return native
