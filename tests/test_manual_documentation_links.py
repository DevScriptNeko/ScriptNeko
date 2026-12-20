"""Documentation link regressions; isolated sources, no application imports."""
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
import json
from check_manual import english_prose_issues, heading_ids, validate_documentation, validate_manual


class DocumentationLinksTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        (self.root / 'docs/development').mkdir(parents=True)

    def write(self, name, content):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding='utf-8')
        return path

    def test_current_english_anchors_and_duplicate_headings(self):
        self.write('docs/development/SDK.md', '# SDK\n## Portable content\n## Portable content\n')
        self.write('README.md', '[Current](docs/development/SDK.md#portable-content-1)\n')
        result = validate_documentation(self.root)
        self.assertEqual(result, {'files': 2, 'local_links': 1})

    def test_translated_heading_does_not_silently_retain_old_fragment(self):
        self.write('docs/development/SDK.md', '# SDK\n## Portable content\n')
        self.write('docs/development/PACKAGES.md', '[Guide](SDK.md#przenośna-zawartość)\n')
        with self.assertRaisesRegex(ValueError, 'missing heading'):
            validate_documentation(self.root)

    def test_dead_plugin_readme_is_checked_even_outside_manual_navigation(self):
        self.write('examples/plugins/example/README.md', '[Former plugin](../../../plugins/retired/README.md)\n')
        with self.assertRaisesRegex(ValueError, 'missing or outside local link'):
            validate_documentation(self.root)

    def test_outside_target_is_rejected_even_when_it_exists(self):
        outside = self.root.parent / (self.root.name + '-outside.md')
        outside.write_text('# Outside\n', encoding='utf-8')
        self.addCleanup(outside.unlink)
        self.write('README.md', f'[Outside](../{outside.name})\n')
        with self.assertRaisesRegex(ValueError, 'outside local link'):
            validate_documentation(self.root)

    def test_generated_pages_and_fenced_examples_are_not_source_links(self):
        self.write('docs/site/old.md', '[Historical output](missing.md)\n')
        self.write('docs/development/SDK.md', '# SDK\n```md\n[Example](missing.md)\n```\n')
        self.assertEqual(validate_documentation(self.root), {'files': 1, 'local_links': 0})

    def test_heading_entities_match_reading_copy(self):
        self.assertIn('read--write', heading_ids('# Read &amp; write\n'))

    def user_navigation(self):
        navigation={'version':1,'language':'en','home':'README.md','sections':[{'title':'Use','pages':[{'title':'Guide','path':'guide.md'}]}]}
        self.write('docs/en/navigation.user.json',json.dumps(navigation))
        self.write('docs/en/navigation.json',json.dumps(navigation))
        self.write('docs/en/README.md','# Home\n[Guide](guide.md#use)\n')
        self.write('docs/en/guide.md','# Guide\n## Use\n')

    def test_user_navigation_allows_selected_subset_while_full_remains_exhaustive(self):
        self.user_navigation();self.write('docs/en/development.md','# Developer\n')
        self.assertEqual(validate_manual(self.root,profile='user'),['README.md','guide.md'])
        with self.assertRaisesRegex(ValueError,'Page absent from navigation'):validate_manual(self.root)

    def test_user_links_cannot_reintroduce_developer_source_or_unselected_guides(self):
        self.user_navigation();self.write('docs/en/development.md','# Developer\n')
        self.write('src/internal.py','SECRET_SOURCE')
        for target in ('development.md','../../src/internal.py','../../src/'):
            with self.subTest(target=target):
                self.write('docs/en/guide.md','# Guide\n## Use\n[Internal]('+target+')\n')
                with self.assertRaisesRegex(ValueError,'outside user manual'):validate_manual(self.root,profile='user')

    def test_user_exact_notice_download_is_permitted_but_missing_files_still_fail(self):
        self.user_navigation();self.write('docs/en/guide.md','# Guide\n## Use\n[GPL](../../LICENSE)\n')
        with self.assertRaisesRegex(ValueError,'missing local link'):validate_manual(self.root,profile='user')
        self.write('LICENSE','Exact GPL fixture')
        self.assertEqual(len(validate_manual(self.root,profile='user')),2)

    def test_full_navigation_rejects_nonguide_markdown_and_directory_publication(self):
        self.user_navigation()
        self.write('docs/development/SDK.md','# SDK\n## Author migration from API1.0\n')
        self.write('src/current.py','print("current")\n')
        for target in ('../development/SDK.md','../../src/'):
            with self.subTest(target=target):
                self.write('docs/en/guide.md','# Guide\n## Use\n[Reference]('+target+')\n')
                with self.assertRaisesRegex(ValueError,'selected current guide'):validate_manual(self.root)

    def test_full_navigation_allows_current_code_download_without_anchor(self):
        self.user_navigation();self.write('schemas/current.json','{"version": 2}\n')
        self.write('docs/en/guide.md','# Guide\n## Use\n[Schema](../../schemas/current.json)\n')
        self.assertEqual(len(validate_manual(self.root)),2)
        self.write('docs/en/guide.md','# Guide\n## Use\n[Schema](../../schemas/current.json#L1)\n')
        with self.assertRaisesRegex(ValueError,'technical download cannot'):validate_manual(self.root)

    def test_active_english_guide_rejects_known_polish_prose_regression(self):
        self.user_navigation()
        self.write('docs/en/guide.md','# Guide\n## Use\nUżytkownik może wybrać ustawienia.\n')
        with self.assertRaisesRegex(ValueError,'known Polish prose marker'):validate_manual(self.root,profile='user')

    def test_language_regression_guard_preserves_code_names_and_source_paths(self):
        value='# Guide\nŁódź · Español · Polski\n`ustawienia`\n[File](../../ustawienia.md)\n```python\nprint("Użytkownik wybierz ustawienia")\n```\n~~~text\nSprawdź przykład\n~~~\n'
        self.assertEqual(english_prose_issues(value),[])

    def test_known_mojibake_is_reported_in_prose_but_not_original_code(self):
        self.assertEqual(english_prose_issues('# Guide\nBroken â€™ quote\n'),[(2,'known mojibake/replacement marker')])
        self.assertEqual(english_prose_issues('# Guide\n```text\noriginal â€™ bytes\n```\n'),[])


if __name__ == '__main__':
    unittest.main()
