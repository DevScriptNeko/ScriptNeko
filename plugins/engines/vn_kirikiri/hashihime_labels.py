# SPDX-License-Identifier: GPL-3.0-only
"""Reviewed literal labels and exact visual/audio gaps in localized Hashihime."""
from hashlib import sha256
import re
import unicodedata


MENUS = 'system/Menus.tjs'
HISTORY = 'system/Override.tjs'
TJS = frozenset((MENUS, HISTORY))
_TEMPLATES = {
    '5094f0515546b08dbb8139bcde764d580354003246fd65c03a3978af68cc60ce': 'system/Override.tjs',
    '85a83f4679f790097bf91595b20f757fa2a989326ef8a8ce84e8fa7afb799523': 'system/Menus.tjs',
    '96d3dae6fe8aec7b0972de21c169f05d594c35937c93eee3b6e647323250a65d': 'system/Menus.tjs',
}
# Line number -> distance to the explicit name. Several scripts share a line number.
_DISTANCE = {
    57: 3, 58: 3, 135: 3, 139: 3, 301: 3, 312: 3, 381: 5, 399: 5,
    1429: 3, 1487: 3, 1583: 2, 1657: 2, 1658: 2, 1972: 3, 2071: 3, 2166: 5,
    2180: 5, 2281: 3, 2295: 2, 2302: 2, 2350: 3, 2351: 3, 3114: 2, 3261: 2,
    3264: 2, 3272: 2, 3335: 3, 3373: 2, 3374: 2, 3439: 3, 3440: 3, 6600: 2,
    6761: 2, 6770: 2,
}
# Pin all intervening bytes and the complete suffix on the same display page.
# Voice, sprite and audio IDs are never used as sources of names.
_BRIDGES = frozenset({
    '00be7bcd0b875c07c8fe39c9113300bb48ca0ab5dddc0ca4e763cf32218d233f',
    '00e235a6e10cf2a0b5f19984dd99d4241d4ec877119e6fa9ea6713b7511bf8a7',
    '05b26436d661ca7bedd66ed950aae283581882cb420883d077c61d4a1556452b',
    '081ff81174ac04c26b1cd0e34d954a9d9d05698bc3d27c450a189d68998e908b',
    '0a68223c3e6bbcc114e0d8ec39cab0af9d0430109bdaee45654b1d65132a5c1f',
    '0c0efd82be5bddf668368dfb01c09c76ad58e76786accfd4eddd660fdf4a81eb',
    '12600c5749bd879de4c189f0d34471c5d8fdd57fdfddcacfc47510f71eb2b997',
    '14bc1543d52fdb4e06077056f7e34f6372ebab5b6f1db1181305c567d49c53c4',
    '376343c0718ac3b54a848c45075306073f823b9dc57037e78b0bc5e8b374370b',
    '3cea05b85e7016901e05bdf86ee80e3b6280ed19848ac123857e522ed94d18f7',
    '4adf3380ba38a2c80d08677d3ce14c13961743f59f170e9556e61029dda5a5c3',
    '503779421276f750213fb836c9c59aa48e520a5106d62233c8ebf24575c2e8b3',
    '53bd784d0fd1a21a934f1148615de6951298682961db7c627f84a4054bd369a1',
    '5d0ba50e3cf05aa980af8b67bdadcd7652d4b90722427a32d9d983a3a473359a',
    '6209a83d95930926021cee7306eb451adb023abac19cedd43b82acd98f210f79',
    '6342b4a7d63a33fb1248d69906e222a01a0e06347412e05e39479f08d776f8e2',
    '65998b79479bf3b44f752fb119db49e02524a7cfe01f679586fe73dae93c9a82',
    '6b217da3167c862c539fac11421d6ec60cf37499a22ca1c946ff0fbe327e025b',
    '7ad230e944fffd06fde4d7080dbe666f62ca66212cfa9d9eb262b2a9c6e9603a',
    '8360ed6147891d35cb2ff5250771c0cabe79289c5937695f79fa614ac3c5796b',
    '8cf676f69813c8fae5b2e426c65affbc18ff1801582c0e0c6b55bad9254242f1',
    '9101d97ce734332cb04c3292d5882a73b13690a6a29aeb4961114857340dfa90',
    '940fa71dcdbcbf383d1d34753018da8a5b286d841d64e5297ea4f149ec8a43d7',
    '96ae9d913a36d3b1bb531ee9b68d1b32186187d45dafc8def1fad80f4d5a1ec4',
    'a046714451f3b24d70dfd0a65db422b8131e9e4f25120b46adbe527a96dece1a',
    'a80a1e0fac2fd8b6b94c3615be970190de820131e6b98427bd636b99ad2151d7',
    'b7fb4a807f7e1af21d850a7500e3314df8790a646354714471ff6e45a62f2f20',
    'b9b11be47a656bca6ca7b62b4e5889877c9f89004e883b622424f7a79d0aebe7',
    'bbb249e8e7f761ee77c318a3e90f4822a702e197fa2447b51aff49bc65bf757a',
    'd04e4cc10abd534d0755b68eba0f24496c48104aaf9539f1044489ba6833544e',
    'd0dd8b196a73957c157fd85dd1d877a420898673fdfa360bdb28da09ea57d5e6',
    'd20d290b5fa6f9bfc35653d94441c0fd3cf1a0a55f6545499a3d3a6c6a8986e4',
    'd8e62b1cfe77d35257a5f8d5c711f7f17afa1b984e4590f74c0e1e9919ba410d',
    'dca25e5fbc82ac192815d763e3f544ce3b167926bf48028fdfa2b0cada83cf36',
    'e56113e2ad012f54045829eee76a64ff1881518046b29c82d494c318ff0ba603',
    'f86b978eb28957114aa4b91cfa24fd76984a20df9348b7bc8470261b8283d488',
})


