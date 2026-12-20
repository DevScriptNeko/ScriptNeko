# SPDX-License-Identifier: GPL-3.0-only
"""Independent metadata-only v15 format observer. No object-body reader/writer.

Functional facts: Perfare/AssetStudio d158e864b556b5970709c2a52e47944d53aa98a2,
MIT. No external implementation copied or translated. Strings stay opaque
except the exact engine label. This module has no file or network access.
"""
from collections import Counter
from hashlib import sha256
import json
import struct

MAX_PREFIX = 70 * 1024
MAX_TYPES, MAX_OBJECTS, MAX_NODES, MAX_EXTERNALS = 1024, 4096, 4096, 256
MIN_OBJECT_BYTES, MIN_TRAILER_BYTES = 25, 9


class Refusal(ValueError):
    def __init__(self, code): self.code = code; super().__init__('Explicit v15 metadata refused')


def need(value, code):
    if not value: raise Refusal(code)


def digest(value):
    return sha256(json.dumps(value, ensure_ascii=True, separators=(',', ':')).encode('ascii')).hexdigest()


class Reader:
    def __init__(self, raw, base=20): self.raw, self.base, self.pos = raw, base, 0
    def take(self, count):
        need(type(count) is int and 0 <= count <= len(self.raw) - self.pos, 'truncated_metadata')
        raw = self.raw[self.pos:self.pos + count]; self.pos += count; return raw
    def number(self, form): return struct.unpack('<' + form, self.take(struct.calcsize('<' + form)))[0]
    def count(self, maximum):
        value = self.number('i'); need(0 <= value <= maximum, 'count_limit'); return value
    def boolean(self):
        value = self.number('B'); need(value in (0, 1), 'unknown_boolean'); return bool(value)
    def align(self): return self.take((-self.base - self.pos) % 4)
    def string(self, maximum):
        end = self.raw.find(b'\0', self.pos, min(len(self.raw), self.pos + maximum + 1))
        need(end >= 0, 'string_bound'); raw = self.take(end - self.pos + 1)[:-1]; return raw


