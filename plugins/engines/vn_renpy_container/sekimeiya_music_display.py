# SPDX-License-Identifier: GPL-3.0-only
"""Stage music display names while retaining the exact playback identities."""

import ast
from hashlib import sha256
import json
from struct import pack
import zlib

from scriptneko.sdk import Cancellation
from .compiled import _frame, _metadata
from .compiled_graph import parse_graph


DIALECT = 'rpyc-7.4.4.1439-unlocked-literals-v1'
SETUP = 'scripts/setup_music.rpyc'
SCREENS = 'scripts/screens_musicroom.rpyc'
SETUP_SOURCE = 'b0618a7f431359ea35ed8ee55de1a5e4c47193f4b5dd150f9cbfb040fd237c1b'
LINEAGE = {
    SETUP: (68, '82f78eefada4ca3d76975de968a7d5f6bce696511c907b4a32f758be0ae70b12',
            '589f418629e95deeb7ac411dc98ebff4', '5ef47b7b66e9f47683ab5712e33bf53ac82e99b4de2aa7397483a70738b46967', (36,)),
    SCREENS: (3780, 'd24f24344357b0975d6266a656ba456ff11c909b3203739f3aa243227ace47ed',
              'c7d4d7e8d195b77dfb113dce07a3dfa0', '43d7d4c2151be62ac809bf975bc2911f911760c3082429e7863005d1bf73d486',
              (665,2518)),
}
TOP = '# ScriptNeko music display mapping\n_scriptneko_music_display = '
BOTTOM = ('\n\n_scriptneko_music_ordinals = {entry.name: index for index, entry in enumerate(all_music_entries)}\n'
          'def ScriptNekoMusicDisplay(name):\n'
          '    return _scriptneko_music_display.get(_scriptneko_music_ordinals.get(name), name)\n'
          '# End ScriptNeko music display mapping\n\n')
INSERT = 'def PlayMusic('
PLAYBACK_LABEL = 'store.bgm_name = "{} (by {})".format(found_entry.name, found_entry.artist)'
DISPLAY_LABEL = 'store.bgm_name = "{} (by {})".format(ScriptNekoMusicDisplay(found_entry.name), found_entry.artist)'
DISPLAY_SCREENS = {
    665: ('(musicroom_entries[mr.get_entry_idx()].name)',
          '(ScriptNekoMusicDisplay(musicroom_entries[mr.get_entry_idx()].name))'),
    2518: ('"{:02d}. {:s}".format(num+1, entry.name)',
           '"{:02d}. {:s}".format(num+1, ScriptNekoMusicDisplay(entry.name))'),
}


def pin(value):
    return sha256(value if type(value) is bytes else value.encode('utf-8')).hexdigest()


def require(condition, message):
    if not condition:
        raise ValueError(message)


def checked_frame(raw, document):
    count, inactive, trailer, rest, indices = LINEAGE[document]
    require(type(raw) is bytes and 0 < len(raw) <= 512 * 1024, 'Unexpected native music document bytes')
    frame = _frame(raw, DIALECT)
    require(pin(frame.inactive) == inactive and frame.trailer.hex() == trailer,
            'Music document metadata disagrees with the admitted source')
    graph = parse_graph(frame.payload, Cancellation(), symbolic_items=True, ascii_int=True)
    _metadata(graph)
    require(len(graph.nodes) == count, 'Music document graph count changed')
    previous, other, selected = 0, sha256(), {}
    for index in indices:
        node = graph.nodes[index]
        require(node.kind == 'unicode' and 0 < len(node.value) < 100_000,
                'Unexpected native music expression shape')
        encoded = node.value.encode()
        require(frame.payload[node.start:node.stop] == b'X' + pack('<I',len(encoded)) + encoded,
                'Native music expression uses a different storage layout')
        other.update(frame.payload[previous:node.start])
        previous = node.stop
        selected[index] = node
    other.update(frame.payload[previous:])
    require(other.hexdigest() == rest, 'Native music bytes outside the admitted display owners changed')
    return frame, selected


