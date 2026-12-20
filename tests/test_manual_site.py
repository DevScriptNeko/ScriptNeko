"""Manual site data boundaries, rendering and reproducibility on synthetic sources."""
from pathlib import Path
import importlib.util
import json
import io
import hashlib
import zipfile
import shutil
import tempfile
import unittest
from unittest.mock import patch
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'tools'))
import build_manual_site as site


try:
    import mistune
    DOCS_RENDERER_AVAILABLE=mistune.__version__==site.MISTUNE_VERSION
except ImportError:
    DOCS_RENDERER_AVAILABLE=False


@unittest.skipUnless(DOCS_RENDERER_AVAILABLE,'Docs-only renderer unavailable; use tools/manual-site/requirements.txt in the separate docs build environment')
class ManualSiteTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name);self.manual=self.root/'docs/en';self.manual.mkdir(parents=True)
        (self.root/'src').mkdir()
        self.home=self.manual/'README.md';self.guide=self.manual/'guide.md'
        self.home.write_text('# Test handbook\n\n[Guide](guide.md#hello)\n',encoding='utf8')
        self.guide.write_text('# Guide\n\n## Hello\n\nText with **bold** and `code`.\n\n| A | B |\n| --- | --- |\n| One | Two |\n\n1. Outer\n   - Nested\n\n```html\n<script>inert()</script>\n```\n',encoding='utf8')
        nav={'version':1,'language':'en','title':'Test manual','home':'README.md','sections':[{'title':'Start','pages':[{'title':'Guide','path':'guide.md'}]}]}
        (self.manual/'navigation.json').write_text(json.dumps(nav),encoding='utf8')
        (self.root/'LICENSE').write_text('Synthetic GPL-3.0-only license fixture',encoding='utf8')
        manifest={'files':['source-manifest.json','LICENSE'],'trees':{'docs/en':['.md','.json'],'src':['.html','.py','.js']}}
        (self.root/'source-manifest.json').write_text(json.dumps(manifest),encoding='utf8')

    def build(self):return site.ManualSite(self.root).build()

    def user_profile(self):
        navigation=json.loads((self.manual/'navigation.json').read_text())
        (self.manual/'navigation.user.json').write_text(json.dumps(navigation),encoding='utf8')
        manifest_path=self.root/'source-manifest.json';manifest=json.loads(manifest_path.read_text())
        for name in site.USER_DOWNLOADS:
            path=self.root/name;path.parent.mkdir(parents=True,exist_ok=True)
            if not path.exists():path.write_bytes(('Exact notice or deployment fixture: '+name+'\n').encode())
            if name not in manifest['files']:manifest['files'].append(name)
        manifest_path.write_text(json.dumps(manifest),encoding='utf8')

    def test_user_profile_contains_only_selected_guides_assets_and_exact_downloads(self):
        self.user_profile()
        (self.manual/'developer.md').write_text('# Private developer guide\nUNSELECTED_DEVELOPER_MARKER',encoding='utf8')
        files,manifest=site.ManualSite(self.root,profile='user').build()
        self.assertEqual(manifest['profile'],'user');self.assertEqual(manifest['manual_pages'],2)
        self.assertEqual(manifest['source_reference_pages'],0)
        self.assertFalse(any(name.startswith(('_source/','downloads/')) for name in files))
        self.assertEqual({name for name in files if name.endswith('.html')},{'index.html','guide.html'})
        for source,output in site.USER_DOWNLOADS.items():self.assertEqual(files[output],(self.root/source).read_bytes())
        for name in ('index.html','guide.html'):
            html=files[name].decode()
            for forbidden in ('View Markdown source','Download documentation source','UNSELECTED_DEVELOPER_MARKER','manual-source.zip','_source/'):
                self.assertNotIn(forbidden,html)

    def test_user_profile_fails_closed_for_unselected_guides_sources_and_generated_references(self):
        self.user_profile();(self.manual/'developer.md').write_text('# Developer',encoding='utf8')
        (self.root/'src/example.py').write_text('SOURCE_MUST_NOT_LEAK',encoding='utf8')
        for target in ('developer.md','../../src/example.py','../../src/','../site/_source/src/example.py.html','../user-site/_source/src/example.py.html'):
            with self.subTest(target=target):
                self.home.write_text('# Home\n\n[Reference]('+target+')',encoding='utf8')
                with self.assertRaisesRegex(ValueError,'User manual link'):site.ManualSite(self.root,profile='user').build()

    def test_user_links_rewrite_to_exact_notice_and_operational_downloads(self):
        self.user_profile()
        self.home.write_text('# Home\n\n[License](../../LICENSE) · [Service](../../tools/deployment/scriptneko.service)',encoding='utf8')
        files,_=site.ManualSite(self.root,profile='user').build();html=files['index.html'].decode()
        self.assertIn('href="notices/LICENSE.txt"',html)
        self.assertIn('href="examples/scriptneko.service"',html)
        self.assertEqual(files['examples/scriptneko.service'],(self.root/'tools/deployment/scriptneko.service').read_bytes())

    def test_full_default_source_kit_also_rebuilds_the_user_profile_independently(self):
        self.user_profile()
        full,manifest=self.build();self.assertEqual(manifest['profile'],'full')
        self.assertEqual({name for name in full if name.endswith('.html')},{'index.html','guide.html'})
        self.assertEqual(manifest['source_reference_pages'],0)
        expected,_=site.ManualSite(self.root,profile='user').build()
        extracted=self.root/'user-preferred';extracted.mkdir()
        with zipfile.ZipFile(io.BytesIO(full['downloads/manual-source.zip']))as archive:archive.extractall(extracted)
        actual,_=site.ManualSite(extracted,source_bundle=True,profile='user').build()
        self.assertEqual(expected,actual)

    def test_switching_managed_output_to_user_removes_old_source_exports(self):
        self.user_profile();output=self.root/'rendered'
        full,_=self.build();site.publish(output,full)
        user,_=site.ManualSite(self.root,profile='user').build();site.publish(output,user)
        site.publish(output,user,check=True)
        self.assertFalse(any(p.is_file() for p in (output/'_source').rglob('*')))
        self.assertFalse((output/'downloads/manual-source.zip').exists())

    def test_user_cli_defaults_to_separate_output(self):
        self.user_profile()
        with patch.object(sys,'argv',['build_manual_site.py','--root',str(self.root),'--profile','user']):site.main()
        self.assertTrue((self.root/'docs/user-site/index.html').is_file())
        self.assertFalse((self.root/'docs/site').exists())

    def test_preferred_source_bundle_exact_members_and_standalone_rebuild(self):
        (self.root/'src/example.html').write_text('<script>inert_source()</script>',encoding='utf8')
        (self.root/'src/binary.py').write_bytes(b'\0synthetic-binary')
        (self.root/'config.json').write_text('private-never-included',encoding='utf8')
        self.home.write_text('# Home\n\n[Text](../../src/example.html)',encoding='utf8')
        files,_=self.build();raw=files['downloads/manual-source.zip']
        unpacked=self.root/'preferred';unpacked.mkdir()
        with zipfile.ZipFile(io.BytesIO(raw))as archive:
            names=archive.namelist();self.assertEqual(names,sorted(set(names)))
            metadata=json.loads(archive.read('MANUAL_SOURCE.json'))
            self.assertEqual(set(names),set(metadata['preferred_files'])|{'MANUAL_SOURCE.json'})
            for name,expected in metadata['preferred_files'].items():
                site.safe_name(name);self.assertEqual(hashlib.sha256(archive.read(name)).hexdigest(),expected)
            for name in names:
                self.assertFalse(name.startswith(('docs/site/','.artifacts/')))
                self.assertNotIn(name,['config.json','src/binary.py'])
                self.assertEqual(archive.getinfo(name).date_time,(1980,1,1,0,0,0))
                target=unpacked/name;target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes(archive.read(name))
            self.assertEqual(archive.read('src/example.html'),(self.root/'src/example.html').read_bytes())
            self.assertIn('tools/build_manual_site.py',names);self.assertIn('LICENSE',names)
        rebuilt,_=site.ManualSite(unpacked,support=unpacked/'tools/manual-site',source_bundle=True).build()
        self.assertEqual(files,rebuilt)
        altered=dict(files);altered['downloads/manual-source.zip']=b'corrupt'
        out=self.root/'rendered-source';site.publish(out,altered)
        with self.assertRaisesRegex(ValueError,'stale'):site.publish(out,files,check=True)

    def test_unreviewed_support_files_cannot_be_published(self):
        support=self.root/'builder-support';shutil.copytree(site.SUPPORT,support)
        for relative in ['assets/private.env','private.env']:
            with self.subTest(relative=relative):
                extra=support/relative;extra.write_text('synthetic-secret-never-published')
                with self.assertRaisesRegex(ValueError,'explicit reviewed support allowlist'):site.ManualSite(self.root,support=support)
                extra.unlink()

    def test_missing_renderer_has_explicit_build_error(self):
        with patch.dict(sys.modules,{'mistune':None}):
            with self.assertRaisesRegex(ValueError,'Install docs-only dependencies'):self.build()

    def test_compatibility_is_static_safe_searchable_and_rejects_duplicate_ids(self):
        title = 'Game compatibility'
        path = 'getting-started/game-compatibility.md'
        nav_path = self.manual / 'navigation.json'
        nav = json.loads(nav_path.read_bytes())
        nav['sections'][0]['pages'].append({'title': title, 'path': path})
        nav_path.write_text(json.dumps(nav), encoding='utf8')
        page = self.manual / path
        page.parent.mkdir()
        intro = ('# Game compatibility\n\n'
                 '| Game | Steam App ID | Version | Profile | Dialogue | Graphics | Speakers | Videos |\n'
                 '| --- | --- | --- | --- | --- | --- | --- | --- |\n')
        rows = ('| Moon <Script> | 112 | Game 1.0 | Verified | Yes | Yes | Yes | — |\n'
                '| Moon & Sky | 1120 | EXE 2 | Partial | — | Partial | — | Yes |\n'
                '| Unrated Example | 745960 | — | Unverified | — | — | — | — |\n')
        page.write_text(intro + rows, encoding='utf8')
        files, _ = self.build()
        html = files['getting-started/game-compatibility.html'].decode()
        self.assertIn('Moon &lt;Script&gt;', html)
        self.assertIn('Moon &amp; Sky', html)
        self.assertNotIn('Unverified', html)
        self.assertNotIn('data-scope="unverified"', html)
        self.assertIn('data-scope="all">All <span>2</span>', html)
        for page_html in (html, files['index.html'].decode()):
            self.assertNotIn('Unrated Example', page_html)
            self.assertNotIn('steam-745960', page_html)
        self.assertIn('id="steam-112" data-state="verified" data-video="0"', html)
        self.assertIn('id="steam-1120" data-state="partial" data-video="1"', html)
        self.assertIn('"id":"steam-112"', files['index.html'].decode())
        for invalid in [rows + rows, rows.replace('1120', '12"x'), rows.replace('Yes', 'Partial')]:
            page.write_text(intro + invalid, encoding='utf8')
            with self.assertRaises(ValueError):
                self.build()

    def test_commonmark_tables_code_toc_and_deterministic_bytes(self):
        first,manifest=self.build();second,_=self.build();self.assertEqual(first,second)
        reordered=site.ManualSite(self.root);reordered.support_bytes=dict(reversed(list(reordered.support_bytes.items())))
        reordered_files,_=reordered.build();self.assertEqual(first,reordered_files)
        self.assertEqual(manifest['manual_pages'],2)
        guide=first['guide.html'].decode()
        for fragment in ['<strong>bold</strong>','<table>','<ol>','<ul>','id="hello"','href="#hello"','&lt;script&gt;inert()&lt;/script&gt;']:
            self.assertIn(fragment,guide)
        self.assertNotIn('<script>inert()',guide)
        self.assertNotIn(str(self.root),first['build.json'].decode())

    def test_raw_html_and_search_script_breakout_are_escaped(self):
        self.home.write_text('# Home\n\n<script>window.INJECTED=true</script>\n\n</script><script>evil()</script>\n',encoding='utf8')
        files,_=self.build();html=files['index.html'].decode()
        self.assertIn('&lt;script&gt;window.INJECTED',html)
        self.assertNotIn('<script>window.INJECTED',html)
        self.assertNotIn('</script><script>evil()',html)
        self.assertIn('\\u003cscript\\u003e',html)

    def test_active_and_encoded_schemes_are_rejected(self):
        for value in ['javascript:alert(1)','data:text/html,x','vbscript:foo','file:///C:/secret.txt','javascript%3Aalert(1)','javascript&#58;alert(1)','//attacker.invalid/a','https://user:password@example.com/']:
            with self.subTest(url=value):
                self.home.write_text('# Home\n\n[unsafe]('+value+')\n',encoding='utf8')
                with self.assertRaises(ValueError):self.build()

    def test_remote_images_and_private_config_references_are_rejected(self):
        for markdown in ['![tracking](https://attacker.invalid/pixel.png)','[secret](../../config.json)','[escape](../../../../outside.md)']:
            with self.subTest(markdown=markdown):
                (self.root/'config.json').write_text('{"api_key":"synthetic-secret"}',encoding='utf8')
                self.home.write_text('# Home\n\n'+markdown,encoding='utf8')
                with self.assertRaises(ValueError):self.build()

    def test_referenced_html_and_javascript_are_downloads_without_extra_html_pages(self):
        for suffix in ['html','js']:
            (self.root/('src/example.'+suffix)).write_text('<script>window.INJECTED=true</script>',encoding='utf8')
        self.home.write_text('# Home\n\n[HTML](../../src/example.html) and [JS](../../src/example.js)',encoding='utf8')
        files,_=self.build()
        for suffix in ['html','js']:
            output='downloads/source/src/example.'+suffix+('.txt' if suffix=='html' else '')
            self.assertEqual(files[output],(self.root/('src/example.'+suffix)).read_bytes())
            self.assertIn('href="'+output+'"',files['index.html'].decode())
            self.assertNotIn('window.INJECTED',files['index.html'].decode())
        self.assertEqual({name for name in files if name.endswith('.html')},{'index.html','guide.html'})
        self.assertFalse(any(name.startswith('_source/') for name in files))

    def test_source_downloads_preserve_exact_bytes_outside_guide_html(self):
        original='print("Zażółć gęślą jaźń")\n'.encode('utf-8')
        (self.root/'src/example.py').write_bytes(original)
        self.home.write_text('# Home\n\n[Implementation](../../src/example.py)',encoding='utf8')
        files,_=self.build()
        self.assertEqual(files['downloads/source/src/example.py'],original)
        for name,raw in files.items():
            if name.endswith('.html'):
                self.assertNotIn('Zażółć gęślą jaźń',raw.decode())
        self.assertIn('download="example.py"',files['index.html'].decode())
        self.assertIn('<span class="language-badge">English</span>',files['index.html'].decode())
        with zipfile.ZipFile(io.BytesIO(files['downloads/manual-source.zip']))as archive:
            self.assertEqual(archive.read('src/example.py'),original)

    def test_nonguide_markdown_and_directories_fail_closed_in_full_publication(self):
        manifest_path=self.root/'source-manifest.json';manifest=json.loads(manifest_path.read_text())
        for name in ('docs/development/SESSION_2026-10-26_RESULTS.md','docs/development/AI_ASSISTANT.md'):
            path=self.root/name;path.parent.mkdir(parents=True,exist_ok=True)
            path.write_text('# Raport\nUżytkownik wybiera ustawienia.\n' if '2026-10-26' in name else '# Exact contract\n',encoding='utf8')
            manifest['files'].append(name)
        manifest_path.write_text(json.dumps(manifest),encoding='utf8')
        for target in ('../development/SESSION_2026-10-26_RESULTS.md','../development/AI_ASSISTANT.md','../../src/'):
            with self.subTest(target=target):
                self.home.write_text('# Home\n\n[Reference]('+target+')',encoding='utf8')
                with self.assertRaisesRegex(ValueError,'selected current guide'):self.build()

    def test_unselected_history_is_absent_from_html_and_reproducible_source_kit(self):
        old=self.manual/'legacy.md'
        old.write_text('# Author migration from API1.0\n\nHISTORICAL_CONTENT_MUST_NOT_BE_PUBLISHED',encoding='utf8')
        files,manifest=self.build()
        self.assertEqual(manifest['publication'],'current-guides-only')
        self.assertEqual(manifest['source_reference_pages'],0)
        self.assertEqual({name for name in files if name.endswith('.html')},{'index.html','guide.html'})
        for name,raw in files.items():
            if name.endswith('.html'):
                self.assertNotIn('Author migration',raw.decode())
                self.assertNotIn('HISTORICAL_CONTENT_MUST_NOT_BE_PUBLISHED',raw.decode())
        with zipfile.ZipFile(io.BytesIO(files['downloads/manual-source.zip']))as archive:
            self.assertNotIn('docs/en/legacy.md',archive.namelist())
            metadata=json.loads(archive.read('MANUAL_SOURCE.json'))
            self.assertNotIn('docs/en/legacy.md',metadata['allowlisted_names'])

    def test_binary_sources_and_download_fragments_fail_closed(self):
        (self.root/'src/binary.py').write_bytes(b'\0private-binary')
        (self.root/'src/example.py').write_text('print("current")',encoding='utf8')
        for target,message in (('../../src/binary.py','UTF-8 text'),('../../src/example.py#L1','Download links cannot')):
            with self.subTest(target=target):
                self.home.write_text('# Home\n\n[Source]('+target+')',encoding='utf8')
                with self.assertRaisesRegex(ValueError,message):self.build()

    def test_json_documentation_reports_cannot_be_published_as_code_downloads(self):
        path=self.root/'docs/reports/review-2026-10-26.json';path.parent.mkdir(parents=True)
        path.write_text('{"historical": true}',encoding='utf8')
        manifest_path=self.root/'source-manifest.json';manifest=json.loads(manifest_path.read_text())
        manifest['files'].append('docs/reports/review-2026-10-26.json');manifest_path.write_text(json.dumps(manifest))
        self.home.write_text('# Home\n\n[Review](../reports/review-2026-10-26.json)',encoding='utf8')
        with self.assertRaisesRegex(ValueError,'Documentation records are outside'):self.build()

    def test_public_sdk_declarations_are_exact_downloads_without_documentation_exports(self):
        manifest_path=self.root/'source-manifest.json';manifest=json.loads(manifest_path.read_text())
        declarations={name:('interface SyntheticSDK { readonly ready: true; }\n// '+name+'\n').encode()
                      for name in site.CURRENT_TECHNICAL_DOCUMENTS}
        for name,raw in declarations.items():
            (self.root/name).write_bytes(raw);manifest['files'].append(name)
        manifest_path.write_text(json.dumps(manifest))
        self.home.write_text('# Home\n\n'+'\n'.join('[Types](../'+Path(name).name+')'for name in declarations),encoding='utf8')
        files,_=self.build()
        for name,raw in declarations.items():self.assertEqual(files['downloads/source/'+name],raw)
        self.assertEqual({name for name in files if name.endswith('.html')},{'index.html','guide.html'})
        # A declaration suffix alone must not admit another documentation file.
        rejected=self.root/'docs/review.d.ts';rejected.write_text('// private review',encoding='utf8')
        manifest['files'].append('docs/review.d.ts');manifest_path.write_text(json.dumps(manifest))
        self.home.write_text('# Home\n\n[Review](../review.d.ts)',encoding='utf8')
        with self.assertRaisesRegex(ValueError,'Documentation records are outside'):self.build()

    def test_sakura_is_absent_from_support_assets_css_html_and_source_kit(self):
        files,_=self.build()
        self.assertNotIn('assets/sakura.png',files)
        self.assertFalse((site.SUPPORT/'assets/sakura.png').exists())
        for name,raw in files.items():
            if name.endswith(('.html','.css')):self.assertNotIn('sakura.png',raw.decode())
        with zipfile.ZipFile(io.BytesIO(files['downloads/manual-source.zip']))as archive:
            self.assertFalse(any(name.endswith('/sakura.png') for name in archive.namelist()))

    def test_duplicate_headings_and_broken_anchor_detection(self):
        self.guide.write_text('# Guide\n\n## Hello\n\n## Hello\n',encoding='utf8')
        files,_=self.build();self.assertIn('id="hello-1"',files['guide.html'].decode())
        self.home.write_text('# Home\n\n[bad](guide.md#missing)',encoding='utf8')
        with self.assertRaisesRegex(ValueError,'Broken generated anchor'):self.build()

    def test_generated_site_links_do_not_reimport_previous_output(self):
        self.home.write_text('# Home\n\n[HTML reading copy](../site/index.html)',encoding='utf8')
        files,_=self.build();self.assertIn('href="index.html"',files['index.html'].decode())
        self.assertFalse(any(name.startswith('_source/docs/site')for name in files))
        site.publish(self.root/'docs/site',files)
        manifest_path=self.root/'source-manifest.json';manifest=json.loads(manifest_path.read_text())
        manifest['trees']['docs/site']=['.html','.json','.js','.css','.png']
        manifest['files'].append('docs/site/downloads/manual-source.zip');manifest_path.write_text(json.dumps(manifest))
        rebuilt,_=self.build();self.assertEqual(files,rebuilt)

    def test_navigation_cannot_escape_manual(self):
        p=self.manual/'navigation.json';nav=json.loads(p.read_text());nav['sections'][0]['pages'][0]['path']='../../src/example.py';p.write_text(json.dumps(nav))
        with self.assertRaises(ValueError):self.build()

    def test_source_changes_during_render_are_detected(self):
        builder=site.ManualSite(self.root);render=builder.render
        def change(page,markdown):
            result=render(page,markdown)
            if page['source']==self.home:self.home.write_text('# Changed after render',encoding='utf8')
            return result
        with patch.object(builder,'render',side_effect=change):
            with self.assertRaisesRegex(ValueError,'Source changed during build'):builder.build()

    def test_managed_output_check_and_untracked_file_protection(self):
        files,_=self.build();out=self.root/'rendered';site.publish(out,files);site.publish(out,files,check=True)
        (out/'index.html').write_text('stale')
        with self.assertRaisesRegex(ValueError,'stale'):site.publish(out,files,check=True)
        site.publish(out,files);(out/'keep.txt').write_text('keep')
        with self.assertRaisesRegex(ValueError,'untracked'):site.publish(out,files)
        self.assertEqual((out/'keep.txt').read_text(),'keep')
        other=self.root/'unmanaged';other.mkdir();(other/'keep.txt').write_text('private')
        with self.assertRaisesRegex(ValueError,'unmanaged'):site.publish(other,files)
        self.assertEqual((other/'keep.txt').read_text(),'private')

    def test_symlink_source_is_denied_when_supported(self):
        target=self.root/'src/real.py';target.write_text('synthetic')
        link=self.root/'src/alias.py'
        try:link.symlink_to(target)
        except OSError:self.skipTest('symlink privilege unavailable')
        self.home.write_text('# Home\n\n[alias](../../src/alias.py)',encoding='utf8')
        with self.assertRaises(ValueError):self.build()

if __name__=='__main__':unittest.main()
