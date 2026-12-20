# SPDX-License-Identifier: GPL-3.0-only
"""Pinned English monologue and shared translation-credit display documents."""

from collections.abc import Mapping
from hashlib import sha256
import json
import re
import unicodedata

from scriptneko.sdk import Document, FormatError, Unit


FORMAT = 'vn_fault_one_percent:monologue-en'
LAYOUTS = {
    'prelude': 'dcf54adb6460ea5edc24e671b50036c00229a004711ba320b6745c98c618daf5',
    'prologue': '8e67b19ae019cc22ab8acced2f2822f7d636464d11dd8c2bf1b404af6dbf715d',
    'translation-credits': '1ccc5ece98787ca9aacc27079c9a5835c97c5cfa881aa3a38d06438928bc10c9',
}
TAG = re.compile(r'\{[^{}\r\n]{1,256}\}')
MAX_TEXT = 8192
MAX_DOCUMENT = 512 * 1024


def tokens(text):
    if (not isinstance(text,str) or not text or len(text)>MAX_TEXT or text.strip()!=text
            or text.startswith('=') or set(text)=={'-'}
            or any(unicodedata.category(char).startswith('C') for char in text)):
        raise FormatError('text','Use a single nonempty display line without native section markers')
    literals = TAG.sub('',text)
    if not literals.strip() or any(char in '{}[]%' for char in literals):
        raise FormatError('controls','Keep the exact original display tags and avoid new interpolation controls')
    return TAG.findall(text)


class FaultOneMonologue:
    api_version, version, format_id = 1, '1.0.0', FORMAT

    def validate_config(self,config):
        if (not isinstance(config,Mapping) or set(config)!={'document'} or type(config['document']) is not str
                or config['document'] not in LAYOUTS):
            raise FormatError('config','Select the exact monologue or translation credits document')

    def parse(self,raw,config):
        self.validate_config(config)
        if type(raw) is not bytes or not 0 < len(raw) <= MAX_DOCUMENT or raw.startswith(b'\xef\xbb\xbf') or b'\r' in raw or b'\t' in raw:
            raise FormatError('encoding','Expected a bounded UTF-8 monologue with its original LF records')
        try:
            text = raw.decode('utf-8')
        except UnicodeDecodeError as error:
            raise FormatError('encoding','Expected native UTF-8 monologue text') from error
        units, frozen = [], []
        active = False
        for index,line in enumerate(text.split('\n')):
            if line.startswith('='):
                active = True
            if active and line.strip() and not line.startswith('=') and set(line)!={'-'}:
                first = len(line)-len(line.lstrip(' '))
                tail = len(line)-len(line.rstrip(' '))
                start_stop = (index,first,len(line)-tail)
                value = line[first:len(line)-tail]
                tags = tokens(value)
                frozen.append(('edit',first,tail,tags))
                units.append((Unit(f'monologue-line-{index+1}',value,order=len(units)),start_stop))
            else:
                frozen.append(('stock',line))
        wire = json.dumps(frozen,ensure_ascii=False,separators=(',',':')).encode('utf-8')
        if sha256(wire).hexdigest()!=LAYOUTS[config['document']]:
            raise FormatError('layout','Section controls, display positions or original style tags changed')
        return Document(FORMAT,raw,tuple(unit for unit,_ in units),tuple(span for _,span in units))

    def render(self,document,translations,config):
        if type(document) is not Document or not isinstance(translations,Mapping):
            raise FormatError('snapshot','Expected a freshly inspected monologue and bounded translations')
        baseline = self.parse(document.raw,config)
        edits = dict(translations)
        if document!=baseline or set(edits)-{unit.key for unit in baseline.units}:
            raise FormatError('snapshot','Edit references an unknown or changed native row')
        lines = baseline.raw.decode('utf-8').split('\n')
        for unit,(row,start,end) in zip(baseline.units,baseline.state,strict=True):
            if unit.key in edits:
                replacement = edits[unit.key]
                if tokens(replacement)!=tokens(unit.source):
                    raise FormatError('controls','Preserve the original display tag order and values')
                lines[row] = lines[row][:start]+replacement+lines[row][end:]
        updated = '\n'.join(lines).encode('utf-8')
        actual = self.parse(updated,config)
        if [(unit.key,unit.source) for unit in actual.units]!=[(unit.key,edits.get(unit.key,unit.source)) for unit in baseline.units]:
            raise FormatError('layout','Native section parser would expose a different display surface')
        return updated
