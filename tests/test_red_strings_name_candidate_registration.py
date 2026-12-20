# SPDX-License-Identifier: GPL-3.0-only
"""The name-display provider must install without repository plugin imports."""
from pathlib import Path
import shutil,subprocess,sys


def test_name_candidate_setup_isolated_without_repository_plugins(tmp_path):
 root=Path(__file__).resolve().parents[1];target=tmp_path/'installed/vn_gamemaker_red_strings'
 shutil.copytree(root/'plugins/engines/vn_gamemaker_red_strings',target,ignore=shutil.ignore_patterns('__pycache__','*.pyc'))
 script="""
import importlib.abc,json,sys
from pathlib import Path
root,installed,data=map(Path,sys.argv[1:]);sys.path[:0]=[str(root/'src'),str(root)]
class BlockRepositoryPlugins(importlib.abc.MetaPathFinder):
 def find_spec(self,fullname,path=None,target=None):
  if fullname=='plugins' or fullname.startswith('plugins.'):raise ModuleNotFoundError(fullname)
sys.meta_path.insert(0,BlockRepositoryPlugins())
from plugin_manager import PluginManager
from scriptneko.sdk import NativePackageContext
manager=PluginManager(installed,data_root=data,config_getter=lambda:{})
try:
 assert not manager.discovery_errors,manager.discovery_errors
 c=manager.load('vn_gamemaker_red_strings');m=json.loads((installed/'vn_gamemaker_red_strings/plugin.json').read_text())
 for kind in ('formats','package_codecs','archive_codecs'):assert set(getattr(c,kind))==set(m[kind])
 variants={'source-name-display-aliases':'red-strings-exact-source-name-display-aliases-v1','name-protected-linked-table':'red-strings-name-control-protected23NF-table-v1','raw-name-control-speakers':'red-strings-native-raw23NF-source-speakers-v1'}
 for key,variant in variants.items():
  fmt=c.formats['vn_gamemaker_red_strings:'+key];assert fmt.version=='1.0.0';assert fmt.validate_config({'variant':variant}) is None
 package=c.package_codecs['vn_gamemaker_red_strings:display-name-native-group348']
 for locale in ('en','ja','pt','zh','de','es','fr','ru'):
  config={'variant':'red-strings-native348-display-name-control-preserved-v1','source_locale':locale};assert package.validate_config(config) is None;assert package.validate_context(config,context=NativePackageContext(locale,'pl')) is None
 assert not any(n=='plugins' or n.startswith('plugins.') for n in sys.modules)
 print('NAME_CANDIDATE_ISOLATED_SETUP_PASS')
finally:manager.shutdown()
"""
 result=subprocess.run([sys.executable,'-I','-c',script,str(root),str(target.parent),str(tmp_path/'data')],cwd=tmp_path,text=True,capture_output=True,timeout=60)
 assert result.returncode==0,result.stdout+'\n'+result.stderr
 assert 'NAME_CANDIDATE_ISOLATED_SETUP_PASS' in result.stdout