def parse(prefix, spec, progress=None, *, prefix_limit=MAX_PREFIX, object_limit=MAX_OBJECTS):
    observed = {} if progress is None else progress
    need(type(prefix) is bytes and 20 <= len(prefix) <= prefix_limit, 'prefix_bound')
    meta_size, physical, version, data_offset = struct.unpack_from('>4I', prefix)
    observed.update(serialized_version=version, endian_marker=prefix[16])
    need(version == 15 and prefix[16:20] == b'\0' * 4, 'explicit_v15_little_header')
    need((meta_size, physical, data_offset) == (spec['metadata_size'], spec['physical_bytes'], spec['data_offset']), 'saved_header_mismatch')
    need(len(prefix) == data_offset and 0 < meta_size <= data_offset - 20 <= physical - 20, 'metadata_extent')
    reader = Reader(prefix[20:20 + meta_size])
    engine_raw = reader.string(64)
    need(4 <= len(engine_raw) <= 64 and all(33 <= c <= 126 for c in engine_raw), 'engine_label')
    engine = engine_raw.decode('ascii'); target = reader.number('i')
    observed.update(exact_unity_label=engine, target=target)
    need(target in (5, 19), 'player_target')
    trees = reader.boolean(); type_count = reader.count(MAX_TYPES)
    observed.update(type_trees_enabled=trees, declared_type_count=type_count)
    types, by_class, total_nodes, tree_bytes = [], {}, 0, 0
    for ordinal in range(type_count):
        class_id = reader.number('i'); need(class_id not in by_class, 'ambiguous_legacy_type_key')
        script_hash = reader.take(16) if class_id < 0 else b''
        original_hash = reader.take(16)
        nodes, strings, hierarchy_hash = 0, 0, None
        if trees:
            nodes, strings = reader.count(MAX_NODES), reader.count(prefix_limit)
            encoded_nodes = reader.take(nodes * 24)
            previous = 0
            for number in range(nodes):
                level = encoded_nodes[number * 24 + 2]
                need(level <= 64 and (number != 0 or level == 0) and (not number or level <= previous + 1), 'type_tree_hierarchy')
                previous = level
            encoded_strings = reader.take(strings)
            # These are numeric local-buffer checks, without decoding names or
            # consulting a common-string resource/dictionary.
            for number in range(nodes):
                for field in (4, 8):
                    offset = struct.unpack_from('<I', encoded_nodes, number * 24 + field)[0]
                    if not offset & 0x80000000:
                        need(offset < strings and encoded_strings.find(b'\0', offset) >= 0, 'local_tree_string_extent')
            hierarchy_hash = sha256(encoded_nodes + encoded_strings).hexdigest()
            total_nodes += nodes; tree_bytes += len(encoded_nodes) + len(encoded_strings)
        row = [ordinal, class_id, bool(script_hash), sha256(script_hash + original_hash).hexdigest(), nodes, strings, hierarchy_hash]
        types.append(row); by_class[class_id] = ordinal
    observed.update(type_table_count=len(types), type_table_numeric_hash=digest(types),
        type_tree_nodes=total_nodes, opaque_tree_bytes=tree_bytes)
    count_field = reader.base + reader.pos
    object_count = reader.number('i')
    remaining = len(reader.raw) - reader.pos
    metadata_bound = max(0, (remaining - MIN_TRAILER_BYTES) // MIN_OBJECT_BYTES)
    object_bound = min(object_limit, metadata_bound)
    # A numeric observation must survive even when the following count is
    # refused. Every v15 object needs at least 25 bytes before alignment; the
    # two following table counts and final NUL string need at least nine.
    observed.update(declared_object_count=object_count, object_count_field_absolute=count_field,
        object_table_begin_absolute=reader.base + reader.pos, metadata_bytes_remaining=remaining,
        metadata_derived_object_bound=metadata_bound, absolute_object_cap=object_limit,
        effective_object_bound=object_bound)
    need(0 <= object_count <= object_bound, 'count_limit')
    objects, candidates, ids, extents = [], [], set(), []
    for ordinal in range(object_count):
        reader.align(); path_id = reader.number('q')
        offset_field = 20 + reader.pos
        relative = reader.number('I'); size_field = 20 + reader.pos
        size, type_id = reader.number('I'), reader.number('i')
        class_id, script_index, stripped = reader.number('H'), reader.number('h'), reader.number('B')
        need(path_id not in ids and type_id in by_class, 'object_identity_or_type_binding')
        need(type_id < 0 or class_id == type_id, 'unknown_legacy_class_binding')
        need(stripped in (0, 1), 'unknown_stripped_object_flag')
        need(relative <= physical - data_offset and size <= physical - data_offset - relative, 'object_extent')
        ids.add(path_id)
        if size: extents.append((relative, relative + size))
        row = [ordinal, path_id, class_id, type_id, relative, size, script_index, stripped, offset_field, size_field]
        objects.append(row)
        # Negative legacy script type bindings remain opaque, even if their
        # explicit class field names an otherwise interesting class.
        if type_id >= 0 and class_id in (28, 49): candidates.append(row)
    extents.sort()
    need(all(a[1] <= b[0] for a, b in zip(extents, extents[1:])), 'overlapping_objects')
    script_refs = []
    for _ in range(reader.count(object_limit)):
        file_index = reader.number('i'); reader.align(); local_id = reader.number('q')
        script_refs.append([file_index, local_id])
    externals = []
    for _ in range(reader.count(MAX_EXTERNALS)):
        empty = reader.string(4096); need(empty == b'', 'unknown_external_leading_string')
        guid = reader.take(16); kind = reader.number('i'); path = reader.string(4096)
        externals.append([kind, len(path), sha256(guid + path).hexdigest()])
    user = reader.string(65536)
    need(reader.pos == meta_size, 'unknown_metadata_tail')
    return {'status': 'PASS_INDEPENDENT_V15_METADATA_ONLY', 'exact_unity_label': engine,
        'serialized_version': 15, 'target': target, 'endian_marker': 0, 'type_trees_enabled': trees,
        'type_count': len(types), 'type_table_numeric_hash': digest(types), 'type_tree_nodes': total_nodes,
        'opaque_type_tree_bytes': tree_bytes, 'object_count': len(objects),
        'class_counts': dict(sorted(Counter(str(row[2]) for row in objects).items())),
        'all_numeric_object_facts_sha256': digest(objects),
        'all_numeric_object_rows': tuple(tuple(row) for row in objects),
        'candidate_class28_49_numeric_rows': candidates,
        'numeric_row_fields': ['ordinal', 'path_id', 'class_id', 'legacy_type_key', 'relative_offset', 'size',
            'script_index', 'stripped', 'offset_field_absolute', 'size_field_absolute'],
        'negative_script_type_bindings_opaque': sum(row[3] < 0 for row in objects),
        'script_reference_count': len(script_refs), 'script_reference_numeric_hash': digest(script_refs),
        'external_count': len(externals), 'opaque_external_fact_hash': digest(externals),
        'user_info_bytes': len(user), 'opaque_user_info_sha256': sha256(user).hexdigest(),
        'metadata_bytes': meta_size, 'metadata_sha256': sha256(prefix[20:20 + meta_size]).hexdigest(),
        'opaque_padding_bytes': data_offset - 20 - meta_size,
        'opaque_padding_sha256': sha256(prefix[20 + meta_size:]).hexdigest(),
        'prefix_sha256': sha256(prefix).hexdigest(), 'raw_type_or_resource_strings_emitted': False,
        'type_tree_string_semantics': 'Local extents/NUL checked; common strings opaque, no semantic dictionary claim.',
        'object_body_reads': 0, 'texture_or_dialogue_support': False}
