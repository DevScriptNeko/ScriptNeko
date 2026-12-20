# SPDX-License-Identifier: GPL-3.0-only
"""Edit literal runs beside pinned Raging Loop style and ruby controls."""

import re

from .raging_projected_base import MAX_TARGET, PADDING, literal
from .raging_ruby_lines import RUBY, RagingLoopRubyMessages, ruby_line


STYLED_CONFIG = {'variant':'raging-loop-unity-2018-windows-textasset-styled-lines-v1'}
STYLE_TAGS = frozenset(('%co0','%co1','%coe','%hos','%hoe','%dot'))
STYLE = re.compile(r'%(?:co[01e]|ho[se]|dot)')
TAG = re.compile(f'(?:{STYLE.pattern}|{RUBY.pattern})')


def styled_line(value):
    baseline = ruby_line(value)
    if baseline or len(value) > MAX_TARGET or not STYLE.search(value):
        return baseline
    spans = []
    cursor = 0
    style_seen = False
    ruby_count = 0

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
        if number > 64 or not add(cursor,match.start(),f'-styled-text-{number:02d}'):
            return ()
        if match[1] is None:
            style_seen = True
        else:
            ruby_count += 1
            # While ruby is active, the renderer can also interpret round delimiters.
            if ruby_count > 32 or any(not part.strip(PADDING) or '(' in part or ')' in part
                                      for part in match.groups()):
                return ()
            if not add(*match.span(1),f'-styled-ruby-{ruby_count:02d}-base') or not add(
                    *match.span(2),f'-styled-ruby-{ruby_count:02d}-reading'):
                return ()
        cursor = match.end()
    if not style_seen or not add(cursor,len(value),f'-styled-text-{number+1:02d}'):
        return ()
    return tuple(spans)


class RagingLoopStyledMessages(RagingLoopRubyMessages):
    format_id = 'vn_unity_container:raging-loop-styled-lines'
    native_configuration = STYLED_CONFIG
    project_line = staticmethod(styled_line)
