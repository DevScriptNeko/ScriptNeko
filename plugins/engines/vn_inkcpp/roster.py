# SPDX-License-Identifier: GPL-3.0-only
"""Optional Until Then 1.10 stock Ink role resolver, limited to plain inputs."""

from collections.abc import Mapping
from dataclasses import dataclass
from hashlib import sha256
import json
import re

from scriptneko.sdk import Document, Unit

from . import until_then as ink
from .actor_keys import BUBBLES, ROSTER


CONFIG = {'variant': 'inkcpp-2021-v0-until-then-roster-v1'}
ID = 'vn_inkcpp:until-then-roster'
ACTOR = 'ink://characters/'
FIELD = re.compile(r'([A-Za-z0-9_]+)\s*:\s*(.+)')
SAFE_KEY = re.compile(r'[A-Za-z0-9_-]{1,48}')
LINE = re.compile(r'([A-Za-z0-9_-]+)[ \t]*(?:\(([0-9]+(?:\.[0-9]+)?)\))?:[ \t]*(\S.*)')
CONTROL = re.compile(r'\[[^\[\]\r\n]*\]|[<][^<>\r\n]*[>]|\{[^{}\r\n]*\}|\\[^\r\n]?|\$|%\w*|://')
NEWLINE, GLUE = 7, 8


@dataclass(frozen=True)
class Roles(ink.Layout):
    # Picture paths are never translatable. Their sender remains inspectable.
    protected_senders: tuple[tuple[str, str], ...]


@dataclass(frozen=True)
class RoleSpan(ink.TextSpan):
    role: str


def key_pin(key):
    return sha256(key.encode('utf-8')).hexdigest()


