# SPDX-License-Identifier: GPL-3.0-only
"""Exact native nirvanA label layouts, retaining untouched and empty records."""
from collections.abc import Mapping
from hashlib import sha256
import json
import re
from . import binary
from .somnium2_literal_map import Somnium2LiteralMap, State
from .text_controls import literal
from .label_layouts import LAYOUTS
from scriptneko.sdk import Document, FormatError, Unit

ID = 'vn_somnium2_typed:metadata-labels'
VARIANT = 'somnium2-metadata-labels-v1'
VOICE = re.compile(r'aibasroom_voice_(aiball|tama|mizuki|ryuuki)_[0-9]{3}')


class MetadataLabels(Somnium2LiteralMap):
    format_id = ID

    @staticmethod
    def validate_config(config):
        if (not isinstance(config, Mapping) or set(config) != {'variant', 'language', 'table'}
                or config['variant'] != VARIANT or type(config['language']) is not str
                or type(config['table']) is not str or config['table'] not in LAYOUTS.get(config['language'], {})):
            raise FormatError('config', 'Select a supported nirvanA label table')

    def parse(self, raw, config):
        self.validate_config(config)
        scene = config['table']
        pin, held = LAYOUTS[config['language']][scene]
        try:
            inner = binary.unpack(raw)
            rows = binary.read_map(inner)
        except (binary.Refused, UnicodeError) as exc:
            raise FormatError('format', 'Unsupported native label dictionary') from exc
        keys = [k for k, *_ in rows]
        order = json.dumps(keys, ensure_ascii=False, separators=(',', ':')).encode()
        if sha256(order).hexdigest() != pin or len(set(keys)) != len(keys):
            raise FormatError('variant', 'Expected the reviewed native label layout')
        units, entries = [], []
        for pos, (key, value, _, _) in enumerate(rows):
            if pos in held:
                continue
            if not literal(value):
                raise FormatError('format', 'Expected a nonempty native label')
            role = None
            if scene == 'aibasroom_voice_ID':
                match = VOICE.fullmatch(key)
                if not match:
                    raise FormatError('variant', 'Missing native voice role')
                role = match[1]
            identity = 'entry-' + sha256(key.encode('ascii')).hexdigest()
            units.append(Unit(identity, value, speaker=role, order=len(units)))
            entries.append((identity, key))
        return Document(self.format_id, raw, tuple(units), State(inner, tuple(entries)))
