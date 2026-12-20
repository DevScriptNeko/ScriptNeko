# SPDX-License-Identifier: GPL-3.0-only
"""Compose independently qualified message and choice writers for one TextAsset."""
from dataclasses import replace

from .freeze import mapping as capture
from scriptneko.sdk import Document, FormatError
from .raging_immediate_commands import IMMEDIATE_CONFIG as MESSAGE_CONFIG, RagingLoopImmediateCommandMessages
from .raging_auxiliary import MAX_LINES, RagingLoopAuxiliary, config_for


FORMAT_ID = 'vn_unity_container:raging-loop-styled-messages-and-choices'
CONFIG_VARIANT = 'raging-loop-steam-648100-build-4422698-styled-messages-and-choices-v1'


class RagingLoopStyledMessagesAndChoices:
    api_version = 1
    format_id = FORMAT_ID
    version = '1.0.0'

    def __init__(self):
        self.messages = RagingLoopImmediateCommandMessages()
        self.choices = RagingLoopAuxiliary()

    @staticmethod
    def validate_config(config):
        RagingLoopStyledMessagesAndChoices._choice_config(config)

    @staticmethod
    def _choice_config(config):
        try:
            captured = capture(config,2)
        except ValueError as error:
            raise FormatError('config','Invalid Raging Loop combined configuration') from error
        if (set(captured)!={'variant','locale'} or captured['variant']!=CONFIG_VARIANT
                or captured['locale'] not in ('en','ja')):
            raise FormatError('config','Select the verified Raging Loop combined language')
        return config_for('choices',captured['locale'])

    @staticmethod
    def _ordered(messages, choices):
        by_line = sorted((*messages,*choices),key=lambda unit: int(unit.key.split('-')[2 if unit.key.startswith('message-') else 1]))
        return tuple(replace(unit,order=index) for index,unit in enumerate(by_line))

    def parse(self, raw, config):
        choice_config = self._choice_config(config)
        messages = self.messages.parse(raw,MESSAGE_CONFIG)
        choices = self.choices.parse(raw,choice_config)
        return Document(FORMAT_ID,raw,self._ordered(messages.units,choices.units),(messages,choices))

    def render(self, document, translations, config):
        if type(document) is not Document:
            raise FormatError('snapshot','Raging Loop combined writer needs its parsed document')
        choice_config = self._choice_config(config)
        baseline = self.parse(document.raw,config)
        if document != baseline:
            raise FormatError('snapshot','Stale Raging Loop combined document')
        try:
            targets = capture(translations,MAX_LINES)
        except ValueError as error:
            raise FormatError('mapping','Invalid combined translation targets') from error
        if document != baseline:
            raise FormatError('snapshot','Document changed during combined translation target capture')
        messages, choices = baseline.state
        message_keys = {u.key for u in messages.units}
        choice_keys = {u.key for u in choices.units}
        if targets.keys()-(message_keys|choice_keys):
            raise FormatError('unknown_key','Unknown Raging Loop combined display field')
        changed = self.choices.render(choices,{key:targets[key] for key in choice_keys&targets.keys()},choice_config)
        current = self.messages.parse(changed,MESSAGE_CONFIG) if changed != baseline.raw else messages
        output = self.messages.render(current,{key:targets[key] for key in message_keys&targets.keys()},MESSAGE_CONFIG)
        expected = [(u.key,targets.get(u.key,u.source),u.speaker) for u in baseline.units]
        fresh = self.parse(output,config)
        if [(u.key,u.source,u.speaker) for u in fresh.units] != expected:
            raise FormatError('snapshot','Combined edit changed unrelated display or source speakers')
        return output

