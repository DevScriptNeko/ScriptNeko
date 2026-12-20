"""Read explicit actor references from the pinned OPUS graph layout.

SPDX-License-Identifier: GPL-3.0-only
"""
from json import loads
from struct import unpack_from

from scriptneko.sdk import GameAssetError

from .opus_story import LABEL, UID

ACTOR_TYPE = 82
GRAPH_TYPE = 110
ACTOR_SCRIPT = (1, 1493)
GRAPH_SCRIPT = (1, 893)
MAX_OBJECT = 2 * 1024 * 1024


def wire_string(data, offset, limit):
    if offset + 4 > len(data):
        raise GameAssetError('metadata', 'Truncated OPUS native string')
    size, = unpack_from('<I', data, offset)
    end = offset + 4 + size
    aligned = (end + 3) & ~3
    if size > limit or aligned > len(data) or any(data[end:aligned]):
        raise GameAssetError('metadata', 'Invalid OPUS native string extent')
    try:
        return data[offset + 4:end].decode('utf8'), aligned
    except UnicodeError as error:
        raise GameAssetError('metadata', 'Invalid OPUS native string encoding') from error


def read_nodes(raw, offset):
    payload, _ = wire_string(raw, offset, MAX_OBJECT)
    try:
        graph = loads(payload)
    except (ValueError, RecursionError) as error:
        raise GameAssetError('metadata', 'Invalid OPUS dialogue graph JSON') from error
    if not isinstance(graph, dict) or not isinstance(graph.get('nodes'), list):
        raise GameAssetError('metadata', 'Invalid OPUS dialogue graph nodes')
    return graph['nodes']


def collect(serialized, source, index, scenes=()):
    actors, graphs, conflicts = {}, [], set()
    total = 0
    for member in index.members:
        if member.state.class_id != 114 or member.state.type_id not in (ACTOR_TYPE, GRAPH_TYPE):
            continue
        total += member.size
        if (not 36 <= member.size <= MAX_OBJECT or total > 64 * 1024**2
                or len(graphs) > 4096 or len(actors) > 4096):
            raise GameAssetError('limit', 'OPUS actor graph exceeds its byte or object budget')
        raw = serialized.read(source, index.state.data_offset + member.state.relative_offset, member.size)
        script = unpack_from('<iq', raw, 16)
        name, offset = wire_string(raw, 28, 4096)
        if member.state.type_id == ACTOR_TYPE and script == ACTOR_SCRIPT:
            uid, _ = wire_string(raw, offset, 36)
            if not UID.fullmatch(uid) or not LABEL.fullmatch(name):
                continue
            if uid in actors and actors[uid] != name:
                conflicts.add(uid)
            actors[uid] = name
        elif member.state.type_id == GRAPH_TYPE and script == GRAPH_SCRIPT:
            graphs.append(read_nodes(raw, offset))

    for stream, scene_index in scenes:
        graph_types = {}
        for member in scene_index.members:
            if member.state.class_id != 114 or member.size < 36:
                continue
            offset = scene_index.state.data_offset + member.state.relative_offset
            type_id = member.state.type_id
            if type_id not in graph_types:
                script = serialized.read(stream, offset + 16, 12)
                graph_types[type_id] = unpack_from('<iq', script) == GRAPH_SCRIPT
            if not graph_types[type_id]:
                continue
            total += member.size
            if member.size > MAX_OBJECT or total > 64 * 1024**2 or len(graphs) >= 4096:
                raise GameAssetError('limit', 'OPUS external scene graphs exceed their byte or object budget')
            raw = serialized.read(stream, offset, member.size)
            if unpack_from('<iq', raw, 16) != GRAPH_SCRIPT:
                raise GameAssetError('metadata', 'OPUS scene graph script identity changed')
            _, offset = wire_string(raw, 28, 4096)
            graphs.append(read_nodes(raw, offset))

    speakers, ambiguous = {}, set()
    for nodes in graphs:
        for node in nodes:
            if not isinstance(node, dict) or node.get('$type') != 'NodeCanvas.DialogueTrees.StatementNode':
                continue
            uid, ref = node.get('_UID'), node.get('actorRef')
            if type(uid) is not str or not UID.fullmatch(uid):
                continue
            if node.get('anonymous'):
                ambiguous.add(uid)
                continue
            label = node.get('_actorName')
            if type(label) is not str or not LABEL.fullmatch(label):
                actor = ref.get('uid') if isinstance(ref, dict) else None
                label = actors.get(actor) if type(actor) is str and actor not in conflicts else None
            if label is None:
                continue
            if uid in speakers and speakers[uid] != label:
                ambiguous.add(uid)
            speakers[uid] = label
    return {uid: label for uid, label in speakers.items() if uid not in ambiguous}
