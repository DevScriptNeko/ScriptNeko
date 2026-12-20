# SPDX-License-Identifier: GPL-3.0-only
"""Edit the separate renderer-proven Raging Loop round-delimited ruby variant."""

import re

from .raging_projected_base import MAX_TARGET, PADDING, literal
from .raging_styled_lines import STYLE, RagingLoopStyledMessages, styled_line


ROUND_CONFIG = {'variant':'raging-loop-unity-2018-windows-textasset-styled-round-ruby-v1'}
ROUND = r'%rbs(?P<round_base>[^%{}()\[\]]{1,512})\((?P<round_reading>[^%{}()\[\]]{1,512})\)%rbe'
BRACES = r'%rbs(?P<brace_base>[^%{}()\[\]]{1,512})\{(?P<brace_reading>[^%{}()\[\]]{1,512})\}%rbe'
TAG = re.compile(f'{ROUND}|{BRACES}|(?P<style>{STYLE.pattern})')


def round_line(value):
    baseline = styled_line(value)
    if baseline or len(value) > MAX_TARGET:
        return baseline
    spans = []
    cursor = 0
    saw_round = False
    ruby_index = 0

    def add(start, stop, suffix):
        part = value[start:stop]
        target = part.strip(PADDING)
        if not target:
            return True
        if not literal(target):
            return False
        left = start + len(part) - len(part.lstrip(PADDING))
        spans.append((left,left+len(target),suffix))
        return True

    for number, match in enumerate(TAG.finditer(value),1):
        if number > 64 or not add(cursor,match.start(),f'-round-text-{number:02d}'):
            return ()
        if match['style'] is None:
            ruby_index += 1
            round_pair = match['round_base'] is not None
            saw_round |= round_pair
            family = 'round' if round_pair else 'brace'
            base, reading = family+'_base', family+'_reading'
            if ruby_index > 32 or not match[base].strip(PADDING) or not match[reading].strip(PADDING):
                return ()
            if not add(*match.span(base),f'-round-ruby-{ruby_index:02d}-base') or not add(
                    *match.span(reading),f'-round-ruby-{ruby_index:02d}-reading'):
                return ()
        cursor = match.end()
    if not saw_round or not add(cursor,len(value),f'-round-text-{number+1:02d}'):
        return ()
    return tuple(spans)


class RagingLoopRoundRubyMessages(RagingLoopStyledMessages):
    format_id = 'vn_unity_container:raging-loop-styled-round-ruby'
    native_configuration = ROUND_CONFIG
    project_line = staticmethod(round_line)
