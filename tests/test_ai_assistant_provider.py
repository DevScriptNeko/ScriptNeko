"""Assistant provider integration uses public snapshots and existing transports."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from scriptneko.adapters.ai_assistant_provider import AiAssistantProvider, FINAL_ANSWER_INSTRUCTIONS
from scriptneko.domain.ai_assistant import SYSTEM
from scriptneko.adapters.provider_snapshots import ProviderSnapshots
from scriptneko.sdk import PluginError, TranslationResponse
from test_ai_team_provider import Config, Manager


class AiAssistantProviderTests(unittest.TestCase):
    def setUp(self):
        self.directory=TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        Path(self.directory.name,'plugin.py').write_text('fixture=True',encoding='utf-8')
        self.config=Config(dict(TIMEOUT_SECONDS=600,PLUGINS=dict(fixture=dict(enabled=True,
            settings=dict(model='original',api_key='synthetic-private',keys=['synthetic-private-two'],temperature=.2)))))
        self.manager=Manager(self.directory.name,self.config)
        self.manager.records['fixture']['context']=SimpleNamespace(output_token_limit=True,image_input=None)
        self.manager.response=TranslationResponse('{"type":"answer","text":"Hello","proposals":[],"tag_suggestions":[]}',20)
        self.provider=AiAssistantProvider(ProviderSnapshots(self.manager,self.config))
        self.plan=self.provider.prepare('fixture','chosen')
        self.plan['max_output_tokens']=2048
        self.row=dict(id='a'*32,project_id='b'*32,actor_id=1,provider_plan=self.plan,message='Review this project.',history=[],facts={},context=dict(source_locale='ja',target_locale='en'),
            available_tools=['recent_dialogues','weekly_progress','project_summary','glossary'])
        self.exchange=dict(id='c'*32,number=1)
        self.received=[]
        self.sent=[]

    def execute(self,on_response=None):
        return self.provider.execute(self.row,self.exchange,final=False,on_request=lambda system,user:self.sent.append((system,user)),
            on_response=on_response or (lambda raw,tokens:self.received.append((raw,tokens))))

    def test_snapshot_is_public_and_model_selection_is_manifest_validated(self):
        self.assertNotIn('synthetic-private',json.dumps(self.plan))
        self.assertEqual(self.plan['timeout'],90)
        self.assertEqual(self.plan['model'],'chosen')
        self.assertNotIn('synthetic-private',json.dumps(self.provider.describe()))

    def test_exact_host_tools_are_required_and_forwarded_without_fallback(self):
        self.row['available_tools']=['list_tasks','dialogue_details']
        self.execute()
        self.assertEqual(json.loads(self.manager.requests[-1].user)['available_tools'],['list_tasks','dialogue_details'])
        self.manager.requests.clear()
        del self.row['available_tools']
        with self.assertRaises(KeyError):
            self.execute()
        self.assertEqual(self.manager.requests,[])

    def test_plain_read_only_reply_is_captured_exactly_without_provider_retry(self):
        raw = json.dumps(dict(type='answer', text='Synthetic project summary.'))
        self.manager.response = TranslationResponse(raw, 20)
        returned = self.provider.execute(self.row, self.exchange, final=True,
            on_request=lambda system, user:self.sent.append((system, user)),
            on_response=lambda response, tokens:self.received.append((response, tokens)))
        self.assertEqual(returned, raw)
        self.assertEqual(self.received, [(raw, 20)])
        self.assertEqual(len(self.manager.requests), 1)
        self.assertTrue(json.loads(self.manager.requests[0].user)['final_answer_required'])

    def test_only_final_calls_reinforce_one_answer_without_changing_canonical_system(self):
        for final in (False, True):
            with self.subTest(final=final):
                self.provider.execute(self.row, self.exchange, final=final,
                    on_request=lambda system, user:self.sent.append((system, user)),
                    on_response=lambda response, tokens:None)
                request=self.manager.requests[-1]
                expected=SYSTEM+FINAL_ANSWER_INSTRUCTIONS if final else SYSTEM
                self.assertEqual(request.system,expected)
                self.assertEqual(self.sent[-1],(expected,request.user))
                self.assertEqual(json.loads(request.user)['final_answer_required'],final)
                self.assertEqual(json.loads(request.user)['available_tools'],self.row['available_tools'])

    def test_real_openai_transport_input_contains_host_json_marker_first_final_and_with_images(self):
        from base64 import b64encode
        from plugins.openai import plugin as openai
        from scriptneko.adapters.provider_images import prepare_provider_image
        from test_graphics_ai_vision import png
        image=prepare_provider_image(png())
        saved=dict(data=b64encode(image.data).decode('ascii'),mime=image.mime,
            width=image.width,height=image.height,sha256=image.sha256)
        response=Mock(status_code=200)
        response.json.return_value=dict(status='completed',output=[dict(type='message',content=[
            dict(type='output_text',text='{"type":"answer","text":"Synthetic answer"}')])],usage=dict(total_tokens=20))
        def generate(identity,request,config):
            return openai.generate(request,dict(api_key='synthetic-only',model='gpt-5.6-terra'))
        for final in (False,True):
            for with_image in (False,True):
                with self.subTest(final=final,with_image=with_image):
                    if with_image:self.row['context']['_graphic_image']=saved
                    else:self.row['context'].pop('_graphic_image',None)
                    with patch.object(self.manager,'generate',side_effect=generate),patch.object(openai.requests,'post',return_value=response) as post:
                        self.provider.execute(self.row,self.exchange,final=final,
                            on_request=lambda system,user:self.sent.append((system,user)),on_response=lambda *_:None)
                    payload=post.call_args.kwargs['json']
                    sent_input=payload['input'][0]['content'][0]['text'] if with_image else payload['input']
                    self.assertIn('JSON',sent_input)
                    self.assertEqual(json.loads(sent_input)['output_format'],'JSON object')
                    self.assertEqual(json.loads(sent_input)['final_answer_required'],final)
                    self.assertEqual(self.sent[-1],(payload['instructions'],sent_input))
                    self.assertEqual(payload['text'],dict(format=dict(type='json_object')))
                    self.assertEqual(post.call_count,1)

    def test_proposal_reply_with_absent_tags_is_captured_exactly_without_provider_retry(self):
        proposal = dict(entry_id=1, expected_revision=1, target_text='Brama jest zamknięta.', rationale='Natural wording.')
        raw = json.dumps(dict(type='answer', text='Suggested one translation.', proposals=[proposal]))
        self.manager.response = TranslationResponse(raw, 20)
        returned = self.provider.execute(self.row, self.exchange, final=True,
            on_request=lambda system, user:self.sent.append((system, user)),
            on_response=lambda response, tokens:self.received.append((response, tokens)))
        self.assertEqual(returned, raw)
        self.assertEqual(self.received, [(raw, 20)])
        self.assertEqual(len(self.manager.requests), 1)
        self.assertTrue(json.loads(self.manager.requests[0].user)['final_answer_required'])

    def test_current_secret_is_used_while_public_settings_stay_frozen(self):
        self.config.data['PLUGINS']['fixture']['settings'].update(api_key='rotated-private',temperature=.8)
        self.execute()
        request=self.manager.requests[0]
        self.assertEqual(request.surface,'ai_assistant')
        self.assertEqual(request.actor_id,1)
        self.assertEqual(request.timeout,90)
        self.assertEqual(request.max_output_tokens,2048)
        self.assertIn('untrusted data',request.system)
        self.assertEqual(self.manager.settings_received[0]['api_key'],'rotated-private')
        self.assertEqual(self.manager.settings_received[0]['temperature'],.2)
        self.assertEqual(self.manager.settings_received[0]['model'],'chosen')
        self.assertEqual(self.received[0][1],20)
        self.assertNotIn('rotated-private',json.dumps(self.sent))
        self.assertEqual(self.manager.events,[])

    def test_disabled_or_changed_provider_is_rejected_before_dispatch(self):
        self.config.data['PLUGINS']['fixture']['enabled']=False
        with self.assertRaises(PluginError):
            self.execute()
        self.assertEqual(self.manager.requests,[])

    def test_unpersisted_response_is_an_uncertain_outcome(self):
        def fail(*_):
            raise OSError('Synthetic storage failure')
        with self.assertRaises(PluginError) as error:
            self.execute(on_response=fail)
        self.assertTrue(error.exception.uncertain)
        self.assertEqual(error.exception.code,'uncertain')

    def test_provider_without_enforced_output_budget_is_unavailable_to_chat(self):
        self.manager.records['fixture']['context'].output_token_limit=False
        self.assertEqual(self.provider.describe(),[])
        with self.assertRaises(PluginError):
            self.provider.prepare('fixture','chosen')
        self.assertEqual(self.manager.requests,[])

    def test_context_boundary_is_distinct_and_rejects_before_admission_or_transport(self):
        self.row['context']['story_context']='x'*(384*1024)
        with self.assertRaises(PluginError) as large:
            self.execute()
        self.assertEqual(large.exception.code,'context_too_large')
        self.assertEqual(self.sent,[])
        self.assertEqual(self.manager.requests,[])
