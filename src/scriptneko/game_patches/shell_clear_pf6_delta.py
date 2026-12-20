# SPDX-License-Identifier: GPL-3.0-only
"""Produce a stock-only patch for the six exact manually selected PF6 recipes."""

from dataclasses import dataclass
from hashlib import sha256
from io import BytesIO

from scriptneko.game_assets.contracts import GameAssetError
from . import delta_shifted_xor
from .delta import ALGORITHM, BLOCK, CHUNK, _check
from .errors import PatchError


ARCHIVE = 'vn_shell_clear_pf6:fixed-members'
VERSION = '1.0.0'
PREFIX = 'profile_shell_clear_pf6:steam-'
CASES = {
    '2712550': ('TheShell2.pfs.060', 42077983,
                '377a66412e00340818b8580f9833dcf3a409b7b2bb43ec9e48f29993b178f977'),
    '3296790': ('TheShell3.pfs.010', 857154,
                '73a06d94bfe74ccc32ac47d1046c9b73e4c3425d2cf806596999786672f5aee6'),
}
LOCALES = {'en':'en','zh-hans':'cn','zh-hant':'tw'}


@dataclass(frozen=True)
class Scope:
    app_id: str
    carrier: str
    size: int
    stock_sha256: str
    members: frozenset[str]


def _scopes():
    result = {}
    for app, (name,size,pin) in CASES.items():
        for locale, suffix in LOCALES.items():
            members = {f'system/table/list_windows_{suffix}.tbl'}
            if app == '2712550':
                members.update({f'pc/{suffix}/conf/bg02.png',f'pc/{suffix}/title/btn.png'})
                if locale == 'en':
                    members.add('pc/en/title/btn_en.png')
            result[f'{PREFIX}{app}-plain-ui-{locale}'] = Scope(app,name,size,pin,frozenset(members))
    return result


SCOPES = _scopes()


def selected(profile):
    profile_id = profile.get('profile_id','')
    if not isinstance(profile_id,str) or not profile_id.startswith('profile_shell_clear_pf6:'):
        return None
    scope = SCOPES.get(profile_id)
    if scope is None or profile.get('version') != VERSION:
        raise PatchError('invalid_outputs')
    return scope


def validate_plan(profile, plan, extras, registry):
    scope = selected(profile)
    if scope is None:
        return None
    if registry is None or extras or plan.get('files') != [
            {'name':scope.carrier,'path':scope.carrier,'size':scope.size,'sha256':scope.stock_sha256}]:
        raise PatchError('invalid_outputs')
    sources = profile.get('sources')
    if not isinstance(sources,list) or len(sources)!=1:
        raise PatchError('invalid_outputs')
    source, = sources
    if (source.get('name') != scope.carrier or source.get('sha256') != scope.stock_sha256 or source.get('archive') != {
        'codec_id':ARCHIVE,'version':VERSION,'config':{'app_id':scope.app_id},
    }):
        raise PatchError('invalid_outputs')
    expected = {}
    for name in scope.members:
        kind = 'dialogue' if name.endswith('.tbl') else 'image'
        codec = 'help-lock' if kind=='dialogue' else 'fixed-png'
        expected[name] = {'kind':kind,'pattern':name,'codec':{
            'codec_id':f'vn_shell_clear_pf6:{codec}','version':VERSION,
            'config':{'app_id':scope.app_id,'member':name},
        }}
    rules = source.get('rules')
    if not isinstance(rules,list) or len(rules)!=len(expected) or {rule.get('pattern'):rule for rule in rules} != expected:
        raise PatchError('invalid_outputs')
    return scope


class _Compare:
    """Verify a canonical sequential SDK rebuild without storing another archive."""
    def __init__(self,target,size,checkpoint):
        self.target,self.size,self.checkpoint = target,size,checkpoint
        self.position = 0
        target.seek(0)

    def write(self,data):
        self.checkpoint()
        if self.position+len(data)>self.size or self.target.read(len(data)) != data:
            raise PatchError('output_changed')
        self.position += len(data)
        return len(data)

    def tell(self):
        return self.position

    def seek(self,position,whence=0):
        if (position,whence) not in ((self.position,0),(0,2)):
            raise PatchError('invalid_outputs')
        return self.position

    def truncate(self,size=None):
        if size not in (None,self.position):
            raise PatchError('invalid_outputs')
        return self.position


def encode(scope, registry, item, original, target, output, checkpoint=None, progress=None):
    if (item['name']!=scope.carrier or item['path']!=scope.carrier
            or item['original']!={'sha256':scope.stock_sha256,'size':scope.size}
            or item['output']['size']!=scope.size or item['payload']['algorithm']!=ALGORITHM):
        raise PatchError('invalid_outputs')
    for stream,code in ((original,'source_changed'),(target,'output_changed')):
        if stream.seek(0,2)!=scope.size:
            raise PatchError(code)
        stream.seek(0)
    stock_hash,target_hash = sha256(),sha256()
    for position in range(0,scope.size,CHUNK):
        _check(checkpoint)
        count = min(CHUNK,scope.size-position)
        stock_hash.update(delta_shifted_xor.exact(original,position,count))
        target_hash.update(delta_shifted_xor.exact(target,position,count))
    if stock_hash.hexdigest()!=scope.stock_sha256:
        raise PatchError('source_changed')
    if target_hash.hexdigest()!=item['output']['sha256']:
        raise PatchError('output_changed')
    config = {'app_id':scope.app_id}
    check = checkpoint or (lambda: None)
    try:
        before = registry.inspect(ARCHIVE,original,config,version=VERSION)
        after = registry.inspect(ARCHIVE,target,config,version=VERSION)
        if before!=after or not scope.members <= {member.name for member in before.members}:
            raise PatchError('output_changed')
        replacements = {}
        for member in before.members:
            if member.name not in scope.members:
                continue
            stock_member, edited_member = BytesIO(), BytesIO()
            registry.read_member(ARCHIVE,original,before,member.key,stock_member,config,version=VERSION)
            registry.read_member(ARCHIVE,target,after,member.key,edited_member,config,version=VERSION)
            if stock_member.getbuffer()!=edited_member.getbuffer():
                replacements[member.key] = edited_member
        if not replacements:
            raise PatchError('output_changed')
        compare = _Compare(target,scope.size,check)
        registry.rebuild(ARCHIVE,original,before,replacements,compare,config,version=VERSION)
        if compare.tell()!=scope.size or target.read(1):
            raise PatchError('output_changed')
    except GameAssetError as error:
        raise PatchError('output_changed') from error
    copies = []
    for offset in range(0,scope.size,BLOCK):
        check()
        count = min(BLOCK,scope.size-offset)
        if delta_shifted_xor.exact(original,offset,count)==delta_shifted_xor.exact(target,offset,count):
            copies.append((offset,offset,count))
    facts = delta_shifted_xor.encode(original,target,output,scope.size,scope.size,copies,check)
    if progress:
        progress(scope.size)
    return facts
