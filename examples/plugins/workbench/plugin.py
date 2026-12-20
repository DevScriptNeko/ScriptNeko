"""Complete offline extension. Only standard library and public SDK imports."""
import json
from scriptneko.sdk import (Document, Unit, TranslationResponse, PluginError,
                           DocumentChange, FormatError)


class DialogueFormat:
    api_version = 1
    format_id = 'workbench:dialogue'

    def parse(self, raw, config):
        try:
            data = json.loads(raw)
            rows = data['dialogues']
            units = tuple(Unit(row['key'], row['source'], row.get('target'), order=i) for i, row in enumerate(rows))
            return Document(self.format_id, raw, units, data)
        except (ValueError, KeyError, TypeError):
            raise FormatError('structure', 'Expected dialogues with key/source/optional target') from None

    def render(self, document, translations, config):
        data = json.loads(document.raw)
        for row in data['dialogues']:
            if row['key'] in translations:
                row['target'] = translations[row['key']]
        return json.dumps(data, ensure_ascii=False, indent=2).encode('utf-8')


def generate(request, settings):
    # This is an explicit demo, not an AI translation. No network or credentials.
    result = []
    for line in request.user.splitlines():
        key, _, content = line.partition('::')
        _, _, text = content.partition('::')
        result.append(key + '::' + settings['prefix'] + text)
    return TranslationResponse('\n'.join(result))


def setup(context):
    context.register_provider(generate)
    context.register_format(DialogueFormat())
    context.migrate_data(lambda version, state: {'visits': 0} | state)
    context.migrate_settings(lambda version, settings: {'prefix': settings.get('old_prefix', settings.get('prefix', 'DEMO: ')),
                                                      'max_characters': settings.get('max_characters', 100000)})

    def validate(event, settings):
        if len(event['text']) > settings['max_characters']:
            raise PluginError('Workbench: translation exceeds configured character limit', code='invalid')
    context.on('editor.before_save', validate)
    context.register_action('documents', lambda actor, data, settings: context.host.documents.list())
    context.register_action('entries', lambda actor, data, settings: context.host.documents.entries(data['document_id']))
    context.register_action('save', lambda actor, data, settings: context.host.documents.apply(
        [DocumentChange(data['document_id'], data['entry_id'], data['expected_revision'], {'target_text': data['text']})], data['operation_id']))
    context.register_action('preferences', lambda actor, data, settings: context.host.storage.update(
        lambda state: state | {'visits': state['visits'] + 1}))
    context.register_action('jobs', lambda actor, data, settings: context.host.jobs.list())
    context.register_action('job_control', lambda actor, data, settings: context.host.jobs.control(
        data['job_id'], data['action'], confirm_retry=data.get('confirm_retry', False)))