def anchor(lines, line, distance):
    row = lines[line - 1]
    end = row.find('[')
    if end <= 0 or '[np][er][hr]' not in row[end:]:
        return None
    content = ''.join(lines[line - distance - 1:line - 1]) + '\0' + row[end:]
    return sha256((str(line) + '\0' + content).encode('utf-8')).hexdigest()


def explicit(lines, line, speaker):
    distance = _DISTANCE.get(line)
    if not distance or line <= distance or anchor(lines, line, distance) not in _BRIDGES:
        return None
    header = lines[line - distance - 1]
    match = re.match(r'\[(名前[ \t]+[^\]\r\n]+)\]', header)
    return speaker(match[1]) if match else None


def valid(key, value):
    if (type(value) is not str or not 0 < len(value) <= 96 or value != value.strip()
            or not any(c.isalnum() for c in value) or not value.isprintable()
            or not all(c in " .,:!?()-–—…。、！？：，（）'’&" or unicodedata.category(c)[0] in 'LMN'
                       for c in value)):
        return False
    if key == 'ui-label-exit-inline':
        return value.count('&') == 1 and (value.partition('&')[2][:1]).isalnum()
    if key == 'ui-label-system-inline':
        return '&' not in value and value[:1].isalnum()
    return '&' not in value


def shape(text):
    if len(text) > 16384 or '\0' in text or '[np][er][hr]' in text:
        return None
    lines = text.splitlines(keepends=True)
    if len(lines) == 127:
        name = HISTORY
        fields = ((92, 'close'),)
    elif len(lines) == 213:
        name = MENUS
        fields = ((9, 'system'), (58, 'exit'))
    else:
        return None
    start, parts, spans = 0, [], []
    for line, label in fields:
        hit = re.search(r'"([^"\\\r\n]{1,105})"', lines[line - 1])
        if not hit:
            return None
        offset = sum(map(len, lines[:line - 1]))
        left, right = offset + hit.start(1), offset + hit.end(1)
        if name == MENUS:
            if hit[1].endswith('(&S)' if label == 'system' else '(&X)'):
                right -= 4
            else:
                if label == 'system':
                    if not hit[1].startswith('&'):
                        return None
                    left += 1
                label += '-inline'
        key = 'ui-label-' + label
        if not valid(key, text[left:right]):
            return None
        spans.append((key, left, right))
        parts.extend((text[start:left], '\0'))
        start = right
    parts.append(text[start:])
    return name, tuple(spans), sha256(''.join(parts).encode('utf-8')).hexdigest()


def match(text):
    layout = shape(text)
    if layout and _TEMPLATES.get(layout[2]) == layout[0]:
        return layout[:2]
    return None
