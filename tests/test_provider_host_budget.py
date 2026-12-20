"""Host output caps reach actual provider payloads; never real API traffic."""
from contextlib import contextmanager
from dataclasses import replace
from unittest import TestCase
from unittest.mock import MagicMock, Mock, patch

from plugin_manager import PluginManager
from scriptneko.sdk import PluginContext, PluginError, TranslationRequest, TranslationResponse
from plugins.deepseek import plugin as deepseek
from plugins.openai import plugin as openai
from plugins.gemini import plugin as gemini

REQUEST = TranslationRequest('system','test','a'*32,'file','batch',max_output_tokens=200)


class ProviderHostBudgetTests(TestCase):
    def test_host_budget_is_a_positive_integer_and_registration_is_typed(self):
        for value in (True,False,0,-1,1.5,'200'):
            with self.subTest(value=value),self.assertRaises(ValueError):
                replace(REQUEST,max_output_tokens=value)
        context=PluginContext('test')
        with self.assertRaises(ValueError):
            context.register_provider(lambda *_:TranslationResponse('ok'),output_token_limit='true')
        self.assertIsNone(context.provider)
        context.register_provider(lambda *_:TranslationResponse('ok'),output_token_limit=True)
        self.assertTrue(context.output_token_limit)

    def test_manager_refuses_bounded_dispatch_to_undeclared_plugin(self):
        context=PluginContext('synthetic')
        callback=Mock(return_value=TranslationResponse('ok'))
        context.register_provider(callback)
        manager=object.__new__(PluginManager)
        manager.enabled=lambda *args:True
        @contextmanager
        def operation(*args,**kwargs):
            yield context
        manager.operation=operation
        manager.settings=lambda *_:{}
        with self.assertRaises(PluginError) as error:
            manager.generate('synthetic',REQUEST,{})
        self.assertEqual(error.exception.code,'budget_unsupported')
        callback.assert_not_called()

    def test_deepseek_and_openai_take_smaller_host_or_saved_limit(self):
        for module,key,field in [(deepseek,['synthetic'],'max_tokens'),(openai,'synthetic','max_output_tokens')]:
            response=Mock(status_code=200)
            response.json.return_value=({'choices':[{'finish_reason':'stop','message':{'content':'ok'}}],'usage':{'prompt_tokens':11,'completion_tokens':29,'completion_tokens_details':{'reasoning_tokens':23},'total_tokens':40}}
                if module is deepseek else {'status':'completed','output':[{'type':'message','content':[{'type':'output_text','text':'ok'}]}],'usage':{'input_tokens':11,'output_tokens':29,'output_tokens_details':{'reasoning_tokens':23},'total_tokens':40}})
            for saved,expected in [(0,200),(500,200),(100,100)]:
                with self.subTest(provider=module.__name__,saved=saved),patch.object(module.requests,'post',return_value=response) as post:
                    result=module.generate(REQUEST,dict(api_key=key,model='fake',max_output_tokens=saved))
                    self.assertEqual(post.call_args.kwargs['json'][field],expected)
                    self.assertEqual(result.tokens,40)  # Includes reasoning, not visible text alone.

    def test_gemini_host_cap_and_no_hidden_retry_with_total_thought_usage(self):
        from google import genai
        response=genai.types.GenerateContentResponse(candidates=[genai.types.Candidate(finish_reason='STOP',
            content=genai.types.Content(parts=[genai.types.Part(text='ok')]))],
            usage_metadata=genai.types.GenerateContentResponseUsageMetadata(prompt_token_count=11,candidates_token_count=6,thoughts_token_count=23,total_token_count=40))
        client=MagicMock()
        client.__enter__.return_value=client
        client.models.generate_content.return_value=response
        for saved,expected in [(500,200),(100,100)]:
            with self.subTest(saved=saved),patch.object(genai,'Client',return_value=client) as factory:
                result=gemini.generate(REQUEST,dict(api_key='synthetic',model='fake',max_output_tokens=saved))
                self.assertEqual(client.models.generate_content.call_args.kwargs['config'].max_output_tokens,expected)
                self.assertEqual(factory.call_args.kwargs['http_options']['retry_options']['attempts'],1)
                self.assertEqual(result.tokens,40)

    def test_builtins_declare_enforced_output_cap(self):
        for module in (deepseek,openai,gemini):
            context=PluginContext(module.__name__)
            module.setup(context)
            self.assertTrue(context.output_token_limit)
