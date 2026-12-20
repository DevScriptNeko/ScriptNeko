# SPDX-License-Identifier: GPL-3.0-only
"""Localized speaker identifiers on the exact shared Hazy scene roster."""
from hashlib import sha256
import json

from scriptneko.sdk import GameAssetError
from .mermaid_conditional_en import SCENE_DIGEST, bindings, whole_local_blocks
from .mermaid_compact_en import MermaidCompactEnglishPackage, INTRODUCTIONS, NATIVE_NAME_KEY
from .mermaid_dominant_branch import BLOCK_PIN, STORY_KEY
from .mermaid_rights_title import MermaidRightsDialoguePackage

# The scenario is shared. Only speaker strings from the selected native table are accepted.
PINS = {
    'ja': ('6340f4c93c69e8b797a4fdbad06456cc321224e9058cfb811b957148cbaadc14',
           '22175bb4e917c61304d43f7e2fa78e3b021c37805af35722aa1d3874701e0ace'),
    'zh-Hans': ('45f3d670c45659dcacfe4f9b0ea5c5ce6d1ea62404723bc632af289a5d09b591',
                '3fb40687579380af30d0519f99df96fc60eccb9e58e7d807649303825b40dc9d'),
    'zh-Hant': ('438832c2f973dd805cd827c2841c6a0d29dbccbe9fc4ed0cdda36a82d6e66890',
                '63c8aeeea222a1de4d53cbc8fa452cba22de60cdc30bc5982b02b2e6c83d38b2'),
}


class LocalizedBranch(MermaidCompactEnglishPackage):
    @classmethod
    def validate_config(cls, config):
        MermaidRightsDialoguePackage.validate_config(config)
        if config['language'] != cls.language:
            raise GameAssetError('config', 'Incorrect Hazy language')

    def speaker_bindings(self, scripts, names, editable, scene):
        if scene.state.digest != SCENE_DIGEST:
            raise GameAssetError('lineage', 'Unknown Hazy scene revision')
        source = tuple(scripts)
        original = MermaidRightsDialoguePackage.speaker_bindings(self, source, names, editable, scene)
        continued = bindings((whole_local_blocks(raw) for raw in source), names, **self.speaker_options)
        changes = {key: continued[key] for key in editable-original.keys() if key in continued}
        signature = sha256(json.dumps(sorted(changes.items()), separators=(',', ':'), ensure_ascii=False).encode()).hexdigest()
        narrator = names.get(NATIVE_NAME_KEY, '')
        explicit = INTRODUCTIONS | {STORY_KEY}
        if (len(changes)!=66 or (signature,sha256(narrator.encode()).hexdigest())!=PINS[self.language]
                or any(continued.get(k)!=original[k] for k in editable & original.keys())
                or not explicit <= editable or explicit & (original.keys() | changes.keys())
                or sum(sha256('\n'.join(raw.splitlines()[427:456]).encode()).hexdigest()==BLOCK_PIN for raw in source)!=1):
            raise GameAssetError('lineage', 'Hazy localized speaker roster mismatch')
        return original | changes | dict.fromkeys(explicit,narrator)


class JapaneseBranch(LocalizedBranch):
    language = 'ja'
    codec_id = 'vn_unity_container:mermaid-hazy-stock-dominant-ja'


class SimplifiedBranch(LocalizedBranch):
    language = 'zh-Hans'
    codec_id = 'vn_unity_container:mermaid-hazy-stock-dominant-zh-hans'


class TraditionalBranch(LocalizedBranch):
    language = 'zh-Hant'
    codec_id = 'vn_unity_container:mermaid-hazy-stock-dominant-zh-hant'
