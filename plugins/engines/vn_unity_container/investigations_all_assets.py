# SPDX-License-Identifier: GPL-3.0-only
"""Private English messages plus complete nonempty graphics catalogue closure."""
from collections import OrderedDict
from .investigations_metadata import load as load_metadata
from scriptneko.sdk import NativePackageContext
from .investigations_compact import InvestigationsCompactGraphics,CompactSnapshot
from .investigations_packed16_storage import InvestigationsExtendedBundle
from .investigations_message_bundle import InvestigationsMessageBundle,MessageSnapshot
from .letter_xml_archive import Snapshot as MessageArchiveSnapshot
from .somnium2_rgba_package import Binding
from .investigations_graphics_package import CATALOG,SETTINGS,PLAYER
from .investigations_rgba_image import fail
from .freeze import configuration

VARIANT='investigations-unity2022-english-text-all-graphics-catalog-v1'
EXE='GK12.exe'
METADATA='GK12_Data/il2cpp_data/Metadata/global-metadata.dat'


class InvestigationsAllAssets(InvestigationsCompactGraphics):
    codec_id='vn_unity_container:investigations-all-assets'
    expected_groups=78
    expected_files=83

    @classmethod
    def load_scope(cls):
        return load_metadata('investigations_all_assets_scope.json')

    def __init__(self,cancellation=None):
        self.cancellation=cancellation;scope=self.load_scope()
        self.groups=tuple(scope['groups']);self.readonly=tuple(sorted(scope['readonly'].items()))
        self.required=frozenset(n for group in self.groups for n in group['files'])|frozenset(n for n,_ in self.readonly)|{CATALOG}
        if (len(self.groups)!=self.expected_groups or len(self.required)!=self.expected_files
                or {n for n,_ in self.readonly}!={SETTINGS,PLAYER,EXE,METADATA}
                or any(g['kind']!='bundle' or g['files']!=[g['name']] or g.get('payload') not in (None,'gk1','gk2') for g in self.groups)):
            fail('config','Exact complete native text/graphics/runtime source group required')
        self.children=tuple(InvestigationsMessageBundle(g['payload'],cancellation) if g.get('payload')
                            else InvestigationsExtendedBundle(cancellation) for g in self.groups)
        self.catalog_names=tuple(g['name'].rsplit('/',1)[-1] for g in self.groups if g['name']!='GK12_Data/data.unity3d')
        self._catalog_cache=None;self._compact_cache=None;self._compact_records=OrderedDict()
        self._compact_schema=dict(self.children[0]._proof_schema)
        self._compact_schema[CompactSnapshot]=(15,('children','readonly','locales','records'))
        self._compact_schema[Binding]=(16,('group','key'))
        self._compact_schema[MessageArchiveSnapshot]=(17,('digest','inner_index'))
        self._compact_schema[MessageSnapshot]=(18,('bundle_index','legacy_index','game'))

    @staticmethod
    def validate_config(config):
        if dict(configuration(config))!={'variant':VARIANT}:fail('config','Select exact combined English dialogue/native graphics closure')

    def validate_context(self,config,*,context):
        self.validate_config(config)
        if type(context) is not NativePackageContext or context.source_locale!='en':
            fail('context','This exact native message corpus is English only')
