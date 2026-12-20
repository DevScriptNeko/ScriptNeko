# SPDX-License-Identifier: GPL-3.0-only
"""Adapt the stock-only Birth installer writer to the full caption family."""

from types import SimpleNamespace

from .errors import PatchError

from . import birth_dual_title_stock_delta as previous
PROFILE = ('profile_birth_me_code_localization:windows-steam-1249260-vngen-en-flowchart-family-labels', '1.9.6')


def matches(profile, name, path):
    return (profile.get('profile_id'), profile.get('version')) == PROFILE and name == path == 'data.win'


def exact_adapter(module):
    control_cells = {at: module.HOVER for at in module.HOVER_OPERANDS}
    control_cells[module.LETTERS_OPERAND] = module.ORACLE
    expected_cells = {at: slot for slot, at in module.SITES.items()} | control_cells

    class CheckedArchive(module.BirthFlowchartFamilyArchive):
        def _index(self, physical, size, digest):
            index = super()._index(physical, size, digest)
            _, _, base, stop = index.state.native.state.chunks[-3]
            raw = self.wire._read(physical, base, stop-base, size)
            literals = tuple(literal for _, _, literal in module.strg(raw, base))
            count = len(module.previous.STRING_EXTENTS)-1
            edits = {}
            for slot, at in module.SITES.items():
                literal_index = module.value(self.wire._read(physical, at, 4, size), 0)
                if literal_index != slot:
                    if not count <= literal_index < len(literals):
                        raise PatchError('invalid_outputs')
                    edits[slot] = literals[literal_index]
            scope = module.joined_scope(literals[:count], edits)
            planned = expected_cells | {at: value for at, (_, value) in scope.operands.items()}
            for at, literal_index in planned.items():
                words = self.wire._read(physical, at-4, 8, size)
                if module.value(words, 0) != 0xc0060000 or module.value(words, 4) != literal_index:
                    raise PatchError('invalid_outputs')
            return index

    return SimpleNamespace(
        BirthFlowchartDisplayArchive=CheckedArchive,
        FORMAT_CONFIG=module.CONFIG,
        BODY_CONFIG=module.previous.BODY_CONFIG,
        DISPLAY_SITES={index:at for index, at in enumerate(expected_cells)},
        REFERENCE_CELLS=module.previous.REFERENCE_CELLS,
        _tail_offsets=module.previous._tail_offsets,
    )



def write(original, target, output, original_info, target_info, checkpoint=None, progress=None):
    from plugins.vn_gamemaker_txtr import birth_control_title_codec, prefix_image
    from scriptneko.sdk import FormatError, GameAssetError

    try:
        return previous.writer(exact_adapter(birth_control_title_codec), prefix_image, original, target, output,
                               original_info, target_info, checkpoint, progress)
    except (FormatError, GameAssetError) as error:
        raise PatchError('invalid_outputs') from error


TIMED_PROFILE = ('profile_birth_me_code_localization:windows-steam-1249260-vngen-en-linked-timed', '1.9.7')


def matches_timed(profile, name, path):
    return (profile.get('profile_id'), profile.get('version')) == TIMED_PROFILE and name == path == 'data.win'


def write_timed(original, target, output, original_info, target_info, checkpoint=None, progress=None):
    from plugins.vn_gamemaker_txtr import birth_control_title_codec, birth_timed, prefix_image
    from scriptneko.sdk import FormatError, GameAssetError

    scope = SimpleNamespace(**(vars(birth_control_title_codec) | {'BirthFlowchartFamilyArchive': birth_timed.TimedArchive}))
    try:
        return previous.writer(exact_adapter(scope), prefix_image, original, target, output,
                               original_info, target_info, checkpoint, progress)
    except (FormatError, GameAssetError) as error:
        raise PatchError('invalid_outputs') from error
