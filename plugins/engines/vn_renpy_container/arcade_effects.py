# SPDX-License-Identifier: GPL-3.0-only
"""Add exact Arcade HUD, audio and image continuation metadata."""

from collections.abc import Mapping
from dataclasses import replace

from scriptneko.sdk import Document, FormatError

from .arcade_branch import FORMAT as BRANCH_FORMAT, ArcadeBranchContinuations, BASES, character_shape
from .arcade_effect_routes import ROUTES


FORMAT = 'vn_renpy_container:arcade-effect-continuations'


class _EffectProjection(ArcadeBranchContinuations):
    def select(self, config):
        if not isinstance(config, Mapping) or set(config) != {'source', 'options'}:
            raise FormatError('config', 'Select a qualified Arcade effect continuation source')
        identity = config['source']
        if type(identity) is not str or identity not in ROUTES:
            raise FormatError('config', 'Unknown Arcade effect continuation source')
        base, shape, names, links = ROUTES[identity]
        options = config['options']
        adapter = ArcadeBranchContinuations() if base == 'branches' else BASES[base]()
        adapter.validate_config(options)
        original = options['options'] if base == 'branches' else options
        if original['base'] != 'story' or character_shape(original) != names:
            raise FormatError('config', 'Arcade effect source character metadata changed')
        if base == 'branches' and options['source'] != identity:
            raise FormatError('config', 'Expected the same underlying Arcade branch source')
        return adapter, options, base, shape, links


class ArcadeEffectContinuations:
    api_version = 1
    format_id = FORMAT
    version = '1.0.0'

    def __init__(self, cancellation=None):
        self.delegate = _EffectProjection(cancellation)

    def validate_config(self, config):
        self.delegate.validate_config(config)

    def project(self, raw, config):
        adapter, options, original, projected = self.delegate.project(raw, config)
        return adapter, options, original, replace(projected, format_id=FORMAT)

    def parse(self, raw, config):
        return self.project(raw, config)[3]

    def render(self, document, translations, config):
        if type(document) is not Document or document.format_id != FORMAT or document.state is not None:
            raise FormatError('snapshot', 'Expected the original Arcade effect document')
        return self.delegate.render(replace(document, format_id=BRANCH_FORMAT), translations, config)
