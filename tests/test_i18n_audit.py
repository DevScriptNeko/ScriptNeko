"""Audit evidence must preserve coverage without evaluating application code."""
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from tools import i18n_audit


class LocalizationAuditTests(unittest.TestCase):
    def test_source_inventory_respects_git_data_boundary_and_never_imports_python(self):
        with TemporaryDirectory(prefix='scriptneko-string-audit-') as directory:
            root=Path(directory)
            subprocess.run(['git','init','--quiet',str(root)],check=True,capture_output=True)
            (root/'.gitignore').write_text('.env\n',encoding='utf-8')
            (root/'.env').write_text('SECRET=must-not-be-in-report',encoding='utf-8')
            (root/'src').mkdir();(root/'static').mkdir();(root/'tests').mkdir()
            (root/'src'/'never_import.py').write_text("raise RuntimeError('Do not execute this module')\n",encoding='utf-8')
            (root/'static'/'page.html').write_text('<button data-i18n="action.save">Save</button><input placeholder="Search dialogues"><button>×</button>',encoding='utf-8')
            (root/'tests'/'fixture.txt').write_text('This fixture is development content',encoding='utf-8')
            (root/'generated-report.json').write_text('{}',encoding='utf-8')
            with patch.object(i18n_audit,'ROOT',root):
                report=i18n_audit.audit(excluded_outputs={'generated-report.json'})
            files={item['path']:item for item in report['files']}
            self.assertEqual(set(files),{'.gitignore','src/never_import.py','static/page.html','tests/fixture.txt'})
            self.assertEqual(files['tests/fixture.txt']['scope'],'development')
            self.assertEqual(files['src/never_import.py']['status'],'parsed_python_ast')
            self.assertEqual(len(files['static/page.html']['sha256']),64)
            markup=[(item['value'],item['classification']) for item in report['findings'] if item['kind'].endswith('_markup')]
            self.assertEqual(markup,[('Save','localized_fallback'),('Search dialogues','user_interface'),('×','technical')])
            self.assertNotIn('must-not-be-in-report',json.dumps(report))

    def test_javascript_ast_preserves_display_literals_and_protocol_comparisons_without_execution(self):
        with TemporaryDirectory(prefix='scriptneko-string-ast-') as directory:
            path=Path(directory)/'plugin.js'
            path.write_text("throw new Error('This script must not run');\nconst state='ready';\nif(state==='ready')button.textContent='Ready for review';\nbutton.innerHTML=`<span data-i18n=\"action.save\">${t('action.save')}</span>`;\n",encoding='utf-8')
            result=subprocess.run(['node',str(i18n_audit.ROOT/'tools/i18n_audit_js.cjs')],
                input=json.dumps([{'path':str(path),'relative':'plugin.js'}]),check=True,capture_output=True,text=True,encoding='utf-8')
            literals=json.loads(result.stdout)
            visible=next(item for item in literals if item['value']=='Ready for review')
            compared=next(item for item in literals if item['value']=='ready' and item['context']=='comparison')
            self.assertEqual(i18n_audit.classify(visible['value'],visible['context'],visible['kind'])[0],'user_interface')
            self.assertEqual(i18n_audit.classify(compared['value'],compared['context'],compared['kind'])[0],'technical')
            self.assertTrue(any(item.get('static_fragments') for item in literals))

    def test_named_keys_icons_and_html_fragments_do_not_hide_untranslated_labels(self):
        self.assertEqual(i18n_audit.classify('native.settings','call:self.tr','python')[0],'translation_key')
        self.assertEqual(i18n_audit.classify('sources','call:confirmed_units','python')[0],'technical')
        self.assertEqual(i18n_audit.classify('messages','call:_check_messages','python')[0],'technical')
        self.assertEqual(i18n_audit.classify('×','assign:button.textContent','javascript')[0],'technical')
        self.assertEqual(i18n_audit.classify('<em>No translation set</em>','assign:tip.innerHTML','javascript')[0],'user_interface')
        self.assertEqual(i18n_audit.classify('"></progress> ','assign:card.innerHTML','javascript')[0],'technical')


    def test_template_attributes_preserve_literal_names_and_detect_mixed_static_labels(self):
        markup = i18n_audit.MarkupAudit('project-card.html')
        markup.feed('''<img alt="{{ p.name|default('') }}" aria-label=" {{- p.name -}} "
            title="Project details" placeholder="Project: {{ p.name }}">
            <button title="{{ p.name }} — Project actions — {{ p.owner }}"></button>''')
        findings = {item['context']: item for item in markup.results if item['context'] != 'attribute:title'}
        pure = findings['attribute:alt']
        self.assertEqual(pure['value'], "{{ p.name|default('') }}")
        self.assertEqual(i18n_audit.classify(pure['value'], pure['context'], pure['kind'])[0], 'dynamic_presentation')
        trimmed = findings['attribute:aria-label']
        self.assertEqual(i18n_audit.classify(trimmed['value'], trimmed['context'], trimmed['kind'])[0], 'dynamic_presentation')
        literal = next(item for item in markup.results if item['value'] == 'Project details')
        mixed = findings['attribute:placeholder']
        two_expressions = next(item for item in markup.results if 'Project actions' in item['value'])
        for item in [literal, mixed, two_expressions]:
            self.assertEqual(i18n_audit.classify(item['value'], item['context'], item['kind'])[0], 'user_interface')
        self.assertEqual(mixed['value'], 'Project: {{ p.name }}')

    def test_template_attribute_with_explicit_locale_binding_retains_its_binding_evidence(self):
        markup = i18n_audit.MarkupAudit('project-card.html')
        markup.feed('<button aria-label="{{ label }}" data-i18n-aria-label="project.actions"></button>')
        finding = markup.results[0]
        self.assertEqual(i18n_audit.classify(finding['value'], finding['context'], finding['kind'])[0], 'localized_fallback')


if __name__=='__main__':
    unittest.main()
