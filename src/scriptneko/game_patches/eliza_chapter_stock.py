# SPDX-License-Identifier: GPL-3.0-only
"""Private stock-relative transport for the exact CSV menu/dialogue option."""

from hashlib import sha256
from io import BytesIO

from scriptneko.game_patches.delta_shifted_xor import encode
from scriptneko.game_patches.errors import PatchError
from scriptneko.sdk import FormatError
LOCALES = ('en','hu','ru','de','fr','ja','es','it','zh','pt')

SOURCE = 'Content/script.csv'
BASELINE = '88bfb2cfff01359f5cdfa9a5b5be734beebef33b7b95d685c40f0991a02164d8'
SIZE = 3388466
VERSION = '1.0.0'
WITH_ROLES_VERSION = '1.1.0'
TYPED_ROLES_VERSION = '1.2.0'
VISIBILITY_ROLES_VERSION = '1.3.0'
PROFILE_PREFIX = 'profile_eliza_chapter_menu:windows-steam-716500-chapter-labels-'
PROFILES = {PROFILE_PREFIX+locale:locale for locale in LOCALES}
TYPED_PROFILES = {identity+'-typed-roles':locale for identity,locale in PROFILES.items()}
VISIBILITY_PROFILES = {identity+'-visibility':locale for identity,locale in TYPED_PROFILES.items()}
MAX_OUTPUT = 8*1024**2


def selected(profile,plan,extras):
    version = profile['version']
    locale = PROFILES.get(profile['profile_id']) if version in (VERSION,WITH_ROLES_VERSION) else None
    if version == TYPED_ROLES_VERSION:
        locale = TYPED_PROFILES.get(profile['profile_id'])
    if version == VISIBILITY_ROLES_VERSION:
        locale = VISIBILITY_PROFILES.get(profile['profile_id'])
    if locale is None:
        return None
    if extras or len(plan['files'])!=1:
        raise PatchError('invalid_outputs')
    item, = plan['files']
    if (item['name'],item['path'],item['size'],item['sha256'])!=(SOURCE,SOURCE,SIZE,BASELINE):
        raise PatchError('source_changed')
    return (locale,True) if version in (WITH_ROLES_VERSION,TYPED_ROLES_VERSION,VISIBILITY_ROLES_VERSION) else locale


def copy_ranges(before,after,locale,with_roles=False):
    if len(before)!=SIZE or sha256(before).hexdigest()!=BASELINE or not 0<len(after)<=MAX_OUTPUT:
        raise PatchError('source_changed')
    from plugins.vn_zachtronics_text.eliza_chapter_menu import ElizaChapterMenu, config
    if with_roles:
        from plugins.vn_zachtronics_text.eliza_role_continuation import ElizaRoleContinuation
        codec = ElizaRoleContinuation()
    else:
        codec = ElizaChapterMenu()
    settings = config(locale)
    try:
        old, new = (codec.parse(raw,settings) for raw in (before,after))
        old_units = {unit.key:unit.source for unit in old.units}
        replacements = {unit.key:unit.source for unit in new.units if unit.source!=old_units.get(unit.key)}
        if codec.render(old,replacements,settings)!=after or not replacements:
            raise PatchError('output_changed')
    except FormatError as error:
        raise PatchError('output_changed') from error
    old_cursor = new_cursor = 0
    old_offset = new_offset = len(old.state.bom)
    copies = [(0,0,len(old.state.bom))] if old.state.bom else []
    for past,current in zip(old.state.spans,new.state.spans,strict=True):
        if past.key not in replacements:
            continue
        start = past.cell.start
        fresh_start = current.cell.start
        stock = old.state.text[old_cursor:start].encode()
        if stock!=new.state.text[new_cursor:fresh_start].encode():
            raise PatchError('output_changed')
        if stock:
            copies.append((old_offset,new_offset,len(stock)))
        old_cursor,new_cursor = past.cell.end,current.cell.end
        old_offset += len(stock)+len(old.state.text[start:old_cursor].encode())
        new_offset += len(stock)+len(new.state.text[fresh_start:new_cursor].encode())
    tail = old.state.text[old_cursor:].encode()
    if tail!=new.state.text[new_cursor:].encode() or old_offset+len(tail)!=len(before) or new_offset+len(tail)!=len(after):
        raise PatchError('output_changed')
    if tail:
        copies.append((old_offset,new_offset,len(tail)))
    return tuple(copies)


def write(item,original,target,output,selection,check):
    if item['path']!=SOURCE or item['name']!=SOURCE:
        raise PatchError('invalid_outputs')
    original.seek(0)
    target.seek(0)
    before,after = original.read(SIZE+1),target.read(MAX_OUTPUT+1)
    expected = {'size':len(after),'sha256':sha256(after).hexdigest()}
    if item['original']!={'size':SIZE,'sha256':BASELINE} or item['output']!=expected:
        raise PatchError('invalid_outputs')
    locale,with_roles = selection if isinstance(selection,tuple) else (selection,False)
    choices = copy_ranges(before,after,locale,with_roles)
    return encode(BytesIO(before),BytesIO(after),output,len(before),len(after),choices,check)
