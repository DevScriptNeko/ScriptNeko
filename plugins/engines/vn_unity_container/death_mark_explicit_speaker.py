# SPDX-License-Identifier: GPL-3.0-only
"""Local source speaker labels from adjacent, unique-use scenario commands."""
from collections import Counter, defaultdict
from dataclasses import replace
import json
import re

from scriptneko.sdk import Document, FormatError

from .buried_speech import native_body
from .death_mark_ii import CONTROLS, SCENARIO_LIMIT, DeathMarkText, VARIANT as ROOT_VARIANT
from .snapshot import same


FORMAT = 'vn_unity_container:death-mark-ii-explicit-speakers'
VARIANT = 'death-mark-ii-explicit-scenario-title-v1'
PLAYER_FORMAT = 'vn_unity_container:death-mark-ii-player-title-speakers'
PLAYER_VARIANT = 'death-mark-ii-explicit-player-title-v1'
REPEATED_FORMAT = 'vn_unity_container:death-mark-ii-consistent-title-speakers'
REPEATED_VARIANT = 'death-mark-ii-consistent-reused-title-v1'
SEQUENTIAL_FORMAT = 'vn_unity_container:death-mark-ii-sequential-title-speakers'
SEQUENTIAL_VARIANT = 'death-mark-ii-sequential-authored-title-v1'
DISPLAY_FORMAT = 'vn_unity_container:death-mark-ii-display-title-speakers'
DISPLAY_VARIANT = 'death-mark-ii-forward-ordinal-title-span-v1'
TITLE_PREFIX = '話者名_'
PLAYER_TITLE = TITLE_PREFIX + '主人公'
PLAYER_FULL_NAME = '<player.fullname>'
PLAYER_ALIAS = '主人'
SPEECH = {31, 33}
SET_TITLE = {21, 22}
WAIT_KEY = 16
NUMERIC_ID = re.compile(r'(.+_)([0-9]+)')
INTEGER_CONTROL = re.compile(r'[+-]?[0-9]+')
DECIMAL_CONTROL = re.compile(r'[+-]?[0-9]+(?:\.[0-9]+)?')
TITLE_NEUTRAL_CONTROLS = {16: (), 18: (), 25: (13,), 358: (9, 13), 361: (9,), 366: (9, 13)}


def literal_reference(parameters, index):
    field = parameters[index]
    return field['rawData'] if field['rawType']==18 and type(field['rawData']) is str else None


def source_title(title, texts, include_player_title):
    if not title or not title.startswith(TITLE_PREFIX):
        return None
    suffix = title[len(TITLE_PREFIX):]
    literal = texts.get(title, '')
    if include_player_title and title == PLAYER_TITLE and literal == PLAYER_FULL_NAME:
        return PLAYER_ALIAS
    if suffix.strip() and suffix.isprintable() and literal.strip() and not CONTROLS.search(literal):
        return suffix
    return None


def speech_key(command):
    parameters = command['parameters'] or []
    if command['commandId'] in SPEECH and len(parameters) == 4:
        return literal_reference(parameters, 1)
    return None


def ordinal_distance(before, after):
    if not before or not after or len(before) != len(after):
        return 0
    previous, current = NUMERIC_ID.fullmatch(before), NUMERIC_ID.fullmatch(after)
    if not previous or not current or previous[1] != current[1]:
        return 0
    return int(current[2]) - int(previous[2])


def continuation_speakers(scenes, texts, known, counts):
    observations = defaultdict(Counter)
    for scene in scenes:
        steps = scene['value']['commands']
        for index, item in enumerate(steps[:-3]):
            params = item['parameters'] or []
            if item['commandId'] not in SET_TITLE or len(params) != 1:
                continue
            actor = source_title(literal_reference(params, 0), texts, True)
            anchor = speech_key(steps[index + 1])
            if not actor or known.get(anchor) != actor:
                continue
            previous = anchor
            for ordinal, position in enumerate(range(index + 2, len(steps) - 1, 2), 1):
                wait, following = steps[position], steps[position + 1]
                key = speech_key(following)
                if (wait['commandId'] != WAIT_KEY or wait['parameters']
                        or key not in texts or ordinal_distance(previous, key) != 1):
                    break
                earlier = known.get(key)
                if earlier and earlier != actor:
                    break
                if not earlier:
                    observations[key][(anchor, actor, ordinal)] += 1
                previous = key
    names = {}
    for key, witnesses in observations.items():
        if len(witnesses) == 1:
            ((_, actor, _), count), = witnesses.items()
            if counts[key] == count:
                names[key] = actor
    return names


def safe_title_control(op, parameters):
    expected = TITLE_NEUTRAL_CONTROLS.get(op)
    if expected is None or tuple(field['rawType'] for field in parameters) != expected:
        return False
    for field in parameters:
        value = field['rawData']
        numeric = INTEGER_CONTROL if field['rawType'] == 9 else DECIMAL_CONTROL
        if type(value) is not str or len(value) > 32 or not numeric.fullmatch(value):
            return False
    return True


