"""Offline paid transport boundaries, registered capability and SDK envelopes."""
from base64 import b64encode
from dataclasses import replace
from hashlib import sha256
from io import BytesIO
import json
from types import SimpleNamespace
import unittest
from unittest.mock import Mock,patch

from PIL import Image
import requests

from plugins.openai import image_editor
from scriptneko.sdk import EditableImage,ImageEditRequest,ImageEditCapability,ImageEditResponse,PluginError
from scriptneko.adapters.editable_images import verify_editable_image
from plugin_manager import PluginManager
import test_plugins as registry_fixture


def image(size=(64,32)):
    stream=BytesIO();Image.new('RGBA',size,'red').save(stream,'PNG');data=stream.getvalue()
    return EditableImage(data,'image/png',*size,sha256(data).hexdigest())


class ImageEditorPluginTests(unittest.TestCase):
    def request(self):
        return ImageEditRequest(image(),'Replace text with approved translation.','gpt-image-2.5-sunburst','a'*32,'b'*32,1)

    def response(self,rows=None,**extra):
        value=dict(data=rows if rows is not None else [dict(b64_json=b64encode(image().data).decode())],**extra)
        return SimpleNamespace(status_code=200,iter_content=lambda _:iter([json.dumps(value).encode()]),close=Mock())

    def test_registered_models_and_every_requested_size_respect_api_bounds(self):
        self.assertIsInstance(image_editor.image_edit_capability('gpt-image-2.5-sunburst'),ImageEditCapability)
        self.assertIsNone(image_editor.image_edit_capability('invented-image-model'))
        for dims in ((1,1),(64,32),(32,96),(4000,4000),(8192,1200),(1920,1080),(128,32)):
            value=image_editor._size(SimpleNamespace(width=dims[0],height=dims[1]))
            if value=='auto':continue
            width,height=map(int,value.split('x'))
            self.assertEqual(width%16,0);self.assertEqual(height%16,0)
            self.assertLessEqual(max(width,height),3840);self.assertTrue(655360<=width*height<=8294400)
            self.assertTrue(1/3<=width/height<=3)

    def test_one_multipart_request_png_and_reported_usage_no_hidden_retry(self):
        response=self.response(usage={'total_tokens':12})
        with patch.object(image_editor.requests,'post',return_value=response) as post:
            result=image_editor.edit_image(self.request(),dict(api_key='synthetic-private-key'))
        self.assertIsInstance(result,ImageEditResponse);self.assertEqual(result.tokens,12)
        verify_editable_image(result.image);post.assert_called_once();response.close.assert_called_once()
        _,kw=post.call_args;self.assertTrue(kw['stream']);self.assertEqual(kw['data']['n'],'1')
        self.assertEqual(kw['files']['image'][1],self.request().image.data)

    def test_invalid_remote_urls_multiple_outputs_and_bad_pixels_are_uncertain(self):
        for rows in ([dict(url='https://outside.invalid/image')],[dict(b64_json='broken')],
                     [dict(b64_json=b64encode(b'not a PNG').decode())],[{},{}]):
            response=self.response(rows)
            with patch.object(image_editor.requests,'post',return_value=response) as post:
                with self.assertRaises(PluginError) as error:image_editor.edit_image(self.request(),dict(api_key='synthetic-private-key'))
            self.assertTrue(error.exception.uncertain);self.assertNotIn('synthetic-private-key',str(error.exception));post.assert_called_once();response.close.assert_called_once()

    def test_network_failure_and_server_error_do_not_retry_or_expose_details(self):
        with patch.object(image_editor.requests,'post',side_effect=requests.ConnectionError('secret response detail')) as post:
            with self.assertRaises(PluginError) as error:image_editor.edit_image(self.request(),dict(api_key='synthetic-private-key'))
        post.assert_called_once();self.assertTrue(error.exception.uncertain);self.assertNotIn('secret response detail',str(error.exception))
        response=self.response();response.status_code=503
        with patch.object(image_editor.requests,'post',return_value=response):
            with self.assertRaises(PluginError) as error:image_editor.edit_image(self.request(),dict(api_key='synthetic-private-key'))
        self.assertTrue(error.exception.uncertain);response.close.assert_called_once()

    def test_streaming_wall_clock_deadline_closes_response_without_retry(self):
        response=self.response()
        with patch.object(image_editor.requests,'post',return_value=response) as post,patch.object(image_editor.time,'monotonic',side_effect=[0.,121.]):
            with self.assertRaises(PluginError) as error:image_editor.edit_image(self.request(),dict(api_key='synthetic-private-key'))
        self.assertTrue(error.exception.uncertain);post.assert_called_once();response.close.assert_called_once()

    def test_sdk_rejects_forged_identity_timeout_hash_and_prompt_before_network(self):
        for values in (dict(actor_id=True),dict(project_id='../other'),dict(timeout=float('nan')),dict(timeout=601),dict(prompt='a'*32001),dict(surface='arbitrary')):
            with self.assertRaises(ValueError):replace(self.request(),**values)
        with self.assertRaises(ValueError):replace(image(),sha256='a'*64)
        with self.assertRaises(ValueError):ImageEditResponse(image(),True)
        with patch.object(image_editor.requests,'post') as post:
            with self.assertRaises(PluginError):image_editor.edit_image(self.request(),dict(api_key=''))
        post.assert_not_called()


class ImageEditorRegistryTests(unittest.TestCase):
    setUp=registry_fixture.RegistryTests.setUp
    plugin=registry_fixture.RegistryTests.plugin

    def editor(self,min_sdk='2.8.0'):
        folder=self.plugin('fixture',capabilities=['image_edit'],min_sdk=min_sdk,
            settings={'image_model':dict(type='string',default='fake',required=True)})
        (folder/'plugin.py').write_text('''from scriptneko.sdk import ImageEditCapability,ImageEditResponse
def setup(ctx):
    ctx.register_image_editor(lambda request,settings:ImageEditResponse(request.image,1),
        capability=lambda model:ImageEditCapability(max_edge=64,input_token_bound=100,output_token_bound=100) if model=='fake' else None,
        validate_settings=lambda settings:None)
''',encoding='utf8')
        return PluginManager(self.root)

    def request(self):return ImageEditRequest(image(),'Replace text.','fake','a'*32,'b'*32,1)

    def test_image_only_plugin_is_discovered_without_translation_hardcoding(self):
        manager=self.editor();self.assertEqual(manager.providers(),[])
        self.assertEqual([item['id'] for item in manager.image_editors()],['fixture'])
        self.assertEqual(manager.edit_image('fixture',self.request()).tokens,1)

    def test_older_sdk_declaration_and_undeclared_models_fail_before_callback(self):
        manager=self.editor('2.7.0')
        with self.assertRaises(PluginError):manager.load('fixture')
        manager=self.editor();context=manager.load('fixture');context.image_editor=Mock()
        with self.assertRaises(PluginError):manager.edit_image('fixture',replace(self.request(),model='unknown'))
        context.image_editor.assert_not_called()

    def test_returned_output_must_respect_registered_envelope_and_decode(self):
        manager=self.editor();context=manager.load('fixture')
        context.image_editor=Mock(return_value=ImageEditResponse(image((128,128)),1))
        with self.assertRaises(PluginError) as error:manager.edit_image('fixture',self.request())
        self.assertEqual(error.exception.code,'response_invalid');self.assertTrue(error.exception.uncertain)
