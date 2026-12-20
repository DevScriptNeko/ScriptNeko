# SPDX-License-Identifier: GPL-3.0-only
"""Installed Red Strings must never import a repository plugin namespace."""
from pathlib import Path
import json
import shutil
import subprocess
import sys


def test_red_strings_loads_in_fresh_process_with_all_canonical_plugins_imports_blocked(tmp_path):
    root = Path(__file__).resolve().parents[1]
    target = tmp_path / 'installed/vn_gamemaker_red_strings'
    shutil.copytree(root / 'plugins/engines/vn_gamemaker_red_strings', target,
                    ignore=shutil.ignore_patterns('__pycache__', '*.pyc'))
    from test_gamemaker_strg_growth import fixture
    native = tmp_path / 'owned-native.win'
    native.write_bytes(fixture(2589))
    script = '''
import importlib.abc,json,sys
from io import BytesIO
from pathlib import Path
root,installed,data,native=map(Path,sys.argv[1:])
sys.path[:0]=[str(root/'src'),str(root)]
class BlockRepositoryPlugins(importlib.abc.MetaPathFinder):
 def find_spec(self,fullname,path=None,target=None):
  if fullname=='plugins' or fullname.startswith('plugins.'):
   raise ModuleNotFoundError('Canonical repository plugin imports are forbidden: '+fullname)
sys.meta_path.insert(0,BlockRepositoryPlugins())
assert not any(n=='plugins' or n.startswith('plugins.') for n in sys.modules)
from plugin_manager import PluginManager
manager=PluginManager(installed,data_root=data,config_getter=lambda:{})
try:
 assert not manager.discovery_errors,manager.discovery_errors
 context=manager.load('vn_gamemaker_red_strings')
 manifest=json.loads((installed/'vn_gamemaker_red_strings/plugin.json').read_text())
 assert set(context.archive_codecs)==set(manifest['archive_codecs'])
 assert set(context.package_codecs)==set(manifest['package_codecs'])
 assert set(context.formats)==set(manifest['formats'])
 codec=context.archive_codecs['vn_gamemaker_red_strings:native-story-and-atlas-growth']
 config={'variant':'red-strings-reviewed-strg2588-txtr8-native-growth-v1'}
 assert codec.validate_config(config) is None
 raw=native.read_bytes();source=BytesIO(raw);index=codec.inspect(source,config)
 view=BytesIO();codec.read_member(source,index,'string-2588',view,config)
 fmt=context.formats['vn_gamemaker_red_strings:preformat-literal-runs']
 fc={'variant':'red-strings-preformat-native-literal-runs-v1'}
 doc=fmt.parse(view.getvalue(),fc);changed=fmt.render(doc,{u.key:u.source+' isolated native edit' for u in doc.units},fc)
 out=BytesIO();codec.rebuild(source,index,{'string-2588':BytesIO(changed)},out,config)
 fresh=codec.inspect(BytesIO(out.getvalue()),config);view=BytesIO()
 codec.read_member(BytesIO(out.getvalue()),fresh,'string-2588',view,config)
 assert view.getvalue()==changed and source.getvalue()==raw
 assert not any(n=='plugins' or n.startswith('plugins.') for n in sys.modules)
 print('ISOLATED_SELF_CONTAINED_PROVIDER_PASS')
finally:manager.shutdown()
'''
    result = subprocess.run([sys.executable, '-I', '-c', script, str(root), str(target.parent), str(tmp_path / 'data'), str(native)],
                            text=True, capture_output=True, timeout=60, cwd=tmp_path)
    assert result.returncode == 0, result.stdout + '\n' + result.stderr
    assert 'ISOLATED_SELF_CONTAINED_PROVIDER_PASS' in result.stdout


def test_vendored_owned_helpers_match_pinned_provenance():
    folder = Path(__file__).resolve().parents[1] / 'plugins/engines/vn_gamemaker_red_strings/_native_txtr'
    from hashlib import sha256
    manifest = json.loads((folder / 'PROVENANCE.json').read_text())
    assert len(manifest['files']) == 5
    for item in manifest['files']:
        assert item['license'] == 'GPL-3.0-only'
        assert item['author'] == 'ScriptNeko original implementation'
        assert sha256((folder / item['file']).read_bytes()).hexdigest() == item['sha256']
