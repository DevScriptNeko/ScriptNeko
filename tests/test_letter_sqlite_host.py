"""Owned synthetic full host flow with standard single-file transport."""
from pathlib import Path
from io import BytesIO
from hashlib import sha256
from tempfile import TemporaryDirectory
from dataclasses import replace
import sys,json,sqlite3,unittest
root=Path(__file__).resolve().parents[1];sys.path[:0]=[str(root/'src'),str(root)]
from plugins.vn_letter_sqlite import format as m
from scriptneko.sdk import NativePackageContext
from scriptneko.game_assets import GameAssetRegistry
from scriptneko.formats import FormatRegistry
from scriptneko.game_assets.single_file import SingleFileArchiveCodec
from scriptneko.game_assets.workspace import create_workspace,export_workspace
from scriptneko.game_assets.profile_bundle import read_profile_bundle
from scriptneko.game_patches.delta import encode,decode
class Host(unittest.TestCase):
 def test_roundtrip_and_untouched_columns(self):
  db=sqlite3.connect(':memory:');db.execute(m.DDL['ui']);db.executemany('INSERT INTO localized_texts VALUES (?,?,?,?,?)',[('first','First','one','two','three'),('second','Second','four','five','six')]);db.commit();raw=db.serialize();before=db.execute('SELECT rowid,* FROM localized_texts ORDER BY TOKEN').fetchall();db.close()
  codec=SingleFileArchiveCodec('owned:loose');fmt=m.LetterSQLiteFormat();assets,formats=GameAssetRegistry(),FormatRegistry();assets.register_archive_codec(codec);formats.register(fmt);cfg={'variant':m.VARIANT,'dataset':'ui','column':'en'}
  manifest={'id':'owned','name':'Owned','version':'1.0.0','api_version':2,'min_sdk':'2.20.0','enabled_by_default':False,'capabilities':['game_profiles'],'game_profiles':['owned:test'],'game_profiles_file':'profiles.json'}
  source={'name':'owned/a.sq','sha256':sha256(raw).hexdigest(),'archive':{'codec_id':codec.codec_id,'version':codec.version,'config':{'member_name':'a.sq'}},'rules':[{'pattern':'a.sq','kind':'dialogue','codec':{'codec_id':fmt.format_id,'version':fmt.version,'config':cfg}}]};bundle={'schema_version':1,'profiles':[{'profile_id':'owned:test','version':'1.0.0','name':'Owned','engine':'Owned','edition':'Owned','sources':[source]}]}
  with TemporaryDirectory(prefix='letter-synthetic-') as tmp:
   t=Path(tmp);p=t/'profile';p.mkdir();(p/'profiles.json').write_text(json.dumps(bundle));profile=read_profile_bundle(p,manifest)[0];ctx=NativePackageContext('en','pl')
   w=create_workspace({'owned/a.sq':BytesIO(raw)},profile,t/'work',assets,formats,context=ctx,import_kinds=['dialogue'],reserve_bytes=0);item=w.manifest['assets'][0];d=fmt.parse((w.root/item['document_path']).read_bytes(),cfg);self.assertEqual(len(d.units),2)
   no=export_workspace(w.root,t/'noop',assets,formats,reserve_bytes=0);self.assertEqual((no.root/'owned/a.sq').read_bytes(),raw)
   edit=fmt.render(d,{d.units[0].key:'Changed'},cfg);out=export_workspace(w.root,t/'out',assets,formats,document_replacements={item['document_path']:edit},reserve_bytes=0);built=(out.root/'owned/a.sq').read_bytes();db=sqlite3.connect(':memory:');db.deserialize(built);after=db.execute('SELECT rowid,* FROM localized_texts ORDER BY TOKEN').fetchall();db.close();self.assertEqual(after,[tuple('Changed' if j==2 and i==0 else v for j,v in enumerate(row)) for i,row in enumerate(before)])
   new=replace(profile,sources=(replace(profile.sources[0],sha256=sha256(built).hexdigest()),));fresh=create_workspace({'owned/a.sq':BytesIO(built)},new,t/'fresh',assets,formats,context=ctx,import_kinds=['dialogue'],reserve_bytes=0);d2=fmt.parse((fresh.root/fresh.manifest['assets'][0]['document_path']).read_bytes(),cfg);self.assertEqual(d2.units[0].source,'Changed')
   patch,recovered=BytesIO(),BytesIO();encode(BytesIO(raw),BytesIO(built),patch,original_size=len(raw),output_size=len(built));decode(BytesIO(raw),BytesIO(patch.getvalue()),recovered,original_size=len(raw),output_size=len(built));self.assertEqual(recovered.getvalue(),built)
if __name__=='__main__':unittest.main()
