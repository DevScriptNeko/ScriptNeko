"""Explicit clears remain canonical while opaque native fields stay protected."""
from hashlib import sha256
from io import BytesIO
import pytest
from scriptneko.sdk import GameAssetError, NativePackageContext, SingleFileArchiveCodec, profile_from_dict
from scriptneko.game_assets import GameAssetRegistry
from scriptneko.formats import FormatRegistry
from scriptneko.game_assets.workspace import create_workspace, export_workspace
from plugins.vn_kirikiri.seabed_textasset import SeaBedKagTextAsset, VARIANT as OLD
from plugins.vn_kirikiri.seabed_titles import SeaBedEnglishTitles, VARIANT as NEW
from tests.test_seabed_titles import native, owned_text


@pytest.mark.parametrize('fmt,variant',[(SeaBedKagTextAsset,OLD),(SeaBedEnglishTitles,NEW)])
def test_explicit_story_clear_preserves_native_prefix_and_rejects_hidden_changes(tmp_path,fmt,variant):
    codec=fmt();cfg={'variant':variant};raw=native(owned_text())
    doc=codec.parse(raw,cfg);key=next(unit.key for unit in doc.units if unit.source=='Owned story.')
    changed=codec.render(doc,{key:''},cfg)
    assets,formats=GameAssetRegistry(),FormatRegistry()
    assets.register_archive_codec(SingleFileArchiveCodec('owned:loose-seabed',version='1.0.0'))
    formats.register(codec)
    profile=profile_from_dict({'profile_id':'owned:seabed-clear','version':'1.0.0','name':'Owned','engine':'Owned','edition':'Owned','sources':[
        {'name':'owned.textasset','sha256':sha256(raw).hexdigest(),'archive':{'codec_id':'owned:loose-seabed','version':'1.0.0','config':{'member_name':'owned.textasset'}},
         'rules':[{'pattern':'owned.textasset','kind':'dialogue','codec':{'codec_id':codec.format_id,'version':'1.0.0','config':cfg}}]}]})
    work=create_workspace({'owned.textasset':BytesIO(raw)},profile,tmp_path/'work',assets,formats,context=NativePackageContext('en','pl'),reserve_bytes=0)
    path=work.manifest['assets'][0]['document_path']
    for label,allow,payload,accepted in (('clear',True,changed,True),('unauthorized',False,changed,False),('tampered',True,changed.replace(b'Owned',b'Other',1),False)):
        kwargs={'document_replacements':{path:payload},'reserve_bytes':0}
        if allow:kwargs['empty_unit_keys']={path:[key]}
        if accepted:
            out=export_workspace(work.root,tmp_path/label,assets,formats,**kwargs)
            assert (out.root/'owned.textasset').read_bytes()==changed
        else:
            with pytest.raises(GameAssetError):export_workspace(work.root,tmp_path/label,assets,formats,**kwargs)
            assert not (tmp_path/label).exists()
