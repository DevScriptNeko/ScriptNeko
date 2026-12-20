"""Persisted JSON request fields hydrate without aliases or loss of budgets."""
from copy import deepcopy
from dataclasses import fields, replace
from hashlib import sha256
from io import BytesIO
import json
import unittest

from PIL import Image
from scriptneko.adapters.provider_request_records import request_from_record, request_to_record
from scriptneko.sdk import PluginError, ProviderImage, TranslationRequest


def image():
    output = BytesIO()
    Image.new('RGB', (8, 6), '#ab34ff').save(output, format='PNG')
    raw = output.getvalue()
    return ProviderImage(raw, 'image/png', 8, 6, sha256(raw).hexdigest())


def request(**changes):
    return replace(TranslationRequest('Technical contract\nProject instructions', '1::NEUTRAL_CONTEXT::Hello::there',
                   'a' * 32, 'nested/dialogue.json', 'b' * 32, timeout=123.5,
                   source_locale='ja', target_locale='pl', actor_id=7, max_output_tokens=2048), **changes)


class RequestRecordTests(unittest.TestCase):
    def reject(self, record):
        with self.assertRaises(PluginError) as caught:
            request_from_record(record)
        self.assertEqual(caught.exception.code, 'input')

    def test_textual_request_preserves_every_field_through_actual_json(self):
        before = request()
        record = json.loads(json.dumps(request_to_record(before)))
        self.assertEqual(record['images'], [])
        after = request_from_record(record)
        self.assertEqual(after, before)
        self.assertIs(type(after.images), tuple)
        self.assertEqual(set(record), {field.name for field in fields(TranslationRequest)})
        self.assertEqual(list(record), [field.name for field in fields(TranslationRequest)])

    def test_image_request_and_retry_keep_verified_bytes_and_output_budget(self):
        before = request(images=(image(),))
        record = json.loads(json.dumps(request_to_record(before)))
        frozen = deepcopy(record)
        after = request_from_record(record)
        retry = replace(after, attempt=after.attempt + 1, actor_id=9)
        self.assertEqual(after, before)
        self.assertEqual(replace(retry, attempt=before.attempt, actor_id=before.actor_id), before)
        self.assertEqual(retry.images[0].data, before.images[0].data)
        self.assertIs(type(retry.images[0]), ProviderImage)
        self.assertEqual(retry.max_output_tokens, 2048)
        self.assertEqual(record, frozen)

    def test_unknown_missing_or_noncanonical_fields_fail_closed(self):
        base = request_to_record(request())
        self.reject(base | {'project': 'old-folder-alias'})
        self.reject({key: value for key, value in base.items() if key != 'images'})
        for change in ({'images': ()}, {'timeout': True}, {'timeout': float('nan')}, {'timeout': 10**1000},
                       {'attempt': -1}, {'attempt': False}, {'actor_id': True}, {'actor_id': 2**63},
                       {'max_output_tokens': 0}, {'system': 4}, {'user': '\ud800'},
                       {'source_locale': 'JA'}, {'target_locale': ' pl'}, {'project_id': 'folder'}, {'batch_id': 'id'},
                       {'file_key': '../other.cst'}, {'file_key': '/absolute.cst'}, {'file_key': 'C:/absolute.cst'},
                       {'file_key': 'folder\\file.cst'}, {'file_key': 'NUL.json'}):
            with self.subTest(change=next(iter(change))):
                self.reject(base | change)

    def test_malformed_image_fields_and_noncanonical_base64_fail_closed(self):
        base = request_to_record(request(images=(image(),)))
        self.reject(base | {'max_output_tokens': None})
        self.reject(base | {'images': base['images'] * 11})
        for change in ({'url': 'https://example.invalid/image.png'}, {'data': b'not-json'}, {'data': 'data:image/png;base64,AAAA'},
                       {'data': '????'}, {'data': base['images'][0]['data'] + '='}, {'data': 'A' * 180000},
                       {'sha256': '0' * 64}, {'width': 9}, {'width': 1025}, {'mime': 'image/gif'}):
            bad = deepcopy(base)
            bad['images'][0].update(change)
            with self.subTest(change=next(iter(change))):
                self.reject(bad)

    def test_hash_matching_nonimage_payload_is_not_a_verified_provider_input(self):
        import base64
        base = request_to_record(request(images=(image(),)))
        raw = b'fake PNG header and text'
        base['images'][0].update(data=base64.b64encode(raw).decode('ascii'), sha256=sha256(raw).hexdigest())
        self.reject(base)
