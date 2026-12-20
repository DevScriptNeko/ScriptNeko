# SPDX-License-Identifier: GPL-3.0-only
"""Issue compact stock-relative patches for the two exact Ciconia 1.15 script recipes."""
from hashlib import sha256
import re

from .delta import BLOCK
from .delta_shifted_xor import encode
from .errors import PatchError
from .reader import require


PROFILE = 'profile_ciconia_phase1_localization:manual-{}-reviewed-ui-pscript'
COMBINED_PROFILE = ('profile_ciconia_phase1_localization:manual-en-reviewed-ui-and-nine-prepared-films', '1.16.0')
LOCALES = {(PROFILE.format(locale),'1.15.0'):locale for locale in ('en','ja')}
LOCALES[COMBINED_PROFILE] = 'en'
DUAL_OPENING_PROFILE = ('profile_ciconia_phase1_localization:manual-en-reviewed-ui-and-dual-opening', '1.17.0')
LOCALES[DUAL_OPENING_PROFILE] = 'en'
TRIPLE_OPENING_PROFILE = ('profile_ciconia_phase1_localization:manual-en-reviewed-ui-and-three-opening-windows', '1.18.0')
LOCALES[TRIPLE_OPENING_PROFILE] = 'en'
NAME = 'pscript.dat'
SIZE = 5652833
SHA = '87a3dbdd5644aacf995c27d494181a8334980f726b6ce3e8ad6b3ee62971b0d6'
MAX_OUTPUT = 64*1024**2
LINE_COUNT = 132297
TRANSFORM = bytes(value^0x84 for value in range(256))
NL = b'\x8e'
EN_CHOICE,JA_CHOICE = 44473,44471
MUSIC_LINES = frozenset((7537,7600,7622,7664,7686,7708,7749,7791,7812,7834,7855,7937,7979,8022,8127))
PROTECTED_ENGLISH = frozenset((91407,91421,91435,91454,91462,91469,91487,91495,91502,91515,91522,91529,
    91550,91557,91564,91571,91582,91589,91596,91603,91610,91621,91628,91635,91658,91667,91676,91685,
    101109,101114,101119,101124,116982))
SELECT = re.compile(rb'select "([^"\r\n]+)",\*scenario_jump_name,"([^"\r\n]+)",\*scenario_start')
MUSIC = re.compile(rb'([ \t]*if %cur_language = 0 lsp bgm_title_lsp,":s(?:/[0-9]{1,3},[0-9]{1,3},0;)?'
    rb'#[0-9A-Fa-f]{6}\^[^"\r\n\[\]^]+\[)([^"\r\n\[\]^]+)(\]\^",%bgm_x,%bgm_y1(?:[ \t]*\+[ \t]*[0-9]+)?[ \t]*)')


def matches(profile):
    return (profile['profile_id'],profile['version']) in LOCALES


def combined_archive(profile, name):
    return (profile['profile_id'],profile['version']) in (COMBINED_PROFILE,DUAL_OPENING_PROFILE,TRIPLE_OPENING_PROFILE) and name in ('arc.nsa','arc2.nsa')


def choice(line,locale):
    found = SELECT.fullmatch(line)
    prefix = b'^' if locale=='en' else ('\u3000'*6).encode('utf-8')
    return found is not None and all(text.startswith(prefix) and len(text)>len(prefix)
        and b'^' not in text[len(prefix):] for text in found.groups())


def authorized_change(locale,ordinal,before,after):
    old,new = before.translate(TRANSFORM),after.translate(TRANSFORM)
    if ordinal==(EN_CHOICE if locale=='en' else JA_CHOICE):
        return choice(old,locale) and choice(new,locale)
    if locale!='en':
        return False
    if ordinal in MUSIC_LINES:
        first,second = MUSIC.fullmatch(old),MUSIC.fullmatch(new)
        return bool(first and second and (first[1],first[3])==(second[1],second[3]))
    unindented = old.lstrip(b' \t')
    prefix = old[:len(old)-len(unindented)]+b'langen^'
    return ordinal not in PROTECTED_ENGLISH and unindented.startswith(b'langen^') and new.startswith(prefix)


def same_extents(original,target,locale,checkpoint):
    before,after = original.split(NL),target.split(NL)
    require(len(before)==len(after)==LINE_COUNT and before[-1]==after[-1]==b'', 'invalid_outputs')
    ranges = []
    source = destination = 0
    for ordinal,(old,new) in enumerate(zip(before,after,strict=True),1):
        if ordinal%1024==0:
            checkpoint()
        if old==new:
            if ordinal==LINE_COUNT:
                break
            width = len(old)+1
            if ranges and ranges[-1][0]+ranges[-1][2]==source and ranges[-1][1]+ranges[-1][2]==destination:
                start,output,count = ranges[-1]
                ranges[-1] = start,output,count+width
            else:
                ranges.append((source,destination,width))
        else:
            require(authorized_change(locale,ordinal,old,new), 'invalid_outputs')
        source += len(old)+1
        destination += len(new)+1
    require(source==len(original) and destination==len(target) and bool(ranges), 'invalid_outputs')
    return ranges


def write(profile,item,original,target,output,checkpoint=None):
    check = checkpoint or (lambda:None)
    locale = LOCALES.get((profile['profile_id'],profile['version']))
    start,end = item['original'],item['output']
    require(locale is not None and item['name']==item['path']==NAME and start['size']==SIZE and start['sha256']==SHA
            and 2*BLOCK<=end['size']<=MAX_OUTPUT, 'invalid_outputs')
    original.seek(0)
    stock = original.read(SIZE+1)
    require(len(stock)==SIZE and sha256(stock).hexdigest()==SHA, 'source_changed')
    target.seek(0)
    changed = target.read(end['size']+1)
    require(len(changed)==end['size'] and sha256(changed).hexdigest()==end['sha256'], 'output_changed')
    require(b'\x89' not in changed, 'invalid_outputs')
    try:
        changed.translate(TRANSFORM).decode('utf-8')
    except UnicodeError as error:
        raise PatchError('invalid_outputs') from error
    copies = same_extents(stock,changed,locale,check)
    result = encode(original,target,output,SIZE,len(changed),copies,check)
    require(result['original_sha256']==SHA and result['output_sha256']==end['sha256'] and not result['literal_bytes'],
            'output_changed')
    return result
