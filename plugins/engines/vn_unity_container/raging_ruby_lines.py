# SPDX-License-Identifier: GPL-3.0-only
"""Editable literal runs and reading fields in exact Raging Loop ruby markup."""

import re

from .raging_projected_base import MAX_TARGET, PADDING, RagingLoopMessages, literal, plain_line


RUBY_CONFIG = {'variant':'raging-loop-unity-2018-windows-textasset-message-ruby-lines-v1'}
RUBY = re.compile(r'%rbs([^%{}]{1,512})\{([^%{}]{1,512})\}%rbe')


def ruby_line(value):
    baseline = plain_line(value)
    if baseline:
        return baseline
    if len(value) > MAX_TARGET:
        return ()
    matches = tuple(RUBY.finditer(value))
    if not 1 <= len(matches) <= 32:
        return ()
    spans, cursor = [], 0

    def add(start, stop, suffix):
        part = value[start:stop]
        stripped = part.strip(PADDING)
        if not stripped:
            return True
        if not literal(stripped):
            return False
        left = start + len(part) - len(part.lstrip(PADDING))
        spans.append((left,left+len(stripped),suffix))
        return True

    for number, match in enumerate(matches,1):
        if not add(cursor,match.start(),f'-text-{number:02d}'):
            return ()
        base, reading = match[1],match[2]
        if not base.strip(PADDING) or not reading.strip(PADDING):
            return ()
        if not add(*match.span(1),f'-ruby-{number:02d}-base') or not add(*match.span(2),f'-ruby-{number:02d}-reading'):
            return ()
        cursor = match.end()
    if not add(cursor,len(value),f'-text-{len(matches)+1:02d}'):
        return ()
    return tuple(spans)


class RagingLoopRubyMessages(RagingLoopMessages):
    format_id = 'vn_unity_container:raging-loop-ruby-lines'
    native_configuration = RUBY_CONFIG
    project_line = staticmethod(ruby_line)
