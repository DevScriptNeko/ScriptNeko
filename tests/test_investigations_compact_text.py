# SPDX-License-Identifier: GPL-3.0-only
from unittest import TestCase
from struct import pack
import zlib
from scriptneko.sdk import FormatError
from plugins.vn_unity_container.investigations_compact import compress,MAGIC
from plugins.vn_unity_container.investigations_compact_text import InvestigationsCompactText,VARIANT
from tests.test_investigations_qualified_text import fixture


class CompactNativeMessages(TestCase):
    def test_both_layouts_noop_all_fields_growth_and_fresh_read(self):
        adapter=InvestigationsCompactText()
        for game in ('gk1','gk2'):
            raw=compress(fixture(game));config={'variant':VARIANT,'game':game};doc=adapter.parse(raw,config)
            self.assertIsNone(adapter.validate_config(config));self.assertEqual(adapter.render(doc,{},config),raw)
            targets={u.key:'Owned longer translated line' for u in doc.units};output=adapter.render(doc,targets,config)
            self.assertEqual([u.source for u in adapter.parse(output,config).units],list(targets.values()))

    def test_large_declared_native_message_is_rejected_before_expansion(self):
        raw=MAGIC+pack('<Q',9*1024**2)+b'\0'*32+zlib.compress(b'Owned bytes')
        with self.assertRaises(FormatError):InvestigationsCompactText().parse(raw,{'variant':VARIANT,'game':'gk1'})
