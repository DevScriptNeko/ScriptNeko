# SPDX-License-Identifier: GPL-3.0-only
"""Install the disabled, optional Narcissu final-picture recipe into a local plugin root."""
from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from plugin_manifest import read_manifest, validate_manifest
from scriptneko.game_assets.catalog import read_profile_catalog
from scriptneko.game_assets.profile_bundle import read_profile_bundle
from scriptneko.game_library.paths import validated_local_root
from scriptneko.plugin_layout import plugin_directory
from scriptneko.sdk import profile_from_dict
from tools.package_game_plugins import _publish_stage, new_profile_destination


ROOT=Path(__file__).resolve().parents[1]
PARENT='profile_narcissu_voices_en:windows-steam-native-onnanoko-v2'
PARENT_PIN='fc3b0c9b0917f89899cd8ee4a9b48f519149e7ff7fc41e60223d323691bed2d9'
PROFILE=('profile_narcissu_prepared_mpeg:steam-en-named-final-mpeg-i-compact','1.1.0')
OWNER=PROFILE[0].partition(':')[0]
MOVIE='nar01.mpg'
MOVIE_PIN='8b3a465d65aefddea8648d824a6880e56ddac1f7eb7a2d7c18789c8e6db65453'


def recipe():
    descriptor = plugin_directory(ROOT / 'plugins', PARENT.partition(':')[0]) / 'profiles.json'
    # The original pin covers the two published revisions through 1.1.0.
    # Never adopt later recipes, even when they share the same source bundle.
    data = read_manifest(descriptor)
    if not isinstance(data, dict) or not isinstance(data.get('profiles'), list):
        raise ValueError('Missing authored-voice English profiles')
    data['profiles'] = data['profiles'][:2]
    raw = (json.dumps(data, ensure_ascii=False, indent=2) + '\n').encode('utf-8')
    if sha256(raw).hexdigest()!=PARENT_PIN:
        raise ValueError('The exact authored-voice English profile changed')
    candidate,=[row for row in data['profiles']
                if (row['profile_id'],row['version'])==(PARENT,'1.1.0')]
    candidate.update(profile_id=PROFILE[0],version=PROFILE[1],name='Narcissu Steam — final MPEG picture',
                     description='Independent profile for the approved video-only picture donor and authored English voice roles.')
    candidate['sources'].append(dict(name=MOVIE,sha256=MOVIE_PIN,
        archive=dict(codec_id='resource_loose_raster:single-file',version='1.0.0',config={'member_name':MOVIE}),
        rules=[dict(pattern=MOVIE,kind='passthrough')]))
    profile_from_dict(candidate)
    return candidate


def materialize(plugins):
    root=validated_local_root(plugins)
    destination = new_profile_destination(root, OWNER)
    data=recipe()
    label={key:data[key] for key in ('profile_id','version','name','engine','edition')}
    label.update(platform='windows',distribution='steam')
    manifest=dict(id=OWNER,name=data['name'],version=PROFILE[1],api_version=2,min_sdk='2.26.1',
        enabled_by_default=False,capabilities=['game_profiles'],game_profiles=[PROFILE[0]],
        game_profiles_file='profiles.json',game_profile_catalog='profile-catalog.json')
    with TemporaryDirectory(dir=root,prefix='.narcissu-prepared-') as folder:
        temporary=Path(folder)/'candidate'
        temporary.mkdir()
        for name,value in (('plugin.json',manifest),('profiles.json',dict(schema_version=1,profiles=[data])),
                           ('profile-catalog.json',dict(schema_version=1,profiles=[label]))):
            (temporary/name).write_text(json.dumps(value,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
        validate_manifest(manifest)
        if read_profile_bundle(temporary,manifest)!=(profile_from_dict(data),):
            raise ValueError('The generated recipe differs from the pinned source')
        if read_profile_catalog({'path':temporary,'manifest':manifest})!={PROFILE[0]:label}:
            raise ValueError('The generated catalogue differs from its optional profile')
        _publish_stage(temporary,destination)
    return destination


if __name__=='__main__':
    parser=ArgumentParser(description=__doc__)
    parser.add_argument('--plugins',type=Path,required=True)
    args=parser.parse_args()
    print(materialize(args.plugins))
