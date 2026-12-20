"""Small public-SDK example: a finite offline phrasebook, not an AI service."""
import json
from scriptneko.sdk import Document, Unit, FormatError, PluginError, TranslationResponse


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError('Duplicate JSON key')
        result[key] = value
    return result


class Messages:
    api_version = 1
    format_id = 'phrasebook:messages'

    def parse(self, raw, config):
        try:
            data = json.loads(raw, object_pairs_hook=unique_object)
            messages = data['messages']
            if not isinstance(messages, dict):
                raise ValueError('Expected object')
            units = []
            for index, (key, row) in enumerate(messages.items()):
                if (not key or not isinstance(row, dict) or not isinstance(row.get('source'), str)
                        or (row.get('target') is not None and not isinstance(row['target'], str))):
                    raise ValueError('Invalid message')
                units.append(Unit(key, row['source'], row.get('target'), order=index))
            return Document(self.format_id, raw, tuple(units), None)
        except (ValueError, KeyError, TypeError, UnicodeError):
            raise FormatError('structure', 'Expected unique messages with source and optional target') from None

    def render(self, document, translations, config):
        # Fresh data on each call; preserve unknown metadata and empty targets.
        if not translations:
            return document.raw
        data = json.loads(document.raw, object_pairs_hook=unique_object)
        for key, target in translations.items():
            data['messages'][key]['target'] = target
        return json.dumps(data, ensure_ascii=False, indent=2).encode('utf-8')


def generate(request, settings):
    if (request.source_locale, request.target_locale) != ('en', 'pl'):
        raise PluginError('Phrasebook demo supports only en → pl', code='invalid')
    phrases = {'Hello': 'Cześć', 'Goodbye': 'Do widzenia'}
    output = []
    for line in request.user.splitlines():
        fields = line.split('::', 2)
        if len(fields) != 3 or not fields[0] or fields[2] not in phrases:
            raise PluginError('Phrasebook demo has no translation for this input', code='invalid')
        output.append(fields[0] + '::' + phrases[fields[2]])
    if not output:
        raise PluginError('Phrasebook demo requires at least one input', code='invalid')
    return TranslationResponse('\n'.join(output))


def setup(context):
    context.register_provider(generate)
    context.register_format(Messages())