def fields(program):
    require(pin(program) == SETUP_SOURCE, 'Original playback program differs')
    tree = ast.parse(program)
    lines = program.encode('utf-8').splitlines()
    names = {}
    valid_calls = set()
    for row in tree.body:
        if not isinstance(row,ast.Expr) or not isinstance(row.value,ast.Call):
            continue
        call = row.value
        target = call.func
        if not (isinstance(target,ast.Attribute) and target.attr=='append'
                and isinstance(target.value,ast.Name) and target.value.id=='all_music_entries'):
            continue
        require(len(call.args)==1 and not call.keywords, 'The authored track order differs')
        item, = call.args
        require(isinstance(item,ast.Call) and isinstance(item.func,ast.Name) and item.func.id == 'MusicEntry',
                'A track list item is not its exact authored entry')
        valid_calls.add(id(target))
        title, = (keyword.value for keyword in item.keywords if keyword.arg == 'name')
        require(isinstance(title,ast.Constant) and type(title.value) is str and title.lineno == title.end_lineno
                and title.value not in names, 'Track display identity is not a unique authored source literal')
        token = lines[title.lineno-1][title.col_offset:title.end_col_offset].decode('utf-8')
        require(ast.literal_eval(token) == title.value, 'Track key literal differs from its native Python representation')
        names[title.value] = len(names)
    require(len(names) == 66 and len({key.casefold() for key in names}) == len(names),
            'Original track identity table is incomplete')
    require(not any(isinstance(node,ast.Attribute) and isinstance(node.value,ast.Name)
                    and node.value.id=='all_music_entries' and id(node) not in valid_calls for node in ast.walk(tree)),
            'An additional track list operation prevents safe ordinal display labels')
    return names


def inspect_setup(raw):
    frame, nodes = checked_frame(raw,SETUP)
    program = nodes[36].value
    if TOP in program:
        head, tail = program.split(TOP)
        literals, tail = tail.split(BOTTOM)
        restored = (head + tail).replace(DISPLAY_LABEL, PLAYBACK_LABEL)
        names = fields(restored)
        local = ast.literal_eval(literals)
        require(type(local) is dict and all(type(index) is int and 0 <= index < len(names) for index in local)
                and all(valid_title(v) for v in local.values()),
                'Local music titles are not a bounded literal map')
        titles = tuple(names)
        data = {titles[index]:value for index,value in local.items()}
        require(render_program(restored,names,data) == program, 'Music title projection is not canonical')
        return frame,nodes,restored,names,data
    return frame,nodes,program,fields(program),{}


def valid_title(value):
    return type(value) is str and 0 < len(value) <= 180 and not any(
        ord(char)<32 or 0xD800<=ord(char)<=0xDFFF or char in '[]{}' for char in value)


def render_program(program,names,translated):
    require(set(translated) <= set(names) and all(valid_title(value) for value in translated.values()),
            'Use plain local music labels tied to the original display identities')
    if not translated:
        return program
    require(program.count(INSERT) == program.count(PLAYBACK_LABEL) == 1, 'The exact view label routing differs')
    rendered = '{\n' + ''.join(f'    {names[name]}: u{json.dumps(value,ensure_ascii=True)},\n'
                             for name,value in translated.items()) + '}'
    return program.replace(PLAYBACK_LABEL,DISPLAY_LABEL).replace(INSERT,TOP+rendered+BOTTOM+INSERT)


def native_write(frame,nodes,edits):
    output, previous = bytearray(),0
    for index,node in nodes.items():
        replacement = edits[index].encode()
        output.extend(frame.payload[previous:node.start])
        output.extend(b'X'+pack('<I',len(replacement))+replacement)
        previous = node.stop
    output.extend(frame.payload[previous:])
    active = zlib.compress(output,9)
    return (b'RENPY RPC2'+pack('<III',1,46,len(frame.inactive))
            +pack('<III',2,46+len(frame.inactive),len(active))+bytes(12)+frame.inactive+active+frame.trailer)


def rewrite(setup, screens, translated):
    native, setup_nodes, original, names, _ = inspect_setup(setup)
    gui, screen_nodes = checked_frame(screens,SCREENS)
    for index,node in screen_nodes.items():
        require(node.value in DISPLAY_SCREENS[index], 'A visible stock music title expression differs')
    if not translated:
        return setup, screens
    modified = render_program(original,names,translated)
    return native_write(native,setup_nodes,{36:modified}), native_write(gui,screen_nodes,
        {key: DISPLAY_SCREENS[key][1] for key in screen_nodes})
