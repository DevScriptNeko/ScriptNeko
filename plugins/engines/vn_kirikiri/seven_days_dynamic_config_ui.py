# SPDX-License-Identifier: GPL-3.0-only
"""Display-only English settings labels for the exact Seven Days configuration."""

from collections.abc import Mapping
import re

from scriptneko.sdk import Document, FormatError, Unit

from .seven_days_config_ui import ROWS as TOOLTIP_ROWS, decode, encoding, inspect_rows, structure_sha, valid_value


ID = 'vn_kirikiri:seven-days-en-dynamic-config-ui'
CONFIG = {'variant': 'seven-days-en-dynamic-config-ui-v1'}
STRUCTURE = '2c7f909322225748a409d1e637e606db64742ffcd0b257f9688c014004b50c4c'
AUDIO_ROWS = {
    281:'master',
    283:'bgm',
    285:'bgmdown',
    287:'se',
    291:'sys',
    295:'voice',
    299:'movie',
}
DIALOG_ROWS = {
    319:'save',
    321:'load',
    330:'qsave',
    332:'qload',
    334:'title',
    336:'story',
    338:'exit',
    340:'init',
    348:'prevsel',
}
NATIVE_KEY = r'"(?P<key>[a-z][a-z0-9_]*)"'
DISPLAY_VALUE = r'"(?P<body>[^"\\\r\n]+)"'
AUDIO = re.compile(r'^[ \t]*'+NATIVE_KEY+r'[ \t]*=>[ \t]*'+DISPLAY_VALUE+r'[ \t]*,?[ \t]*(?:\r?\n)?$')
DIALOG = re.compile(r'^[ \t]*\[[ \t]*'+NATIVE_KEY+r'[ \t]*,[ \t]*'+DISPLAY_VALUE+r'[ \t]*\][ \t]*,?[ \t]*(?:\r?\n)?$')


def valid_label(value):
    # The settings screen inserts these labels in a single-quoted TJS event argument.
    # The display path also gives brackets and @ a control role.
    return valid_value(value, ()) and "'" not in value


def projected_labels(lines):
    labels = {}
    for family, pattern, fields in (('volume',AUDIO,AUDIO_ROWS),('dialog',DIALOG,DIALOG_ROWS)):
        for row,native in fields.items():
            key = f'{family}-{native}'
            line = lines[row-1] if row<=len(lines) else ''
            match = pattern.fullmatch(line)
            if match is None or match['key']!=native or not valid_label(match['body']):
                raise FormatError('config_ui','Seven Days option label or its native identifier changed shape',key)
            start,end = match.span('body')
            labels[key] = (row-1,start,end,match['body'])
    return labels


class SevenDaysDynamicConfigUi:
    api_version = 1
    version = '1.0.0'
    format_id = ID

    def validate_config(self, config):
        if not isinstance(config,Mapping) or dict(config)!=CONFIG:
            raise FormatError('config','Select the exact Seven Days English option display fields')

    def parse(self, raw, config):
        self.validate_config(config)
        lines = decode(raw)
        fields = inspect_rows(lines) | projected_labels(lines)
        if structure_sha(lines,fields)!=STRUCTURE:
            raise FormatError('config_ui','Seven Days configuration contains changes outside its selected English values')
        units = tuple(Unit(key,field[3],order=index) for index,(key,field) in enumerate(fields.items()))
        return Document(self.format_id,raw,units,None)

    def render(self, document, translations, config):
        if type(document) is not Document or not isinstance(translations,Mapping):
            raise FormatError('snapshot','Use an inspected Seven Days configuration document')
        before = self.parse(document.raw,config)
        if document!=before or document.state is not None:
            raise FormatError('snapshot','Seven Days configuration document no longer matches its source')
        changes = dict(translations)
        if not changes:
            return before.raw
        lines = decode(before.raw)
        tips, labels = inspect_rows(lines), projected_labels(lines)
        fields = tips | labels
        if changes.keys() - fields.keys():
            raise FormatError('config_ui','Unknown Seven Days configuration display field')
        for key,value in changes.items():
            number,start,end,_ = fields[key]
            valid = valid_label(value) if key in labels else valid_value(value,TOOLTIP_ROWS[number+1][1])
            if not valid:
                raise FormatError('config_ui','Preserve display controls and avoid native TJS string delimiters',key)
            lines[number] = lines[number][:start]+value+lines[number][end:]
        output = encoding(lines)
        self.parse(output,config)
        return output
