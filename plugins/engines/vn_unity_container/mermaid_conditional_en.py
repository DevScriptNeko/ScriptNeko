"""Exact scalar Hazy fall-through speaker continuity for the verified English edition."""

# SPDX-License-Identifier: GPL-3.0-only
from hashlib import sha256
import json
import re

from scriptneko.sdk import GameAssetError

from .mermaid_rights_title import MermaidRightsDialoguePackage as MermaidRightsDialoguePackageBase
from .mermaid_speakers import COMMAND, LABEL, bindings, fields


SCENE_DIGEST = bytes.fromhex('a1d4e75d26d1eee92fd534da77eae8724eae72adad4a98bd416991ddd5c4c387')
ACTOR_ADDITIONS_SHA256 = '44a063f4ea777278a55460e66f9fc5cf22b8fadcf81f63bf32defc5c6033ad6e'
SCALAR = re.compile(r'\$[A-Za-z0-9_]{1,96}(==|>=|<=)-?[0-9]{1,9}\Z')
DESTINATION = re.compile(r'[\w-]{1,120}\Z')


def scalar_fallthrough(raw, labels):
    match = COMMAND.fullmatch(raw)
    if match is None:
        return False
    command, args = match.groups()
    if command == 'dt.if':
        *condition, destination = args.split(',')
        return (len(condition) in (1, 3) and all(SCALAR.fullmatch(item) for item in condition[::2])
                and all(item in ('&&', '||') for item in condition[1::2])
                and bool(DESTINATION.fullmatch(destination)) and destination in labels)
    if command == 'dt.jumpIf':
        values = fields(args)
        return (values is not None and set(values) == {'cond', 'label'} and bool(SCALAR.fullmatch(values['cond']))
                and bool(DESTINATION.fullmatch(values['label'])) and values['label'] in labels)
    return False


def whole_local_blocks(scenario):
    rows = scenario.splitlines()
    labels = {line.split('.lbl.', 1)[1] for line in rows if LABEL.fullmatch(line)}
    # A labelled destination and any unqualified conditional are still barriers
    # in the original speaker pass. Only natural fall-through can preserve state.
    return '\n'.join(line for line in rows if not scalar_fallthrough(line, labels))


class MermaidConditionalEnglishPackage(MermaidRightsDialoguePackageBase):
    codec_id = 'vn_unity_container:mermaid-hazy-linked-text-en-conditional'

    @staticmethod
    def validate_config(config):
        MermaidRightsDialoguePackageBase.validate_config(config)
        if config['language'] != 'en':
            raise GameAssetError('config', 'This Hazy continuation recipe requires the exact English edition')

    def speaker_bindings(self, scripts, names, editable, scene):
        if scene.state.digest != SCENE_DIGEST:
            raise GameAssetError('lineage', 'The Hazy scene scripts differ from the qualified English edition')
        sources = tuple(scripts)
        previous = super().speaker_bindings(sources, names, editable, scene)
        next_roles = bindings((whole_local_blocks(raw) for raw in sources), names, **self.speaker_options)
        added = {key: next_roles[key] for key in editable - previous.keys() if key in next_roles}
        pinned = sha256(json.dumps(sorted(added.items()), separators=(',', ':'), ensure_ascii=False).encode()).hexdigest()
        if (len(added) != 66 or pinned != ACTOR_ADDITIONS_SHA256
                or any(next_roles.get(key) != value for key, value in previous.items() if key in editable)):
            raise GameAssetError('lineage', 'Hazy continuation names differ from the qualified native scope')
        return previous | added
