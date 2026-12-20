# SPDX-License-Identifier: GPL-3.0-only
"""Preserve Amrilato English practice references on native RPYC export."""
import re
from hashlib import sha256
from .compiled import _controls, _frame, TRANSLATE_SAY_VARIANT
from scriptneko.sdk import FormatError

# Reserve a conservative superset of native name tokens. Keep art annotations
# atomic, since the renderer may remove them independently of ordinary tags.
ATOM=re.compile(r'\{art\}[^{}]*\{/art\}|<[A-Za-z0-9_ ]{1,128}>')

def shape(text):
    if type(text) is not str or len(text)>65536:
        raise FormatError('literal','Expected bounded Amrilato dialogue')
    whole=_controls(text)
    if whole is None:
        raise FormatError('literal','Unrecognized control sequence')
    parts=[];pos=0;tokens=[]
    for match in ATOM.finditer(text):
        before=text[pos:match.start()]
        control=_controls(before)
        atom=match.group()
        if control is None or any(c in before for c in ('<','>','{art}','{/art}')):
            raise FormatError('literal','Unqualified practice marker or nested rendering control')
        parts.append((control[0],atom))
        tokens.extend(control[0])
        inner=_controls(atom)
        if inner is None:
            raise FormatError('literal','Malformed annotation')
        tokens.extend(inner[0])
        pos=match.end()
    tail=text[pos:]
    control=_controls(tail)
    if control is None or any(c in tail for c in ('<','>','{art}','{/art}')):
        raise FormatError('literal','Unqualified practice marker or nested rendering control')
    tokens.extend(control[0])
    if tuple(tokens)!=whole[0]:
        raise FormatError('literal','A fragment overlaps another native text control')
    return tuple(parts),control[0]

def check(original,proposed):
    if proposed==original and type(proposed) is str:return
    if shape(original)!=shape(proposed):
        raise FormatError('literal','Keep all Amrilato practice references and text controls in order')

# Pin the unchanged inactive slot, not the editable payload. All four
# languages share the same definitions, but their inactive slots differ.
DEFINITIONS = (('01define.rpyc', 'cca93c296b3b6339ff63f564ac3adf4af6f7340099dede0008d1e40f8dc1771d'),)
ENGLISH = frozenset((
    '358593297f280fca92fda8c276c282b323d0414e48ec7ad8c09eb901b2511470',
    '284aa5ee1ad1b28aba29dbdaa6e32b9be6afdd51e19ef9e9eb11eb0a18b30535',
    '1f163d69ab459453e8195ccd9d547e9c90dc4cddadef06cc5f20cf7b248783ef',
    'c1e1fc5eb604f70c21b703b86e6791d6d6a0aebd0fc0e92b7bd71ad8cb7d8d35',
    'a77adacd203c16f420527e8f65ea2e9f9ed6deeb0f1de34df62dfa9a181dec93',
    '34231e202cd0a308451dc34692505b219846206235092de23a1a367fc9fe1c31',
    'feb29da01e9a12a2be80b17feb04492d875cf6a5a877f504ef7673a3fb4d9fdb',
    'cf85163584ceef69aae270501908032cc62384381114e94e510316797ac5abd3',
    '71c7dd7c5e60f0651f808e05545acb2fba8b0941e41e2c5e11e722ac1486c692',
    'd3e41f7dfdb67e94dc916ff99dabacc90adb4b9714d6a434c8cf412577de7951',
    '0706138bf223bc44deb2149d059e732b1108162886416ad3b0e067299db32284',
    'e554a2c9f986f590745ccf19b085ae40bd50ec84dabc2cb1594079e408fd1277',
    'd4744e4c11c8b62c57689fc94bf916c5f915d07cf08db78d09c1ecfa80e4265e',
    '86bdefd8ccd7b2b263fce617647672030ac42c06db0a691b9b6713dcf892e735',
    'a9b84b5b8ad22771d05f180a1742e37e6f33a1cd977eb56eb36ec8671c4cdee7',
    '7dff7a60b168fdf302b7147757ed667fe63321eb86fcde30eb7b3f2a93ca1266',
    'b879091560707b6bbf9272a7f81cb7c84795e7fc4c50faa62e554b47b10bd9cf',
    '208c5a7b07b099285ba5fe79da29570067480833c29f18dcfa80fc35918c6c25',
    '7f3b42a86f4aaaf54b34858e2bf3f395851a3aba0983b025ba266192b928dd15',
    'aead44a45c9a0190dbb474fc8d503d750d1a6aef604415d5ad031b0658ea59f3',
    '837a768a80fcc0a7c145c538b6ea4da036c42ba5e7830aac480aca4ca770a18d',
    '29e6a30fefdfd8c40f4a07d48bad34da8be7dfd27d9cf1fe390cc228c4515725',
    'a41ce453fe2fae54dbc22a7b490004c8894041267b7186878c1733ff233d58f7',
    'ea050ba06398733da1b691dcde8dc5c27f0f5bd50eddb299cf4f237a146e4f35',
    'ef918ffa7a996cd6f5094919a560f91de62fbd31136f20e5ac2c2e5424dfd287',
    '6d2e97da11c2706d8b4fdee3de0a90b077ad5a2e303661c442e9a56d065319aa',
    '4e037e2ba1ee9195f1d4930ca324c0cd274425bb5494825c7923c50167235ff5',
    '2cdae636b3298d395bf047a01923f5934b564908baefd682bfa164b92f4874ea',
    '34395a7babcdf95b46368179ccb00d81ed89ff7dd2591d70c6eef37b355b2b66',
    '86d7cee86f9fdfb877c1fb273bc0b4f09f9c51c50132ef2fb89c0284f7c2d374',
    '855415594da286d536977800fff71ed83535fb5d70dfc981b2108d5826e74726',
    '02aa43dc2d104db258ac96d3dfbbc3b4be12cf281cf7277c5a336482b9d22ded',
    'c9fc4419a2132cfb8b3375cefed2193dd2cb6114524aa71e1b48ca8eeb900ee9',
    '677845133f16e45589274638fc53db52b1495ef8a98522c27a3b797765266e0a',
))


def validate(frozen, raw, units, edits):
    if not edits or frozen[0] != TRANSLATE_SAY_VARIANT or frozen[2] != DEFINITIONS:
        return
    frame = _frame(raw, frozen[0])
    if sha256(frame.inactive).hexdigest() not in ENGLISH:
        return
    for unit in units:
        if unit.key in edits:
            check(unit.source, edits[unit.key])
