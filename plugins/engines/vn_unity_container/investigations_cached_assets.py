# SPDX-License-Identifier: GPL-3.0-only
"""Unregistered combined candidate with operation-local grammar memoization.

Native formats, source witnesses, projection bounds and output checks are those
of the existing strict candidate. Only already accepted block grammar is reused.
"""
from .investigations_all_assets import InvestigationsAllAssets
from .investigations_storage import InvestigationsStorage
from .investigations_validated_blocks import ValidatedBlocks


class CachedInvestigationsStorage(InvestigationsStorage):
    def __init__(self, validation, cancellation=None):
        super().__init__(cancellation)
        self.validation = validation

    def _decode(self, raw, expected, method, limit):
        if method not in (2, 3):
            return super()._decode(raw, expected, method, limit)
        return self.validation.decode(raw, expected, method, limit, self._check)


class InvestigationsCachedAllAssets(InvestigationsAllAssets):
    def __init__(self, cancellation=None):
        self.validation = ValidatedBlocks()
        super().__init__(cancellation)
        for group, child in zip(self.groups, self.children, strict=True):
            if not group.get('payload'):
                child.bundle = CachedInvestigationsStorage(self.validation, cancellation)

    def inspect(self, sources, config=None, *, context):
        with self.validation.operation(self.check):
            return super().inspect(sources, config, context=context)

    def read_members(self, sources, index, keys, open_output, config, *, context):
        with self.validation.operation(self.check):
            return super().read_members(sources, index, keys, open_output, config, context=context)

    def rebuild(self, sources, index, replacements, outputs, config, *, context):
        with self.validation.operation(self.check):
            return super().rebuild(sources, index, replacements, outputs, config, context=context)
