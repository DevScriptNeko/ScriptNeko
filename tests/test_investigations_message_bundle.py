# SPDX-License-Identifier: GPL-3.0-only
from io import BytesIO
from unittest import TestCase
from plugins.vn_unity_container.investigations_message_bundle import InvestigationsMessageBundle
from plugins.vn_unity_container.investigations_qualified_text import InvestigationsQualifiedText,VARIANT
from plugins.vn_unity_container.investigations_rgba_image import UNITY
from scriptneko.sdk import GameAssetError
from tests.test_investigations_qualified_text import fixture
from tests.test_rewrite_unity_serialized import fixture as serialized
from tests.test_rewrite_unityfs import fixture as bundle


class NativeMessageBundle(TestCase):
    def test_both_native_layouts_noop_edit_fresh_and_prefix_mutation_rejection(self):
        for game in ('gk1','gk2'):
            raw=fixture(game);cab,_,_=serialized([(9,49,raw),(7,1,b'Owned opaque object')],version=22,unity_version=UNITY)
            original=bundle([('CAB-owned',cab)],format_version=8,engine=UNITY,metadata_method=3,
                block_method=3,extra_flags=0x200,node_flags={0:4})
            leaf=InvestigationsMessageBundle(game);config={'variant':leaf.variant};source=BytesIO(original);index=leaf.inspect(source,config)
            member,=index.members;output=BytesIO();leaf.rebuild(source,index,{},output,config)
            self.assertEqual(output.getvalue(),original)
            adapter=InvestigationsQualifiedText();cfg={'variant':VARIANT,'game':game};doc=adapter.parse(raw,cfg)
            targets={u.key:'Owned longer translation' for u in doc.units};edited=adapter.render(doc,targets,cfg)
            output=BytesIO();leaf.rebuild(source,index,{member.key:BytesIO(edited)},output,config)
            fresh=leaf.inspect(output,config);readback=BytesIO();leaf.read_member(output,fresh,fresh.members[0].key,readback,config)
            self.assertEqual([u.source for u in adapter.parse(readback.getvalue(),cfg).units],list(targets.values()))
            malicious=bytearray(edited);malicious[4]^=1;rejected=BytesIO()
            with self.assertRaises(GameAssetError):leaf.rebuild(source,index,{member.key:BytesIO(bytes(malicious))},rejected,config)
            self.assertEqual(rejected.getvalue(),b'')
