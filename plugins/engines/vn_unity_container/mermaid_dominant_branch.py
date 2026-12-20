"""One stock Hazy message reached through two branches under the same speaker."""

# SPDX-License-Identifier: GPL-3.0-only
from hashlib import sha256

from scriptneko.sdk import GameAssetError
from .mermaid_compact_en import MermaidAuthoredIntroEnglishPackage, NATIVE_NAME, NATIVE_NAME_KEY

STORY_KEY = 'b240_0050'
BLOCK_PIN = '3aeaaa2a1af44bf452219c296a47d6ec0a9e1d53c4070577fc2ed7495d59ee4c'


class MermaidDominantBranchEnglishPackage(MermaidAuthoredIntroEnglishPackage):
    codec_id = 'vn_unity_container:mermaid-hazy-linked-text-en-stock-dominant-branch'

    def speaker_bindings(self, scripts, names, editable, scene):
        all_scripts = tuple(scripts)
        previous = super().speaker_bindings(all_scripts, names, editable, scene)
        witnesses = sum(sha256('\n'.join(raw.splitlines()[427:456]).encode()).hexdigest() == BLOCK_PIN
                        for raw in all_scripts)
        if witnesses != 1 or names.get(NATIVE_NAME_KEY) != NATIVE_NAME or STORY_KEY not in editable or STORY_KEY in previous:
            raise GameAssetError('lineage', 'The stock Hazy branch speaker differs from the qualified scope')
        return previous | {STORY_KEY:NATIVE_NAME}
