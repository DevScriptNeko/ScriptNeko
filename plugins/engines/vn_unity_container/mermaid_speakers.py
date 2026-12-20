"""Conservative native Hazy script speaker bindings.

SPDX-License-Identifier: GPL-3.0-only
"""
from collections import defaultdict
import re
from urllib.parse import unquote_to_bytes

COMMAND = re.compile(r'[0-9]+\.([A-Za-z0-9_.]+)\((.*)\)\Z')
LABEL = re.compile(r'[0-9]+\.lbl\..+\Z')
FIELD = re.compile(r'([A-Za-z_][A-Za-z0-9_]*)=("[^"\r\n]*"|[^,\r\n]*)')
TEXT_KEY = re.compile(r'(?:^|[|,])txtid=([A-Za-z0-9_]{1,128})(?:,|\Z)')


def table(text):
    rows = defaultdict(set)
    for line in re.split(r'\r\n|\r|\n', text):
        if not line:
            continue
        key, separator, value = line.partition(',')
        if separator and re.fullmatch(r'[A-Za-z0-9_]{1,128}', key):
            rows[key].add(value)
    return {key: next(iter(values)) for key, values in rows.items() if len(values) == 1}


def fields(raw):
    values, position = {}, 0
    while position < len(raw):
        match = FIELD.match(raw, position)
        if match is None or match[1] in values:
            return None
        value = match[2]
        values[match[1]] = value[1:-1] if value.startswith('"') and value.endswith('"') else value
        position = match.end()
        if position != len(raw):
            if raw[position] != ',':
                return None
            position += 1
    return values


def clear_window_command(raw):
    values = fields(raw)
    return (values is not None and set(values) <= {'id', 'time'}
            and re.fullmatch(r'[A-Za-z0-9_]{1,128}', values.get('id', 'default')) is not None
            and re.fullmatch(r'[0-9]{1,12}(?:\.[0-9]{1,12})?', values.get('time', '0')) is not None)


def bindings(scripts, names, *, preserve_plain_clear=False):
    """Each native label starts with unknown speaker state.

    Only a direct native talker assignment followed within the same straight
    block by a message contributes a binding. Branches, calls and UI dispatch
    clear that state. Multiple different bindings remain unresolved.
    """
    result = defaultdict(set)
    for text in scripts:
        speaker = None
        for line in re.split(r'\r\n|\r|\n', text):
            if LABEL.fullmatch(line):
                speaker = None
                continue
            command = COMMAND.fullmatch(line)
            if command is None:
                if line and not line.startswith(('$', '&', '//')):
                    speaker = None
                continue
            op, arguments = command.groups()
            if op == 'adv.talker':
                values = fields(arguments)
                speaker = None
                if values is not None and 'name' in values and 'txtid' in values:
                    speaker = names.get(values['txtid'])
                    if speaker is None:
                        try:
                            speaker = unquote_to_bytes(values['name']).decode('utf8', 'strict')
                        except UnicodeError:
                            speaker = None
                    if (speaker is not None and (not speaker.strip() or len(speaker) > 128
                            or not speaker.isprintable() or speaker in ('???', '？？？'))):
                        speaker = None
            elif op == 'ui.openAdvText':
                key = TEXT_KEY.search(arguments)
                if key:
                    result[key[1]].add(speaker)
            elif preserve_plain_clear and op == 'adv.clearText' and clear_window_command(arguments):
                continue
            elif (op not in ('adv.setVar', 'adv.clearVar', 'sys.wait')
                    and not op.startswith(('cam.', 'chr.', 'snd.', 'spr.'))):
                speaker = None
    return {key: next(iter(labels)) for key, labels in result.items()
            if len(labels) == 1 and None not in labels}
