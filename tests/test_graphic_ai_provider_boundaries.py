"""Synthetic provider checks: original images, frozen plans and bounded billing."""
from copy import deepcopy
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import json
import unittest

import test_ai_team_provider as fixture
import test_graphic_text_analysis as analysis_fixture
from scriptneko.adapters.graphic_ai_provider import GraphicAiProvider
from scriptneko.adapters.graphic_analysis_images import prepare_analysis_images
from scriptneko.domain.ai_assistant_limits import request_reservation
from scriptneko.domain.graphic_text_analysis import QUALITY_CHECKS, OUTPUT_TOKENS, parse_analysis_response
from scriptneko.services.graphic_ai_workflow import defaults
from scriptneko.services.edits import EditError
from scriptneko.sdk import ImageInputCapability, PluginContext, PluginError, TranslationResponse


class GraphicAiProviderBoundaryTests(unittest.TestCase):
    def setUp(self):
        directory=self.enterContext(TemporaryDirectory())
        Path(directory,'plugin.py').write_text('synthetic_vision = True',encoding='utf-8')
        self.config=fixture.Config(dict(TIMEOUT_SECONDS=60,PLUGINS=dict(fixture=dict(enabled=True,
            settings=dict(model='vision',api_key='private-test-key',keys=['private-second-key'],temperature=.2)))))
        self.manager=fixture.Manager(directory,self.config)
        self.cap=ImageInputCapability(max_images=10,input_token_bound=1234)
        declared=PluginContext('fixture')
        declared.register_provider(lambda *_:self.manager.response,output_token_limit=True,
                                   image_input=lambda model:self.cap if model=='vision' else None)
        self.manager.records['fixture']['context']=declared
        self.manager.image_editors=lambda _config:[]
        self.original=analysis_fixture.png(1800,200)
        self.output=analysis_fixture.png(1800,200)
        self.source_sha=sha256(self.original).hexdigest()
        self.gid,self.vid,self.job_id='a'*32,'b'*32,'c'*32
        evidence=prepare_analysis_images(self.original,self.cap).evidence
        self.analysis=parse_analysis_response(json.dumps(analysis_fixture.detected()),evidence)
        self.job=dict(id=self.job_id,project_id='d'*32,actor_id=1,graphic_id=self.gid,
            source_version_id=self.vid,state='ready',output_image=self.output,
            output_metadata=dict(sha256=sha256(self.output).hexdigest()))
        self.work=SimpleNamespace(graphics=SimpleNamespace(image_bytes=lambda *_:(self.original,dict(sha256=self.source_sha))),
            image_edits=SimpleNamespace(by_id=lambda _:deepcopy(self.job)),
            graphic_analysis_cache=SimpleNamespace(get=lambda *_args,**_kwargs:dict(result=deepcopy(self.analysis))))
        class Work:
            def __enter__(inner):return self.work
            def __exit__(inner,*args):return False
        editor_plan=dict(provider='fixture',model='image-edit',version='1.0.0',implementation_hash='e'*64,
                         settings={},image_edit={},timeout=60)
        self.editor=SimpleNamespace(prepare=lambda *_:deepcopy(editor_plan),check=lambda _:None)
        graphics=SimpleNamespace(authorize_in_work=lambda *_:None)
        self.provider=GraphicAiProvider(self.manager,self.config,Work,graphics,self.editor)
        self.settings=defaults()|dict(mode='localize')
        for name in ('detector','quality'):
            self.settings[name].update(provider='fixture',model='vision')
        self.settings['editor'].update(provider='fixture',model='image-edit')
        self.context=dict(source_locale='en',target_locale='pl',glossary=[dict(term='Start',trans='Rozpocznij',notes='menu')],
                          prompt='Project reference only',story_context='A fictional city')
        self.plan=self.provider.prepare(self.settings,self.context)
        self.job['plan']=deepcopy(self.plan['editor'])
        self.run=dict(id='f'*32,project_id='d'*32,actor_id=1,settings=self.settings,
                      snapshot=dict(provider_plan=self.plan,context=self.context))
        self.item=dict(graphic_id=self.gid,source_version_id=self.vid,source_sha256=self.source_sha,
                       image_job_id=self.job_id,analysis_cache_key='9'*64)

    def claimed(self,stage='detect'):
        prepared=self.provider.prepare_call(self.run,self.item,stage)
        role='graphic_detector' if stage=='detect' else 'graphic_quality'
        return dict(run=self.run,attempt=dict(id='8'*32,number=1),roleplan=self.plan['roles'][role],
                    workflow=dict(prepared=prepared,item=self.item,stage=stage))

    def test_original_tiles_and_conservative_reservation_use_the_canonical_budget_contract(self):
        prepared=self.provider.prepare_call(self.run,self.item,'detect')
        self.assertEqual(len(prepared['images']),2)
        self.assertEqual(prepared['images'][0].width,1024)
        self.assertEqual(prepared['evidence']['scope_coverage'],1)
        expected=request_reservation(prepared['system'],prepared['user'],OUTPUT_TOKENS,
                                     image_tokens=len(prepared['images'])*self.cap.input_token_bound)
        self.assertGreaterEqual(prepared['token_reservation'],expected)

    def test_project_pair_drives_the_sdk_request_and_analysis_cache(self):
        previous=self.provider.prepare_call(self.run,self.item,'detect')['cache_key']
        self.context.update(source_locale='ja',target_locale='de')
        claim=self.claimed('detect')
        self.manager.response=TranslationResponse(json.dumps(analysis_fixture.detected()),25)
        self.provider.execute(claim,lambda _:None,lambda *_:None)
        request=self.manager.requests[-1];payload=json.loads(request.user)
        self.assertEqual((request.source_locale,request.target_locale),('ja','de'))
        self.assertEqual((payload['expected_language'],payload['target_locale']),('ja','de'))
        self.assertNotEqual(previous,claim['workflow']['prepared']['cache_key'])
        self.assertNotIn('source_locale',self.settings);self.assertNotIn('target_locale',self.settings)

    def test_quality_pair_and_exchange_contain_original_reference_without_metadata_or_credentials(self):
        claim=self.claimed('quality');prepared=claim['workflow']['prepared']
        quality={key:True for key in QUALITY_CHECKS}|dict(source_remaining=False)
        self.manager.response=TranslationResponse(json.dumps(analysis_fixture.detected(quality=quality)),321)
        sent,captured=[],[]
        result=self.provider.execute(claim,sent.append,lambda text,tokens:captured.append((text,tokens)))
        self.assertTrue(result['qa_passed']);self.assertEqual(len(prepared['images']),4)
        request=self.manager.requests[0];payload=json.loads(request.user)
        self.assertEqual(payload['comparison_tiles_start'],2)
        self.assertEqual(request.max_output_tokens,OUTPUT_TOKENS)
        self.assertEqual(request.target_locale,'pl')
        self.assertEqual(payload['context']['glossary'][0]['trans'],'Rozpocznij')
        self.assertNotIn('images',sent[0]);self.assertNotIn('private-test-key',json.dumps(sent))
        self.assertEqual(captured[0][1],321)
        saved=dict(claim,attempt=claim['attempt']|dict(request=sent[0],response=captured[0][0]))
        self.assertEqual(self.provider.parse_saved(saved),result)
        self.assertEqual(len(self.manager.requests),1)

    def test_quality_requires_two_image_capacity_at_admission_before_detect_or_edit_costs(self):
        self.cap=ImageInputCapability(max_images=1)
        with self.assertRaises(PluginError):self.provider.prepare(self.settings,self.context)
        self.assertEqual(self.manager.requests,[])

    def test_changed_capability_disabled_plugin_and_source_digest_block_dispatch(self):
        self.cap=ImageInputCapability(max_images=2)
        with self.assertRaises(PluginError):self.claimed()
        self.cap=ImageInputCapability(max_images=10,input_token_bound=1234)
        self.config.data['PLUGINS']['fixture']['enabled']=False
        with self.assertRaises(PluginError):self.claimed()
        self.config.data['PLUGINS']['fixture']['enabled']=True
        self.item['source_sha256']='0'*64
        with self.assertRaises(EditError):self.claimed()
        self.assertEqual(self.manager.requests,[])

    def test_quality_cannot_read_another_owner_or_replaced_editor_job(self):
        self.job['actor_id']=2
        with self.assertRaises(EditError):self.claimed('quality')
        self.job['actor_id']=1;self.job['plan']['model']='different-editor'
        with self.assertRaises(EditError):self.claimed('quality')
        self.assertEqual(self.manager.requests,[])

    def test_saved_response_capture_failure_is_uncertain_and_never_reissues_a_paid_call(self):
        claim=self.claimed();self.manager.response=TranslationResponse(json.dumps(analysis_fixture.detected()),99)
        def failed(*_):raise OSError('synthetic private storage error')
        with self.assertRaises(PluginError) as error:self.provider.execute(claim,lambda _:None,failed)
        self.assertTrue(error.exception.uncertain);self.assertEqual(error.exception.code,'uncertain')
        self.assertEqual(len(self.manager.requests),1);self.assertNotIn('private',str(error.exception))

    def test_non_ascii_reference_context_obeys_the_byte_boundary_and_marks_omissions(self):
        context=dict(source_locale='ja',target_locale='pl',prompt='😀'*10000,story_context='語'*10000,
            glossary=[dict(term='😀'*2000,trans='語'*2000,notes='ż'*2000) for _ in range(40)],
            api_key='must-not-enter-reference')
        result=self.provider.reference_context(context)
        self.assertLessEqual(len(json.dumps(result,ensure_ascii=False,separators=(',',':')).encode()),32*1024)
        self.assertTrue(result['prompt_truncated']);self.assertTrue(result['story_context_truncated'])
        self.assertTrue(result['glossary_truncated']);self.assertNotIn('api_key',result)
        self.assertTrue(all(set(row)=={'term','trans','notes'} for row in result['glossary']))


if __name__=='__main__':
    unittest.main()
