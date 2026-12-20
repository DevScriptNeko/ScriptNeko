# SPDX-License-Identifier: GPL-3.0-only
"""Research-only isolated large RPYC worker; bounded IPC, no pickle loading."""
import base64,hashlib,importlib.util,json,os,sys,types
from pathlib import Path
HERE=Path(__file__).resolve().parent
spec=importlib.util.spec_from_file_location('resource_guard_candidate',HERE/'large_resource_guard.py');guard=importlib.util.module_from_spec(spec);spec.loader.exec_module(guard)
spec=importlib.util.spec_from_file_location('child_safety_candidate',HERE/'large_child_safety.py');safety=importlib.util.module_from_spec(spec);spec.loader.exec_module(safety)
MAX_INPUT=100*1024*1024;MAX_OUTPUT=100*1024*1024
BASE='rpyc-7.4.4.1439-unlocked-literals-v1'
BASE_BY_VARIANT={'rpyc-8.0.3.22090809-large-isolated-v1':'rpyc-8.0.3.22090809-py3-unlocked-literals-menu-selfref-v2',
 'rpyc-7.4.4.1439-large-isolated-v1':BASE,
 'rpyc-7.4.4.1439-large-isolated-menu-selfref-v2':'rpyc-7.4.4.1439-unlocked-literals-menu-selfref-v2'}
def reply(value):
 blob=json.dumps(value,ensure_ascii=True,separators=(',',':')).encode('ascii')
 if len(blob)>MAX_OUTPUT:blob=b'{"ok":false,"code":"limit"}'
 sys.stdout.buffer.write(blob);sys.stdout.buffer.flush()
def main():
 try:safety.install(int(sys.argv[-1]));guard.activate(3*1024**3,240,'SekimeiyaV1')
 except Exception:reply({'ok':False,'code':'guard'});return
 raw_request=sys.stdin.buffer.read(MAX_INPUT+1)
 if len(raw_request)>MAX_INPUT:reply({'ok':False,'code':'limit'});return
 try:
  request=json.loads(raw_request)
  if type(request) is not dict or request.get('op') not in ('parse','render') or set(request)-{'op','raw','projection','translations','variant'}:raise ValueError('request')
  variant=request.get('variant','rpyc-7.4.4.1439-large-isolated-v1')
  if type(variant) is not str or variant not in BASE_BY_VARIANT:raise ValueError('variant')
  encoded=request.get('raw')
  if type(encoded) is not str or len(encoded)>90*1024*1024:raise ValueError('raw')
  raw=base64.b64decode(encoded,validate=True)
  if not 1<=len(raw)<=64*1024**2:raise ValueError('raw')
  sys.path.insert(0,sys.argv[1]);root=Path(sys.argv[2]).resolve(strict=True)
  package=types.ModuleType('research_renpy');package.__path__=[str(root)];sys.modules['research_renpy']=package
  from research_renpy import compiled_graph,compiled_editable
  compiled_graph.MAX_NODES=2100000;compiled_graph.MAX_OPS=4800000;compiled_graph.MAX_MEMO=700000;compiled_graph.MAX_EDGES=8000000;compiled_editable.MAX_NODES=2100000
  from dataclasses import asdict
  codec=compiled_editable.EditableCompiledRpycLiterals();config={'variant':BASE_BY_VARIANT[variant]};doc=codec.parse(raw,config)
  projection={'units':[asdict(u) for u in doc.units],'diagnostics':[asdict(d) for d in doc.diagnostics]}
  if variant=='rpyc-8.0.3.22090809-large-isolated-v1':
   # These two original source digests survive slot-2 edits. Use the same
   # declaration labels as the small members of the pinned 1875950 profile.
   if raw[-16:].hex() not in ('7a081b43c2fd65966555d860ccdbf023','c240ed48c01d930a49be6cbb96e6fee9'):raise ValueError('source')
   labels={'c': 'Caissa [c]', 'c2': 'Caissa [c2]', 'mum': 'Mum', 'ca': 'Caleb [ca]', 'ca2': 'Caleb [ca2]', 'tk': 'Tall Kidnapper'}
   for unit in projection['units']:
    unit['speaker']=labels.get(unit['speaker'],unit['speaker'])
  canonical=json.dumps(projection,ensure_ascii=True,sort_keys=True,separators=(',',':')).encode('ascii');fingerprint=hashlib.sha256(canonical).hexdigest()
  if request['op']=='parse':reply({'ok':True,'projection':projection,'projection_sha256':fingerprint})
  else:
   if type(request.get('projection')) is not str or request['projection']!=fingerprint or type(request.get('translations')) is not dict:raise ValueError('projection')
   result=codec.render(doc,request['translations'],config);reply({'ok':True,'data':base64.b64encode(result).decode('ascii')})
 except Exception as exc:
  code=getattr(getattr(exc,'diagnostic',None),'code',None)
  reply({'ok':False,'code':code if type(code) is str and len(code)<100 else 'invalid'})
if __name__=='__main__':main()
