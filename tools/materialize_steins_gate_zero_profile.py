# SPDX-License-Identifier: GPL-3.0-only
"""Produce a local-only recipe from the explicitly supplied SG0 character table."""
from pathlib import Path
from hashlib import sha256
import json
from plugins.vn_mages_container.sg0_sprites import ARCHIVE_VARIANT,IMAGE_VARIANT,ZeroSpriteArchive,ZeroSpriteImage
from plugins.vn_mages_container.sg0_dds import ZeroDds,CONFIG
from plugins.vn_mages_container.dds_bc3_recompress import DdsBC3RecompressCodec
from plugins.vn_mages_container.archive import MpkArchiveCodec,VARIANT
from plugins.vn_mages_sc3.scenario import SPEAKER_VARIANT
from scriptneko.sdk import profile_from_dict
from plugin_manifest import validate_manifest

OWNER='profile_steins_gate_zero_local'
PINS={'manual':'5db6591ff4c572c17a03c9cd2e32c4c5bed9910b40a005b06d974d0208000055',
      'system':'7aee0993c1f9c0f55f2662493868654b4ee435ed70adefcc32a9e0e5051a0d37',
      'script':'d93e7d84934d719b498b853d2ade38d41867b576c883af058323251513a70e55',
      'bg':'5097e7078c95e91f01a89e67732b7e7dbbe8dff62a634bcc6334b447f0149591',
      'chara':'b7c59233719ad6bd480e1a976cab6505588637820e261f421bb153f52eee3fe8',
      'mask':'b2962b7b8520ec3e752ad1d7d7bc1a07363ee80dfb47a2cda3bdd23f1128980a'}
MAP_SHA='57e8cba261023e48d2d8fa7e943f73338569748ae93af06f271c44fbe9a9301f'
SPECIAL=['album_thum.dds','eff_lenzflare.dds','help.dds','data01.dds','exmenu2.dds','phone3.dds']


def recipe(raw):
    if type(raw) is not bytes or sha256(raw).hexdigest()!=MAP_SHA:
        raise ValueError('Expected the exact local SG0 character table')
    spec=dict(charset=raw.decode('utf-8-sig').rstrip('\r\n'),variant=SPEAKER_VARIANT,
              duplicate_policy='last-code-v1',pua_policy='opaque-native-code-v1')
    def ref(codec_id,config):
        return dict(codec_id=codec_id,version='1.0.0',config=config)
    def image(pattern,codec):
        return dict(pattern=pattern,kind='image',codec=codec)
    sources=[]
    special=ref(ZeroDds.codec_id,CONFIG)
    for name,pin in PINS.items():
        archive=ref(MpkArchiveCodec.codec_id,{'variant':VARIANT})
        if name=='script':
            rules=[dict(kind='dialogue',pattern='*.scx',codec=ref('vn_mages_sc3:sc3',spec))]
        elif name=='system':
            dds=ref(DdsBC3RecompressCodec.codec_id,{'variant':DdsBC3RecompressCodec.variant})
            rules=[dict(**image('*.dds',dds),excludes=SPECIAL),*(image(file,special) for file in SPECIAL)]
        elif name=='manual':
            rules=[image('*.dds',special)]
        elif name=='chara':
            archive=ref(ZeroSpriteArchive.codec_id,{'variant':ARCHIVE_VARIANT})
            rules=[image('*.png',ref(ZeroSpriteImage.codec_id,{'variant':IMAGE_VARIANT}))]
        else:
            rules=[image('*.png',ref('vn_mages_container:png',{'format':'png'}))]
        sources.append(dict(name='USRDIR/'+name+'.mpk',sha256=pin,archive=archive,rules=rules))
    head=dict(profile_id=OWNER+':steam-825630-en',name='STEINS;GATE 0 - English script and static artwork',
              engine='MAGES MPK 2.0 / SC3',edition='Windows Steam App 825630 / build 12814074',version='1.0.0',vndb_id='v17102')
    description=('Local SG0 character table. English literal runs and explicit name prefixes. '
                 'Static PNG, paired sprite layouts and native DDS levels. DXT1 and mipmapped DXT5 edits require original block colors. '
                 'Edit each mip individually. No font generation, movie or runtime certification. Keep this generated recipe private.')
    profile=dict(**head,description=description,sources=sources,source_locales=['en'])
    profile_from_dict(profile)
    manifest=dict(id=OWNER,name=head['name'],version=head['version'],api_version=2,min_sdk='2.25.0',enabled_by_default=False,
                  capabilities=['game_profiles'],description=description,game_profiles_file='profiles.json',
                  game_profiles=[head['profile_id']],game_profile_catalog='profile-catalog.json')
    validate_manifest(manifest)
    return {'plugin.json':manifest,'profiles.json':dict(schema_version=1,profiles=[profile]),
            'profile-catalog.json':dict(schema_version=1,profiles=[dict(**head,platform='windows',distribution='steam')])}


def materialize(target,raw):
    documents=recipe(raw)
    from tempfile import TemporaryDirectory
    from scriptneko.game_assets.catalog import read_profile_catalog
    from scriptneko.game_assets.profile_bundle import read_profile_bundle
    from scriptneko.game_library.paths import validated_local_root
    from tools.package_game_plugins import _publish_stage, new_profile_destination
    root=validated_local_root(target)
    folder = new_profile_destination(root, OWNER)
    with TemporaryDirectory(dir=root,prefix='.sg0-local-') as tmp:
        stage=Path(tmp)/'profile'
        stage.mkdir(mode=0o700)
        for name,row in documents.items():
            with (stage/name).open('x',encoding='utf8') as out:
                json.dump(row,out,indent=2,ensure_ascii=False)
        manifest=documents['plugin.json']
        profile,=documents['profiles.json']['profiles']
        header,=documents['profile-catalog.json']['profiles']
        if read_profile_bundle(stage,manifest)!=(profile_from_dict(profile),):
            raise ValueError('Local SG0 profile failed verification')
        if read_profile_catalog({'path':stage,'manifest':manifest})!={profile['profile_id']:header}:
            raise ValueError('Local SG0 catalog failed verification')
        _publish_stage(stage,folder)
    return folder


if __name__=='__main__':
    import argparse
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--charset',required=True,type=Path)
    parser.add_argument('--plugins',required=True,type=Path)
    args=parser.parse_args()
    with args.charset.open('rb') as f:
        print(materialize(args.plugins,f.read(65537)))

