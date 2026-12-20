"""Offline provider transport tests: synthetic keys, no external HTTP requests."""
import sys
from pathlib import Path
import unittest
from unittest.mock import Mock, MagicMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scriptneko.sdk import PluginError, TranslationRequest
from plugin_manager import PluginManager
from plugins.deepseek import plugin as deepseek
from plugins.openai import plugin as openai
from plugins.gemini import plugin as gemini

REQUEST = TranslationRequest('system', '1::text', 'a'*32, 'file', 'batch', attempt=1)


class ProviderTests(unittest.TestCase):
    def test_openai_assistant_json_mode_preserves_ordinary_translation_payload(self):
        settings={'api_key':'synthetic-only','model':'gpt-5.6-terra','temperature':1.0}
        response=Mock(status_code=200)
        response.json.return_value={'status':'completed','output':[{'type':'message','content':[
            {'type':'output_text','text':'{"type":"answer","text":"Synthetic answer"}'}]}],
            'usage':{'total_tokens':31}}
        assistant=TranslationRequest('Return one JSON object.','Synthetic question','a'*32,
            'AI_ASSISTANT','b'*32,surface='ai_assistant',max_output_tokens=1024)
        for request,expected in ((assistant,True),(REQUEST,False)):
            with self.subTest(surface=request.surface),patch.object(openai.requests,'post',return_value=response) as post:
                result=openai.generate(request,settings)
                payload=post.call_args.kwargs['json']
                self.assertEqual('text' in payload,expected)
                if expected:
                    self.assertEqual(payload['text'],{'format':{'type':'json_object'}})
                    self.assertEqual(payload['max_output_tokens'],1024)
                self.assertIs(payload['store'],False)
                self.assertEqual(payload['temperature'],1.0)
                self.assertEqual(result.tokens,31)
                self.assertEqual(post.call_count,1)

    def test_deepseek_assistant_requests_json_without_changing_file_translation(self):
        settings={'api_key':['synthetic-only'],'model':'fixture','temperature':1.3}
        response=Mock(status_code=200)
        response.json.return_value={'choices':[{'finish_reason':'stop','message':{
            'content':'{"type":"answer","text":"Synthetic answer"}'}}],'usage':{'total_tokens':31}}
        assistant=TranslationRequest('Return one JSON object.','Synthetic question','a'*32,
            'AI_ASSISTANT','b'*32,surface='ai_assistant',max_output_tokens=1024)
        for request,expected in ((assistant,True),(REQUEST,False)):
            with self.subTest(surface=request.surface),patch.object(deepseek.requests,'post',return_value=response) as post:
                result=deepseek.generate(request,settings)
                payload=post.call_args.kwargs['json']
                self.assertEqual('response_format' in payload,expected)
                if expected:
                    self.assertEqual(payload['response_format'],{'type':'json_object'})
                    self.assertEqual(payload['max_tokens'],1024)
                self.assertEqual(payload['temperature'],1.3)
                self.assertEqual(result.tokens,31)
                self.assertEqual(post.call_count,1)

    def test_current_deepseek_defaults_and_explicit_thinking_keep_reasoning_out_of_translation(self):
        manager = PluginManager()
        settings = manager.settings('deepseek', {}) | {'api_key': ['synthetic-only']}
        response = Mock(status_code=200)
        response.json.return_value = {'choices': [{'finish_reason': 'stop', 'message': {
            'content': '1::Synthetic translation', 'reasoning_content': 'Hidden reasoning'}}]}
        for thinking in (False, True):
            with self.subTest(thinking=thinking), patch.object(deepseek.requests, 'post', return_value=response) as post:
                result = deepseek.generate(REQUEST, settings | {'thinking_enabled': thinking})
                payload = post.call_args.kwargs['json']
                self.assertEqual(payload['model'], 'deepseek-flash')
                self.assertEqual(payload['thinking'], {'type': 'enabled' if thinking else 'disabled'})
                self.assertEqual('temperature' in payload, not thinking)
                self.assertEqual(result.text, '1::Synthetic translation')
        with patch.object(deepseek.requests, 'post') as post:
            with self.assertRaises(PluginError):
                deepseek.generate(REQUEST, settings | {'thinking_enabled': 'true'})
            post.assert_not_called()

    def test_current_gemini_default_reaches_the_sdk_without_changing_a_saved_model(self):
        from google import genai
        manager = PluginManager()
        settings = manager.settings('gemini', {}) | {'api_key': 'synthetic-only'}
        response = genai.types.GenerateContentResponse(candidates=[genai.types.Candidate(
            finish_reason='STOP', content=genai.types.Content(parts=[genai.types.Part(text='1::Synthetic')]))])
        client = MagicMock()
        client.__enter__.return_value = client
        client.models.generate_content.return_value = response
        with patch.object(genai, 'Client', return_value=client):
            self.assertEqual(gemini.generate(REQUEST, settings).text, '1::Synthetic')
        self.assertEqual(client.models.generate_content.call_args.kwargs['model'], 'gemini-3.8-flash')
        config = client.models.generate_content.call_args.kwargs['config']
        payload = config.model_dump(exclude_none=True)
        self.assertFalse({'temperature', 'top_p', 'top_k'} & payload.keys())
        selected = {'PLUGINS': {'gemini': {'settings': {'model': 'synthetic-selected-model'}}}}
        self.assertEqual(manager.settings('gemini', selected)['model'], 'synthetic-selected-model')

    def test_deepseek_rejects_scalar_keys_before_network(self):
        with patch.object(deepseek.requests, 'post') as post:
            with self.assertRaises(PluginError):
                deepseek.generate(REQUEST, {'api_key':'private-key', 'model':'fixture'})
            post.assert_not_called()

    def test_missing_keys(self):
        for module in (deepseek, openai, gemini):
            with self.subTest(provider=module.__name__), self.assertRaises(PluginError):
                module.generate(REQUEST, {'model': 'fixture'})

    def test_http_errors_and_close(self):
        for module in (deepseek, openai):
            for code, retryable in ((400, False), (401, False), (429, True), (500, True)):
                response = Mock(status_code=code)
                with self.subTest(provider=module.__name__, code=code), patch.object(module.requests, 'post', return_value=response):
                    with self.assertRaises(PluginError) as caught:
                        module.generate(REQUEST, {'api_key': ['synthetic'] if module is deepseek else 'synthetic', 'model': 'fixture'})
                    self.assertEqual(caught.exception.retryable, retryable)
                    response.close.assert_called_once()

    def test_timeout_and_invalid_json(self):
        for module in (deepseek, openai):
            with patch.object(module.requests, 'post', side_effect=module.requests.Timeout('secret-body')):
                with self.assertRaises(PluginError) as caught:
                    module.generate(REQUEST, {'api_key': ['synthetic'] if module is deepseek else 'synthetic', 'model': 'fixture'})
                self.assertTrue(caught.exception.retryable)
                self.assertNotIn('secret-body', str(caught.exception))
            response = Mock(status_code=200)
            response.json.side_effect = ValueError('secret-body')
            with patch.object(module.requests, 'post', return_value=response), self.assertRaises(PluginError):
                module.generate(REQUEST, {'api_key': ['synthetic'] if module is deepseek else 'synthetic', 'model': 'fixture'})
            response.close.assert_called_once()

    def test_deepseek_parameters_and_rotation(self):
        response = Mock(status_code=200)
        response.json.return_value = {'choices': [{'finish_reason': 'stop', 'message': {'content': '1::ok'}}], 'usage': {'total_tokens': 12}}
        for rotate, expected in ((True, 'second'), (False, 'first')):
            with patch.object(deepseek.requests, 'post', return_value=response) as post:
                result = deepseek.generate(REQUEST, {'api_key': ['first', 'second'], 'model': 'fixture', 'rotate_keys': rotate, 'temperature': 0.3, 'max_output_tokens': 100})
                self.assertEqual(result.tokens, 12)
                args = post.call_args.kwargs
                self.assertEqual(args['headers']['Authorization'], 'Bearer ' + expected)
                self.assertEqual(args['json']['max_tokens'], 100)
                self.assertEqual(args['json']['temperature'], 0.3)
                self.assertEqual(args['timeout'], REQUEST.timeout)

    def test_deepseek_rejects_partial_and_malformed(self):
        for reason, retry in (('length', False), ('content_filter', False), ('insufficient_system_resource', True), ('tool_calls', False)):
            with self.assertRaises(PluginError) as caught:
                deepseek.parse_response({'choices': [{'finish_reason': reason, 'message': {'content': 'partial'}}]})
            self.assertEqual(caught.exception.retryable, retry)
        for data in (None, {}, {'choices': []}, {'choices': [{'message': {'content': None}}]}):
            with self.assertRaises(PluginError):
                deepseek.parse_response(data)

    def test_openai_parameters_and_output(self):
        response = Mock(status_code=200)
        response.json.return_value = {'status': 'completed', 'output': [{'type': 'message', 'content': [{'type': 'output_text', 'text': '1::ok'}]}], 'usage': {'total_tokens': 9}}
        with patch.object(openai.requests, 'post', return_value=response) as post:
            result = openai.generate(REQUEST, {'api_key': 'synthetic', 'model': 'fixture', 'send_temperature': False, 'max_output_tokens': 100})
        self.assertEqual(result.text, '1::ok')
        self.assertEqual(result.tokens, 9)
        payload = post.call_args.kwargs['json']
        self.assertNotIn('temperature', payload)
        self.assertFalse(payload['store'])
        self.assertEqual(payload['max_output_tokens'], 100)

    def test_openai_refuses_partial_refusal_and_malformed(self):
        cases = [None, {}, {'output': None}, {'status': 'incomplete', 'incomplete_details': {'reason': 'max_output_tokens'}},
                 {'output': [{'type': 'message', 'content': [{'type': 'refusal', 'refusal': 'private'}]}]},
                 {'status': 'failed', 'error': {'code': 'server_error'}}]
        for data in cases:
            with self.subTest(data=data), self.assertRaises(PluginError):
                openai.parse_response(data)

    def test_gemini_sdk_transport_and_thought_filter(self):
        from google import genai
        response = genai.types.GenerateContentResponse(candidates=[genai.types.Candidate(
            finish_reason='STOP', content=genai.types.Content(parts=[genai.types.Part(text='hidden', thought=True), genai.types.Part(text='1::ok')]))],
            usage_metadata=genai.types.GenerateContentResponseUsageMetadata(total_token_count=15))
        client = MagicMock()
        client.__enter__.return_value = client
        client.models.generate_content.return_value = response
        with patch.object(genai, 'Client', return_value=client) as factory:
            result = gemini.generate(REQUEST, {'api_key': 'synthetic', 'model': 'fixture', 'max_output_tokens': 123})
        self.assertEqual((result.text, result.tokens), ('1::ok', 15))
        self.assertEqual(factory.call_args.kwargs['http_options']['timeout'], 120000)
        config = client.models.generate_content.call_args.kwargs['config']
        self.assertEqual(config.max_output_tokens, 123)
        self.assertIsNone(config.temperature)
        self.assertIsNone(config.top_p)
        self.assertEqual(len(config.safety_settings), 4)
        client.__exit__.assert_called_once()

    def test_gemini_blocked_truncated_empty(self):
        from google import genai
        cases = [genai.types.GenerateContentResponse(),
                 genai.types.GenerateContentResponse(prompt_feedback={'block_reason': 'SAFETY'}),
                 genai.types.GenerateContentResponse(candidates=[{'finish_reason': 'MAX_TOKENS', 'content': {'parts': [{'text': 'partial'}]}}]),
                 genai.types.GenerateContentResponse(candidates=[{'finish_reason': 'STOP'}])]
        for response in cases:
            with self.assertRaises(PluginError):
                gemini.parse_response(response)

    def test_gemini_errors_do_not_expose_provider_body(self):
        from google import genai
        for code, retryable in ((401, False), (429, True), (503, True)):
            error = RuntimeError('secret-body')
            error.code = code
            with patch.object(genai, 'Client', side_effect=error), self.assertRaises(PluginError) as caught:
                gemini.generate(REQUEST, {'api_key': 'synthetic', 'model': 'fixture'})
            self.assertEqual(caught.exception.retryable, retryable)
            self.assertNotIn('secret-body', str(caught.exception))


if __name__ == '__main__':
    unittest.main(verbosity=2)
