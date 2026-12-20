"""Deployment data boundaries exercised without touching an installed workspace."""
import json
import os
from pathlib import Path
import tempfile
import unittest
from scriptneko import create_app
from scriptneko.bootstrap.locking import DataDirectoryLock
from scriptneko.bootstrap.settings import validate_config
from scriptneko.services.appearance_presets import available_presets, customization_for
from scriptneko.services.projects import ProjectError

class ServerDataBoundaryTests(unittest.TestCase):
    def test_private_data_cannot_be_initialized_under_a_public_resource_root(self):
        with tempfile.TemporaryDirectory() as tmp:
            base=Path(tmp);public=base/'themes';data=public/'private'
            with self.assertRaisesRegex(ValueError,'publicly served'):
                create_app(data,appearance_root=public,testing=True,environ={})
            self.assertFalse(data.exists())

    @unittest.skipIf(os.name=='nt','POSIX permission bits require Linux')
    def test_new_data_directory_is_owner_only_even_with_permissive_umask(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)/'new-data';previous=os.umask(0)
            try:
                lease=DataDirectoryLock(root).acquire()
                try:self.assertEqual(root.stat().st_mode & 0o777,0o700)
                finally:lease.close()
            finally:os.umask(previous)

    def test_database_and_config_are_not_http_downloads_with_or_without_a_session(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);app=create_app(root,testing=True,environ={});runtime=app.extensions['scriptneko']
            try:
                private=b'SCRIPTNEKO_PRIVATE_SENTINEL';(root/'private-sentinel.db').write_bytes(private)
                client=app.test_client()
                for path in ['/translator.db','/data/translator.db','/config.json','/backups/translator.db','/static/translator.db','/static/../translator.db','/static/%2e%2e/translator.db','/appearance/neko/translator.db','/private-sentinel.db']:
                    response=client.get(path);self.assertNotEqual(response.status_code,200,path);self.assertNotIn(private,response.data);self.assertNotIn(b'SQLite format 3',response.data)
                token=runtime.installation_setup.arm();client.get('/setup')
                with client.session_transaction() as session:nonce=session['csrf_token']
                created=client.post('/api/v1/setup',json=dict(username='owner',password='synthetic-private-owner-passphrase',confirm_password='synthetic-private-owner-passphrase',language='en',color_preset='sakura',theme_mode='dark'),headers={'X-ScriptNeko-Setup':token,'X-CSRF-Token':nonce})
                self.assertEqual(created.status_code,200)
                for path in ['/translator.db','/data/translator.db','/static/translator.db','/static/%2e%2e/translator.db','/appearance/neko/translator.db','/private-sentinel.db']:
                    response=client.get(path);self.assertNotEqual(response.status_code,200,path);self.assertNotIn(private,response.data)
            finally:runtime.close()

    def test_explicit_server_hosts_reject_untrusted_host_headers(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);(root/'config.json').write_text(json.dumps({'TRUSTED_HOSTS':['workspace.example','localhost']}),encoding='utf8')
            app=create_app(root,testing=True,environ={})
            try:
                app.config['SCRIPTNEKO_PROFILE']='team'
                client=app.test_client();self.assertEqual(client.get('/healthz',base_url='https://attacker.example').status_code,400)
                self.assertEqual(client.get('/login',base_url='https://workspace.example').status_code,200)
            finally:app.extensions['scriptneko'].close()

    def test_host_configuration_rejects_schemes_wildcards_and_controls(self):
        for hosts in [[],['*'],['https://workspace.example'],['good.example\nbad'],42]:
            with self.assertRaisesRegex(ValueError,'TRUSTED_HOSTS'):validate_config({'TRUSTED_HOSTS':hosts})
        validate_config({'TRUSTED_HOSTS':['workspace.example','.private.example','localhost']})

class PaletteContractTests(unittest.TestCase):
    def test_six_distinct_light_dark_presets_preserve_uploaded_art(self):
        presets=available_presets();self.assertEqual(len(presets),6);self.assertEqual(len({row['id'] for row in presets}),6)
        seen=set()
        for row in presets:
            current={'palettes':{'light':{},'dark':{}},'images':{'sidebar':'a'*64,'topbar':None}}
            value=customization_for(row['id'],current);self.assertEqual(value['images'],current['images']);self.assertNotEqual(value['palettes']['light'],value['palettes']['dark']);self.assertEqual(len(value['palettes']['dark']),7)
            seen.add(value['palettes']['dark']['primary']);value['palettes']['dark']['primary']='#000000';self.assertNotEqual(customization_for(row['id'])['palettes']['dark']['primary'],'#000000')
        self.assertEqual(len(seen),6)
        with self.assertRaises(ProjectError):customization_for('untrusted-css')