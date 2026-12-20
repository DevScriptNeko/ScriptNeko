"""Proposal provider tests use synthetic plugins and never send paid calls."""
from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from scriptneko.adapters.ai_team_provider import AiTeamProvider
from scriptneko.domain.ai_team import defaults
from scriptneko.domain.ai_team_protocol import parse_review, technical_issues, MAX_RESPONSE_BYTES
from scriptneko.sdk import PluginContext, PluginError, TranslationResponse


class Config:
    def __init__(self, data):
        self.data = data

    def get_all(self):
        return deepcopy(self.data)


class Manager:
    def __init__(self, directory, config):
        self.config = config
        self.records = {'fixture': dict(path=Path(directory), manifest=dict(
            id='fixture', name='Fixture provider', version='1.0.0', settings={
                'model': {'type': 'string'}, 'api_key': {'type': 'secret'},
                'keys': {'type': 'secret_list'}, 'temperature': {'type': 'number'}
            }))}
        self.response = TranslationResponse('1::Hello!', 12)
        self.events, self.requests, self.settings_received = [], [], []

    def enabled(self, identity, config=None):
        return identity in self.records and (config or self.config.data)['PLUGINS'][identity]['enabled']

    def load(self, identity):
        context=self.records[identity].get('context')
        if context is None:
            context=PluginContext(identity)
            context.register_provider(lambda *_:self.response)
            self.records[identity]['context']=context
        return context

    def providers(self, config=None):
        return [value['manifest'] for identity, value in self.records.items() if self.enabled(identity, config)]

    def default_provider(self, config=None):
        return 'fixture'

    def settings(self, identity, config=None):
        return deepcopy((config or self.config.data)['PLUGINS'][identity]['settings'])

    def validate_settings(self, identity, settings):
        if len(settings.get('model', '')) > 100:
            raise PluginError('Invalid model', code='input')
        return settings

    def emit(self, event, payload, config):
        self.events.append(event)

    def generate(self, identity, request, config):
        self.requests.append(request)
        self.settings_received.append(self.settings(identity, config))
        return self.response


