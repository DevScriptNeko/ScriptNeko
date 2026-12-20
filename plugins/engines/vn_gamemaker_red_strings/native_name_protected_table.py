# SPDX-License-Identifier: GPL-3.0-only
"""Unregistered table view with immutable native name-control rows and23 NF IDs."""
from dataclasses import dataclass,replace
from hashlib import sha256
from pathlib import Path
import json,re,struct
from scriptneko.sdk import Document,FormatError
from .native_literal_views import NativeTableLiterals
from .native_safety import configuration,mapping,same

SCOPE_SHA256='ca1fc9608c17a58e5ac5418c2ffd170f7d1c6f460462400d433db3693f58920f'
ID='vn_gamemaker_red_strings:name-protected-linked-table'
VARIANT='red-strings-name-control-protected23NF-table-v1'
MAGIC=b'SNNAMETABLE\x01'


def fail(code,message):raise FormatError(code,message)


def reviewed_scope():
    with Path(__file__).with_name('reviewed_name_display_package_scope.json').open('rb') as source:raw=source.read(16385)
    canonical=raw.replace(b'\r\n',b'\n')
    if len(raw)>16384 or b'\r' in canonical or sha256(canonical).hexdigest()!=SCOPE_SHA256:fail('scope','Name-display package scope differs from pinned native facts')
    return json.loads(canonical)


SCOPE=reviewed_scope()
PROTECTED=frozenset(k[1:-1] for k in SCOPE['native_name_keys'])
NFS=frozenset(SCOPE['native_NF_codes'])
SPEAKERS=frozenset(n.removeprefix('NF_') for n in NFS)


def header(links):
    data=json.dumps(links,sort_keys=True,separators=(',',':')).encode('ascii')
    if len(data)>512*1024:fail('limit','Native actor-link context exceeds512KiB')
    return MAGIC+struct.pack('<I',len(data))+data


def split(raw):
    start=len(MAGIC)+4
    if type(raw) is not bytes or not start<len(raw)<=17*1024**2 or not raw.startswith(MAGIC):fail('layout','Expected bounded name-protected native table view')
    length,=struct.unpack_from('<I',raw,len(MAGIC));end=start+length
    if not 2<=length<=512*1024 or not end<len(raw):fail('layout','Native actor-link header bounds are invalid')
    try:links=json.loads(raw[start:end].decode('ascii'))
    except (ValueError,UnicodeError,RecursionError):fail('layout','Native actor-link header is invalid')
    if (type(links) is not dict or any(type(k) is not str or re.fullmatch(r'[A-Za-z0-9_.-]{1,120}',k) is None
                                    or type(v) is not str or v not in SPEAKERS for k,v in links.items())
            or header(links)!=raw[:end]):fail('metadata','Unreviewed or noncanonical native actor link')
    return raw[:end],links,raw[end:]


@dataclass(frozen=True)
class State:
    prefix: bytes
    inner: Document


class NativeNameProtectedTable:
    api_version,version,format_id=1,'1.0.0',ID

    @staticmethod
    def validate_config(config):
        try:value=configuration(config)
        except ValueError:fail('config','Unstable name-protected table configuration')
        if value!={'variant':VARIANT}:fail('config','Select the exact23NF name-protected table variant')

    def parse(self,raw,config):
        self.validate_config(config);prefix,links,native=split(raw);codec=NativeTableLiterals();inner=codec.parse(native,{'variant':codec.variant})
        rows={u.key.split('/',1)[0] for u in inner.units}
        if set(links)-rows:fail('metadata','Native actor link refers to an absent literal row')
        units=tuple(replace(u,speaker=links.get(u.key.split('/',1)[0],u.speaker),order=i)
                    for i,u in enumerate(u for u in inner.units if u.key.split('/',1)[0] not in PROTECTED))
        return Document(ID,raw,units,State(prefix,inner))

    def render(self,document,replacements,config):
        if type(document) is not Document:fail('snapshot','Expected original name-protected table document')
        before=self.parse(document.raw,config)
        if not same(document,before):fail('snapshot','Name-protected source table changed')
        try:changes=mapping(replacements,100000)
        except ValueError:fail('mapping','Unstable name-protected table targets')
        if set(changes)-{u.key for u in before.units}:fail('control','Native percent-name control rows cannot be edited')
        codec=NativeTableLiterals();native=codec.render(before.state.inner,changes,{'variant':codec.variant});result=before.state.prefix+native;after=self.parse(result,config)
        if ([(u.key,u.source,u.speaker) for u in after.units]!=[(u.key,changes.get(u.key,u.source),u.speaker) for u in before.units]
                or not same(document,before)):fail('snapshot','Native names or source actor identities changed')
        return result


def known_nf_links(scene_bytes):
    # Exact source code names, including the documented NF_Radhika? key, are
    # admitted. Repeated percent lookups are intentionally not assigned an actor.
    pattern=re.compile(rb'\[VAR:('+b'|'.join(re.escape(n.encode()) for n in sorted(NFS))+rb')\]%([A-Za-z0-9_.-]{1,120})%')
    counts={};candidates={}
    for raw in scene_bytes:
        text=b'\n'.join(line.split(b'//',1)[0] for line in raw.splitlines())
        for key in re.findall(rb'%([A-Za-z0-9_.-]{1,120})%',text):counts[key]=counts.get(key,0)+1
        for match in pattern.finditer(text):candidates[match[2]]=match[1].decode('ascii').removeprefix('NF_')
    return {key.decode('ascii'):actor for key,actor in candidates.items() if counts[key]==1}