def forward_title_speakers(scenes, texts, known, counts):
    observations = defaultdict(Counter)
    for scene in scenes:
        title = actor = anchor = last = None
        ordinal = 0
        for command in scene['value']['commands']:
            op = command['commandId']
            parameters = command['parameters'] or []
            if op in SET_TITLE and len(parameters) == 1:
                title = literal_reference(parameters, 0)
                actor = source_title(title, texts, True)
                anchor = last = None
                ordinal = 0
            elif actor and op in SPEECH:
                key = speech_key(command)
                previous_actor = known.get(key)
                if not anchor:
                    if previous_actor == actor:
                        anchor = last = key
                    else:
                        actor = None
                elif (key in texts and ordinal_distance(last, key) > 0
                      and (not previous_actor or previous_actor == actor)):
                    ordinal += 1
                    last = key
                    if not previous_actor:
                        observations[key][(title, actor, anchor, ordinal)] += 1
                else:
                    actor = None
            elif not safe_title_control(op, parameters):
                actor = None
    names = {}
    for key, recorded in observations.items():
        if len(recorded) == 1:
            ((_, actor, _, _), occurrences), = recorded.items()
            if counts[key] == occurrences:
                names[key] = actor
    return names


def names_from_adjacent_commands(native, texts, existing, *, include_player_title=False,
                                include_repeated_title=False, include_sequential_titles=False,
                                include_display_titles=False):
    _, body, _ = native_body(native, b'ScriptDataContainer', SCENARIO_LIMIT)
    for offset, byte in enumerate(body[:5]):
        if not byte & 128:
            break
    else:
        raise FormatError('bounds', 'Native Death Mark II scenario length prefix changed')
    commands = json.loads(body[offset + 1:].decode('utf8'))['container']['pairs']
    counts = Counter()
    extra = {}
    speech_titles = defaultdict(Counter)
    for scene in commands:
        previous_title = None
        for command in scene['value']['commands']:
            code = command['commandId']
            params = command['parameters'] or []
            counts.update(key for i in range(len(params)) if (key:=literal_reference(params,i)) in texts)
            if code in SPEECH and len(params)==4:
                target = literal_reference(params,1)
                if target in texts and target not in existing:
                    if include_repeated_title:
                        speech_titles[target][previous_title] += 1
                    if previous_title and target != previous_title:
                        extra[target] = previous_title
            previous_title = literal_reference(params,0) if code in SET_TITLE and len(params)==1 else None
    names = {}
    for target, title in extra.items():
        needed = counts[target]
        if needed != 1 and (not include_repeated_title or needed < 2 or speech_titles[target].get(title) != needed):
            continue
        actor = source_title(title, texts, include_player_title)
        if actor:
            names[target] = actor
    if include_sequential_titles:
        names.update(continuation_speakers(commands, texts, {**existing, **names}, counts))
    if include_display_titles:
        names.update(forward_title_speakers(commands, texts, {**existing, **names}, counts))
    return names


class DeathMarkExplicitSpeakers:
    api_version = 1
    format_id = FORMAT
    version = '1.0.0'
    variant = VARIANT
    include_player_title = False
    include_repeated_title = False
    include_sequential_titles = False
    include_display_titles = False

    def __init__(self):
        self.parent = DeathMarkText()

    def validate_config(self, config):
        if dict(config) != {'variant': self.variant}:
            raise FormatError('config', 'Select exact Death Mark II explicit scenario titles')

    def parse(self, raw, config):
        self.validate_config(config)
        baseline = self.parent._parse(raw)
        start, length, rows = baseline.state
        texts = {row.key:row.value for row in rows}
        existing = {unit.key: unit.speaker for unit in baseline.units if unit.speaker}
        try:
            names = names_from_adjacent_commands(raw[start+length:], texts, existing,
                                                include_player_title=self.include_player_title,
                                                include_repeated_title=self.include_repeated_title,
                                                include_sequential_titles=self.include_sequential_titles,
                                                include_display_titles=self.include_display_titles)
        except (KeyError, IndexError, TypeError, UnicodeError, ValueError, RecursionError) as error:
            raise FormatError('metadata', 'Malformed Death Mark II scenario title layout') from error
        units = tuple(replace(unit, speaker=names[unit.key]) if unit.key in names else unit
                      for unit in baseline.units)
        return Document(self.format_id, raw, units, baseline)

    def render(self, document, replacements, config):
        self.validate_config(config)
        baseline = self.parse(document.raw, config)
        if not same(document, baseline):
            raise FormatError('snapshot', 'Death Mark II source speaker projection changed')
        return self.parent.render(baseline.state, replacements, {'variant':ROOT_VARIANT})


class DeathMarkPlayerTitleSpeakers(DeathMarkExplicitSpeakers):
    format_id = PLAYER_FORMAT
    variant = PLAYER_VARIANT
    include_player_title = True


class DeathMarkConsistentTitleSpeakers(DeathMarkPlayerTitleSpeakers):
    format_id = REPEATED_FORMAT
    variant = REPEATED_VARIANT
    include_repeated_title = True


class DeathMarkSequentialTitleSpeakers(DeathMarkConsistentTitleSpeakers):
    format_id = SEQUENTIAL_FORMAT
    variant = SEQUENTIAL_VARIANT
    include_sequential_titles = True


class DeathMarkDisplayTitleSpeakers(DeathMarkSequentialTitleSpeakers):
    format_id = DISPLAY_FORMAT
    variant = DISPLAY_VARIANT
    include_display_titles = True