def unique(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        ink.fail('header', 'Repeated identity in the story header')
    return result


def roles(raw, commands):
    global_tags = True
    fields = {}
    pictures = set()
    for j, command in enumerate(commands):
        if command.opcode != ink.TAG:
            global_tags = False
            continue
        tag = ink.literal(raw, len(ink.MAGIC) + command.value)[0]
        match = FIELD.search(tag)
        if not match or match[1] not in ('characters', 'player', 'type'):
            continue
        if command.flags or match[0] != tag:
            ink.fail('header', 'Unqualified role tag')
        name, encoded = match.groups()
        try:
            value = json.loads(encoded, object_pairs_hook=unique)
        except (ValueError, RecursionError):
            ink.fail('header', 'Invalid character binding')
        if not global_tags:
            if name == 'type' and value == 'picture' and fields.get('type') == 'chat':
                pictures.add(j)
                continue
            ink.fail('header', 'Local story header overrides need separate scope proof')
        if name in fields:
            ink.fail('header', 'Repeated story header')
        fields[name] = value
    mode, cast, player = (fields.get(k) for k in ('type', 'characters', 'player'))
    if (mode not in ('chat', 'dialogue', 'scene') or type(cast) is not dict or not 1 <= len(cast) <= 128
            or type(player) is not str or player not in cast):
        ink.fail('header', 'Missing native story context')
    for key, identity in cast.items():
        if (not SAFE_KEY.fullmatch(key) or type(identity) is not str or not SAFE_KEY.fullmatch(identity)
                or key_pin(identity) not in ROSTER):
            ink.fail('header', 'Unqualified actor in this story')
    return mode, cast, player, pictures


def isolated(commands, j):
    if (j + 1 >= len(commands) or commands[j + 1].opcode != NEWLINE
            or (j + 2 < len(commands) and commands[j + 2].opcode == GLUE)):
        return False
    k = j - 1
    while k >= 0 and commands[k].opcode == ink.TAG:
        k -= 1
    return k < 0 or (commands[k].opcode == NEWLINE and (not k or commands[k-1].opcode != GLUE))


def picture_operands(commands, pictures):
    blocked = set()
    start = 0
    is_picture = False
    for j, cmd in enumerate(commands):
        if j in pictures:
            is_picture = True
        if cmd.opcode == NEWLINE or j == len(commands)-1:
            if is_picture:
                blocked.update(range(start, j+1))
            start, is_picture = j+1, False
    return blocked


class RosterInk(ink.UntilThenTimedInk):
    format_id = ID

    @staticmethod
    def validate_config(value):
        if not isinstance(value, Mapping) or dict(value) != CONFIG:
            ink.fail('config', 'Select the plain roster-bound Until Then variant')

    def parse(self, raw, value):
        self.validate_config(value)
        old = ink.UntilThenTimedInk().parse(raw, ink.TIMED_CONFIG)
        layout, old_spans = old.state
        commands = layout.commands
        positions = {cmd.offset: j for j, cmd in enumerate(commands)}
        mode, cast, player, pictures = roles(raw, commands)
        blocked = picture_operands(commands, pictures)
        units, spans, protected = [], [], []
        for prior, span in zip(old.units, old_spans, strict=True):
            j = positions[span.command]
            text, prefix = prior.source, span.prefix
            identity = None
            if prior.speaker:
                if mode not in ('dialogue', 'chat') or prior.speaker not in cast:
                    ink.fail('header', 'Unexpected named operand outside actor scope')
                identity = ACTOR + cast[prior.speaker]
                if j in blocked:
                    protected.append((prior.key, identity))
                    continue
                if mode == 'chat' and prior.speaker == 'SYS':
                    ink.fail('header', 'System messages cannot acquire actor labels')
                role = 'chat' if mode == 'chat' else 'timed_line' if '(' in prefix else 'line'
            elif j in blocked:
                continue
            elif (j and commands[j-1].opcode == ink.START_STR
                  and tuple(c.opcode for c in commands[j+1:j+4]) == (ink.END_STR, ink.END_EVAL, ink.CHOICE)):
                if commands[j+3].flags != 4 or mode not in ('chat', 'dialogue'):
                    continue
                role = 'chat_option' if mode == 'chat' else 'player_option'
                if mode == 'dialogue':
                    identity = ACTOR + cast[player]
            elif text.startswith('$') or mode == 'scene':
                continue
            elif mode == 'dialogue' and text.startswith('::'):
                role = 'thought'
                prefix += text[:len(text) - len(text[2:].lstrip(' \t'))]
                text = text[2:].lstrip(' \t')
            elif mode == 'chat' and text.startswith('SYS:'):
                role = 'system'
                prefix += text[:len(text) - len(text[4:].lstrip(' \t'))]
                text = text[4:].lstrip(' \t')
            elif mode == 'dialogue' and isolated(commands, j) and (direct := LINE.fullmatch(text)):
                key, duration, body = direct.groups()
                if not SAFE_KEY.fullmatch(key) or key in cast or ':' in body.split(' ')[0]:
                    continue
                prefix += text[:direct.start(3)]
                text = body
                role = 'unresolved_bubble'
                if key_pin(key) in BUBBLES:
                    identity = ACTOR + key
                    role = 'timed_bubble' if duration else 'bubble'
            else:
                # The remaining unqualified operands include parts of commands,
                # dynamic values and control strings. Keep them byte-exact.
                continue
            if not ink.plain(text):
                continue
            units.append(Unit(prior.key, text, speaker=identity, order=len(units)))
            spans.append(RoleSpan(span.command, prefix, span.suffix, role))
        result = Roles(layout.pool_end, layout.code, commands, tuple(protected))
        return Document(self.format_id, raw, tuple(units), (result, tuple(spans)))

    def render(self, document, replacements, value):
        if type(document) is not Document or not isinstance(replacements, Mapping):
            ink.fail('contract', 'Expected the original document and bounded edits')
        changes = dict(replacements)
        for unit in document.units:
            target = changes.get(unit.key, unit.source)
            if (type(target) is not str or len(target) > ink.MAX_VALUE
                    or CONTROL.findall(target) != CONTROL.findall(unit.source)):
                ink.fail('literal', 'Preserve control and formatting fields')
        return super().render(document, changes, value)