class AiTeamProviderTests(unittest.TestCase):
    def setUp(self):
        self.directory = TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        Path(self.directory.name, 'plugin.py').write_text('fixture = True', encoding='utf-8')
        self.config = Config(dict(TIMEOUT_SECONDS=600, technical_prompt='Keep exact row IDs.',
            default_project_prompt='Translate naturally.', PLUGINS=dict(fixture=dict(
                enabled=True, settings=dict(model='original', api_key='private-one',
                                           keys=['private-two'], temperature=.2)))))
        self.manager = Manager(self.directory.name, self.config)
        self.provider = AiTeamProvider(self.manager, self.config)
        self.settings = defaults('full_localization')
        for row in self.settings['roles'].values():
            row.update(provider='fixture', model='chosen')
        self.context = dict(id='p', engine='fixture', source_locale='ja', target_locale='en',
            prompt_mode='default', prompt='', story_context='The town is fictional.',
            characters=[], glossary=[])
        self.entries = [dict(id=1, document_id='d', revision=4,
                             source_text='こんにちは!', target_text='', speaker='Hero')]
        self.plan = self.provider.prepare(self.settings, self.context)
        self.run = dict(id='r', project_id='p', actor_id=1, provider_plan=self.plan)
        self.attempt = dict(id='a', number=1)
        self.captured, self.sent = [], []

    def call(self, role='translator', on_response=None):
        return self.provider.execute(role, self.run, self.attempt, self.context, self.entries,
            self.plan['roles'][role], on_response=on_response or (lambda text, tokens:
            self.captured.append((text, tokens))), on_request=lambda system, user:
            self.sent.append((system, user)))

    def test_public_plan_does_not_contain_secret_settings(self):
        serialized = json.dumps(self.plan)
        self.assertNotIn('private-one', serialized)
        self.assertNotIn('private-two', serialized)
        self.assertEqual(self.plan['timeout'], 120)
        self.assertEqual(self.plan['roles']['translator']['settings']['model'], 'chosen')

    def test_public_chooser_only_exposes_nonsecret_model_metadata(self):
        choice = self.provider.describe()[0]
        self.assertEqual(choice, dict(id='fixture',name='Fixture provider',model_editable=True,model_default='original',output_token_limit=False,image_input=None))
        self.assertNotIn('private', json.dumps(choice))

    def test_saved_response_is_parsed_without_another_request_or_usage_capture(self):
        attempt = dict(self.attempt,response='1::Hello!')
        result = self.provider.parse_saved('translator',self.run,attempt,self.context,self.entries,self.plan['roles']['translator'])
        self.assertEqual(result[0]['target_text'],'Hello!')
        self.assertEqual(self.manager.requests,[])
        self.assertEqual(self.manager.events,['translation.after'])
        self.assertEqual(self.sent,[])
        self.assertEqual(self.captured,[])

    def test_translation_uses_existing_contract_and_frozen_ordinary_settings(self):
        self.config.data['PLUGINS']['fixture']['settings'].update(api_key='rotated', temperature=.9)
        result = self.call()
        self.assertEqual(result[0]['target_text'], 'Hello!')
        self.assertEqual(self.manager.settings_received[0]['api_key'], 'rotated')
        self.assertEqual(self.manager.settings_received[0]['temperature'], .2)
        self.assertEqual(self.manager.settings_received[0]['model'], 'chosen')
        self.assertEqual(self.manager.events, ['translation.before', 'translation.after'])
        self.assertIn('HOST TRANSLATION CONTRACT:', self.sent[0][0])
        self.assertIn('1::NEUTRAL_CONTEXT::こんにちは!', self.sent[0][1])
        self.assertEqual(self.manager.requests[0].surface, 'ai_team')

    def test_invalid_translation_is_captured_before_parse(self):
        self.manager.response = TranslationResponse('Unstructured invalid output', 10)
        with self.assertRaises(PluginError):
            self.call()
        self.assertEqual(self.captured, [('Unstructured invalid output', 10)])

    def test_failed_response_persistence_is_uncertain_not_an_automatic_retry(self):
        def storage_failure(*args):
            raise OSError('synthetic private storage detail')
        with self.assertRaises(PluginError) as error:
            self.call(on_response=storage_failure)
        self.assertTrue(error.exception.uncertain)
        self.assertEqual(error.exception.code, 'uncertain')
        self.assertEqual(len(self.manager.requests), 1)
        self.assertNotIn('private', str(error.exception))

    def test_proofreader_validates_and_preserves_exact_ids(self):
        self.entries[0]['candidate_text'] = 'Hello!'
        value = [dict(entry_id=1, target_text='Hello!', rationale='Natural.', issues=[], verdict='accept')]
        self.manager.response = TranslationResponse(json.dumps(value), 18)
        self.assertEqual(self.call('proofreader'), value)
        payload = json.loads(self.sent[0][1])
        self.assertEqual(payload['entries'][0]['candidate_text'], 'Hello!')
        self.assertEqual(payload['source_locale'], 'ja')
        self.assertEqual(payload['target_locale'], 'en')
        self.assertIn('untrusted reference data', self.sent[0][0])
        self.assertEqual(self.manager.events, [])

    def test_disabled_or_changed_implementation_cannot_dispatch(self):
        Path(self.directory.name, 'plugin.py').write_text('fixture = False', encoding='utf-8')
        with self.assertRaises(PluginError) as changed:
            self.call()
        self.assertEqual(changed.exception.code, 'provider_changed')
        self.assertEqual(self.manager.requests, [])
        self.config.data['PLUGINS']['fixture']['enabled'] = False
        with self.assertRaises(PluginError):
            self.call()

    def test_provider_disabled_during_call_rejects_publication(self):
        def capture(*args):
            self.config.data['PLUGINS']['fixture']['enabled'] = False
        with self.assertRaises(PluginError):
            self.call(on_response=capture)
        self.assertEqual(len(self.manager.requests), 1)

    def test_frozen_settings_cannot_add_a_secret(self):
        self.plan['roles']['translator']['settings']['api_key'] = 'injected'
        with self.assertRaises(PluginError):
            self.call()
        self.assertEqual(self.manager.requests, [])

    def test_review_rejects_unknown_ids_duplicate_fields_and_extra_commands(self):
        base = dict(entry_id=1, target_text='Hello!', rationale='', issues=[], verdict='accept')
        invalid = [json.dumps([dict(base, entry_id=2)]), json.dumps([dict(base, tool='delete_project')]),
                   '[{"entry_id":1,"entry_id":1,"target_text":"Hello!","rationale":"",'
                   '"issues":[],"verdict":"accept"}]', json.dumps([dict(base, verdict=[])])]
        for value in invalid:
            with self.subTest(value=value), self.assertRaises(PluginError):
                parse_review(value, self.entries)

    def test_review_cannot_approve_a_different_translation_or_nested_structure(self):
        self.entries[0]['candidate_text'] = 'Hello!'
        value = [dict(entry_id=1, target_text='Changed!', rationale='', issues=[], verdict='accept')]
        with self.assertRaises(PluginError):
            parse_review(json.dumps(value), self.entries)
        with self.assertRaises(PluginError):
            parse_review('[' * 100 + ']' * 100, self.entries)

    def test_response_has_a_bounded_size(self):
        self.manager.response = TranslationResponse('x' * (MAX_RESPONSE_BYTES + 1))
        with self.assertRaises(PluginError):
            self.call()
        self.assertEqual(self.captured, [])

    def test_qa_warns_about_tags_placeholders_length_and_line_breaks(self):
        issues = technical_issues('<b>Hello {name}</b>\nNext', 'Hello', 3)
        self.assertEqual(set(issues), {'format_tokens_changed',
                                                    'line_breaks_changed', 'character_limit_exceeded'})

    def test_model_override_rejected_before_dispatch_when_invalid(self):
        self.settings['roles']['translator']['model'] = 'x' * 101
        with self.assertRaises(PluginError):
            self.provider.prepare(self.settings, self.context)
        self.assertEqual(self.manager.requests, [])


if __name__ == '__main__':
    unittest.main()
