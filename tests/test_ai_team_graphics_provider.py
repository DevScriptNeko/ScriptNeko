"""Registered synthetic vision provider: immutable inputs and saved-response recovery."""
from base64 import b64encode
from copy import deepcopy
import json
import unittest

import test_ai_team_provider as provider_fixture
from test_project_graphics import png
from scriptneko.adapters.provider_images import prepare_provider_image
from scriptneko.domain.ai_team import ROLE_PROMPTS
from scriptneko.domain.graphic_actions import validate
from scriptneko.sdk import ImageInputCapability,PluginContext,PluginError,TranslationResponse


class GraphicsProviderTests(unittest.TestCase):
    setUp=provider_fixture.AiTeamProviderTests.setUp

    def prepare_graphics(self,*,localized=True):
        self.manager.image_editors=lambda config:[]
        context=PluginContext('fixture')
        context.register_provider(lambda *_:self.manager.response,output_token_limit=True,
            image_input=lambda model:ImageInputCapability(max_images=10,input_token_bound=100) if model=='chosen' else None)
        self.manager.records['fixture']['context']=context
        self.context['kind']='graphics'
        self.settings['roles']={role:dict(row,prompts=deepcopy(ROLE_PROMPTS[role])) for role,row in self.settings['roles'].items()}
        self.plan=self.provider.prepare(self.settings,self.context)
        gid,source,current='a'*32,'b'*32,'c'*32
        graphic=dict(graphic_id=gid,graphic_revision=7,locale='en',current_source_version_id=source,
            source_sha256='f'*64,metadata=dict(name='menu.png',source_text='開始'),
            localization=dict(revision=2,current_version_id=current if localized else None,target_text='Start',notes=''),
            tag_revision=0,tag_catalog=[],comments=[],versions=[dict(id=source,review_revision=0)]+([dict(id=current,review_revision=1)] if localized else []))
        self.images=[]
        image=prepare_provider_image(png())
        class Evidence:
            def prepare(inner,uid,pid,selection):
                self.images.append(selection)
                return dict(graphic_id=gid,version_id=selection['version_id'],graphic_revision=7,original_sha256='f'*64,
                    mime=image.mime,width=image.width,height=image.height,sha256=image.sha256,data=b64encode(image.data).decode()),{}
        self.provider.graphic_evidence=Evidence()
        self.provider.graphics_actions=type('Actions',(),{'validate':staticmethod(validate)})()
        self.run=dict(self.run,kind='graphics',provider_plan=self.plan)
        self.graphics=[graphic]
        self.result=[dict(graphic_id=gid,actions=[dict(name='update_graphic_text',arguments=dict(graphic_id=gid,locale='en',
            expected_revision=2,expected_graphic_revision=7,expected_source_version_id=source,target_text='Start game'))],
            rationale='Readable menu wording.',issues=[],verdict='revise')]
        self.manager.response=TranslationResponse(json.dumps(self.result),123)

    def execute(self,role='proofreader'):
        return self.provider.execute(role,self.run,self.attempt,self.context,self.graphics,self.plan['roles'][role],
            on_request=lambda system,user:self.sent.append((system,user)),on_response=lambda text,tokens:self.captured.append((text,tokens)))

    def test_original_and_localized_pixels_reach_only_the_registered_vision_provider(self):
        self.prepare_graphics();result=self.execute()
        self.assertEqual(result,self.result)
        request=self.manager.requests[0]
        self.assertEqual(len(request.images),2);self.assertEqual(request.max_output_tokens,8192)
        saved=json.loads(request.user)
        self.assertEqual([item['version_id'] for item in saved['graphics'][0]['image_evidence']],['b'*32,'c'*32])
        self.assertNotIn('data',saved['graphics'][0]['image_evidence'][0]);self.assertNotIn('private-one',request.user)
        self.assertEqual(saved['project_instructions'],'Translate naturally.')
        self.assertEqual(len(self.sent),1);self.assertEqual(self.captured[0][1],123)
        self.assertIn(ROLE_PROMPTS['proofreader']['graphics'],request.system)

    def test_source_only_is_not_duplicated_and_saved_response_never_calls_a_model(self):
        self.prepare_graphics(localized=False);self.execute('translator')
        self.assertEqual(len(self.manager.requests[0].images),1)
        self.manager.requests.clear();self.images.clear()
        result=self.provider.parse_saved('translator',self.run,dict(self.attempt,response=json.dumps(self.result)),self.context,self.graphics,self.plan['roles']['translator'])
        self.assertEqual(result,self.result);self.assertEqual(self.manager.requests,[]);self.assertEqual(self.images,[])

    def test_text_only_or_replaced_vision_capability_is_rejected_before_dispatch(self):
        self.prepare_graphics()
        self.settings['roles']['proofreader']['model']='unknown'
        with self.assertRaises(PluginError):self.provider.prepare(self.settings,self.context)
        self.manager.records['fixture']['context'].image_input=lambda model:ImageInputCapability(max_images=1)
        with self.assertRaises(PluginError) as error:self.execute()
        self.assertEqual(error.exception.code,'provider_changed');self.assertEqual(self.manager.requests,[])

    def test_foreign_version_in_model_output_never_becomes_an_applicable_proposal(self):
        self.prepare_graphics();self.result[0]['actions'][0]['arguments']['expected_source_version_id']='d'*32
        self.manager.response=TranslationResponse(json.dumps(self.result),123)
        with self.assertRaises(PluginError):self.execute()
        self.assertEqual(len(self.captured),1)  # response remains inspectable for recovery
