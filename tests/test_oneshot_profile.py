"""Verify the restricted OneShot profile without opening game resources."""
import json
import os
from pathlib import Path
import unittest
from tests.profile_paths import plugin_path
from scriptneko.sdk import GamePackage,GameSource,profile_from_dict

ROOT=Path(__file__).resolve().parents[1]
PROFILE=Path(os.environ.get('SN_ONESHOT_PROFILE',plugin_path(ROOT / 'plugins', 'profile_oneshot_english_safe')))

class OneShotProfileTest(unittest.TestCase):
    def test_catalog_matches_plugin_and_exact_profile_is_combined(self):
        info=json.loads((PROFILE/'plugin.json').read_text(encoding='utf8'))
        catalog=json.loads((PROFILE/'profile-catalog.json').read_text(encoding='utf8'))
        profiles=json.loads((PROFILE/'profiles.json').read_text(encoding='utf8'))['profiles']
        by_id={item['profile_id']: item for item in profiles}
        raw=by_id['profile_oneshot_english_safe:windows-420530-en-slot-v1']
        current=by_id['profile_oneshot_english_safe:windows-420530-en-slot-v2']
        p=profile_from_dict(raw)
        successor=profile_from_dict(current)
        self.assertFalse(info['enabled_by_default'])
        self.assertEqual(len(by_id),len(profiles))
        self.assertEqual(info['game_profiles'],list(by_id))
        self.assertEqual([(h['profile_id'],h['version']) for h in catalog['profiles']],
                         [(item['profile_id'],item['version']) for item in profiles])
        self.assertEqual((p.version,successor.version),('1.0.0','1.1.0'))
        self.assertEqual(info['version'],max((item['version'] for item in profiles),
                                             key=lambda v: tuple(map(int,v.split('.')))))
        old_catalog=next(h for h in catalog['profiles'] if h['profile_id']==p.profile_id)
        self.assertEqual(old_catalog['superseded_for_detection_by'],{
            'profile_id':successor.profile_id,'version':successor.version,
        })
        self.assertEqual(raw['sources'][1:],current['sources'][1:])
        self.assertEqual(raw['sources'][0]['files'],current['sources'][0]['files'])
        groups=[s for s in p.sources if type(s) is GamePackage]
        images=[s for s in p.sources if type(s) is GameSource]
        self.assertEqual((len(groups),len(images)),(1,1161))
        self.assertEqual(len(groups[0].files),489)
        self.assertIn('Data/xScripts.rxdata',{x.name for x in groups[0].files})
        self.assertEqual(len(raw['sources'][0]['package']['config']['data_files']),279)
        self.assertEqual(len(raw['sources'][0]['package']['config']['face_files']),205)
        self.assertEqual({Path(s.name).suffix.lower() for s in images},{'.png','.bmp'})
        names=[s.name.casefold() for s in p.sources]
        self.assertEqual(len(names),len(set(names)))
        self.assertEqual(raw['source_locales'],['en'])
        self.assertIn('read-only',raw['description'].lower())
        self.assertIn('english po slot',raw['description'].lower())

if __name__=='__main__':unittest.main()
