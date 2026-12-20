"""Owned SDK integration for target-bearing native English projections."""
from contextlib import ExitStack
from hashlib import sha256
from io import BytesIO
import pytest
from test_oneshot_complete_package import native,CONFIG,CONTEXT
from plugins.vn_oneshot_po import complete_package as package,complete_text as text
from plugins.vn_oneshot_po.plugin import setup
from scriptneko.sdk import PluginContext,profile_from_dict,RasterImageCodec,GameAssetError
from scriptneko.game_assets import GameAssetRegistry
from scriptneko.formats import FormatRegistry
from scriptneko.game_assets.workspace import create_workspace,export_workspace


def test_complete_native_host_targets_and_canonical_metadata_guard(native,tmp_path):
    ctx=PluginContext('vn_oneshot_po');setup(ctx);assets=GameAssetRegistry();formats=FormatRegistry()
    for codec in ctx.package_codecs.values():assets.register_package_codec(codec)
    for codec in ctx.formats.values():formats.register(codec)
    assets.register_image_codec(RasterImageCodec('resource_loose_raster:raster'))
    spec={'profile_id':'owned:oneshot-native','version':'1.0.0','name':'Owned','engine':'Owned native fixture','edition':'Owned','source_locales':['en'],'sources':[{
      'name':'Languages/es.po','package':{'codec_id':package.CID,'version':'1.0.0','config':CONFIG},
      'files':[{'name':name,'sha256':sha256(raw).hexdigest()} for name,raw in native.items()],
      'rules':[{'pattern':package.MEMBER,'kind':'dialogue','codec':{'codec_id':text.ID,'version':'1.0.0','config':text.CONFIG}},{'pattern':'Graphics/Faces/*.png','kind':'image','codec':{'codec_id':'resource_loose_raster:raster','version':'1.0.0','config':{'format':'png'}}}]}]}
    imported=create_workspace({n:BytesIO(v) for n,v in native.items()},profile_from_dict(spec),tmp_path/'workspace',assets,formats,context=CONTEXT,reserve_bytes=0)
    item=next(a for a in imported.manifest['assets'] if a['kind']=='dialogue');path=item['document_path'];raw=(imported.root/path).read_bytes();doc=formats.parse(text.ID,raw,text.CONFIG)
    rendered=formats.render(doc,{u.key:'Verified '+u.source for u in doc.units},text.CONFIG)
    output=export_workspace(imported.root,tmp_path/'changed',assets,formats,document_replacements={path:rendered},reserve_bytes=0)
    assert (output.root/'Languages/en.po').read_bytes().startswith(native['Languages/en.po'])
    for name,value in native.items():
        if name!='Languages/en.po':assert (output.root/name).read_bytes()==value
    import json
    value=json.loads(raw);value['rows'][0][4][1]=None
    with pytest.raises(GameAssetError):
        export_workspace(imported.root,tmp_path/'forged',assets,formats,document_replacements={path:text.encode(value['rows'])},reserve_bytes=0)
