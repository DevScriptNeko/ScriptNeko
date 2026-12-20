# SPDX-License-Identifier: GPL-3.0-only
"""Build-pinned independently identified English MES glyphs."""
from string import ascii_lowercase, ascii_uppercase, digits


# These sequential bands were recognized independently against the installed
# font's glyph textures. The only other glyph in a native name prefix is 69.
BASE='\u3000'+digits+ascii_uppercase+ascii_lowercase+' '
NAME_MAP=dict(enumerate(BASE)) | {69:'?'}
assert len(BASE)==64
# Plain punctuation whose local glyph silhouettes/baseline and standard role
# allow it to be projected. Conservative omissions stay exact opaque indices.
TEXT_MAP=NAME_MAP | {
    64:'/',65:':',66:'-',67:';',68:'!',70:"'",71:'.',73:'#',74:'%',
    76:'*',77:'&',79:'(',80:')',83:'>',84:'+',85:'<',88:'=',92:',',93:'[',95:']',
    216:'「',217:'」',218:'『',219:'』',230:'♪',406:'∞',
    430:'△',432:'▽',433:'▼',471:'♯',650:'ü',654:'ß',655:'ö',
}


def display_name(codes):
    if any(code not in NAME_MAP for code in codes):
        return None
    text=''.join(NAME_MAP[code] for code in codes)
    if not text.strip():
        return None
    return text


