"""Real official MCP serialization of host-owned images; no public server."""
from base64 import b64decode
from io import BytesIO
import unittest

from PIL import Image
from scriptneko.adapters.provider_images import prepare_provider_image
from scriptneko.domain.mcp_image import McpImageResult
import test_mcp_transport as fixture


@unittest.skipUnless(fixture.SDK_AVAILABLE,'Optional MCP SDK is unavailable')
class GraphicsMcpImageTransportTests(unittest.TestCase):
    setUp=fixture.McpTransportTests.setUp
    tearDown=fixture.McpTransportTests.tearDown
    post=fixture.McpTransportTests.post

    def set_image(self):
        stream=BytesIO();Image.new('RGB',(32,24),'purple').save(stream,format='PNG')
        image=prepare_provider_image(stream.getvalue())
        self.reads.result=McpImageResult(dict(project_id='a'*32,version_id='b'*32,resized_preview=True),image)
        return image

    def test_modern_and_legacy_emit_native_image_content_without_text_base64(self):
        image=self.set_image()
        for version in (fixture.MODERN,fixture.LEGACY):
            with self.subTest(version=version):
                result=self.post('tools/call',{'query':'image'},version=version).json['result']
                self.assertFalse(result['isError'])
                self.assertEqual([item['type'] for item in result['content']],['text','image'])
                self.assertEqual(b64decode(result['content'][1]['data']),image.data)
                self.assertEqual(result['content'][1]['mimeType'],'image/jpeg')
                self.assertNotIn('data',result['structuredContent'])

    def test_image_is_not_disclosed_after_token_revocation_during_read(self):
        self.set_image();self.reads.during_read=lambda:setattr(self.oauth,'principal',None)
        response=self.post('tools/call',{'query':'image'})
        self.assertEqual(response.status_code,200)
        self.assertEqual(len(self.reads.calls),1)
        result=response.json['result']
        self.assertTrue(result['isError']);self.assertFalse(any(item['type']=='image' for item in result['content']))
