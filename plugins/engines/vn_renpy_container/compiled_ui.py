# SPDX-License-Identifier: GPL-3.0-only
"""Independent inert RPYC display-text projection; never executes expressions.

Only qualified SL2 text positional expressions and renpy.input prompt arguments
are edited. The containing Python AST and all non-text bytecode instructions are
preserved. Profiles select exact dialects and can qualify literal role metadata.
"""
import ast
from collections.abc import Mapping
from dataclasses import dataclass, fields, replace
from hashlib import sha256
import json
import re
import struct
import zlib

from scriptneko.sdk import Cancellation, Diagnostic, Document, FormatError, Unit
from .compiled import (CompiledRpycLiterals, MAX_BYTES, MAX_LITERAL, _attributes,
                       _controls, _dictionary, _frame, _text_name, ASCII_INT_VARIANTS, RPC2_VARIANT, CANDIDATE_RPC2_VARIANT, ZODIAC_START_VARIANT)
from .compiled_editable import EditableCompiledRpycLiterals, configuration
from .character_names import CharacterNamedRpyc, configuration as character_configuration
from .compiled_graph import MAX_PICKLE, parse_graph

OUR_LIFE_UI_VARIANT='rpyc-7.5.3.22090809-py2-unlocked-literals-menu-start-say-v3'
DIALECTS=frozenset({'rpyc-7.4.11.2266-unlocked-literals-menu-selfref-v2','rpyc-7.1.0.882-unlocked-literals-v1',OUR_LIFE_UI_VARIANT,RPC2_VARIANT,CANDIDATE_RPC2_VARIANT,ZODIAC_START_VARIANT,'rpyc-7.4.5.1648-unlocked-literals-menu-selfref-v2',
                   'rpyc-7.4.4.1439-unlocked-literals-v1',
                   'rpyc-7.3.5.606-unlocked-literals-menu-start-say-percent-s-v5',
                   'rpyc-6.99.14.3.3347-unlocked-literals-v1'})
DISPLAYS=frozenset({('renpy.text.text','Text'),('renpy.ui','_textbutton'),('renpy.ui','_label')})
STRUCTURAL={
 ('renpy.ast','Screen'):{'screen','next'},('renpy.ast','Init'):{'block','next'},
 ('renpy.ast','Label'):{'block','next'},('renpy.ast','If'):{'entries','next'},
 ('renpy.ast','While'):{'block','next'},('renpy.ast','Menu'):{'items','next','statement_start'},
 ('renpy.ast','Translate'):{'block','next'},('renpy.ast','TranslateBlock'):{'block','next'},
 ('renpy.ast','TranslateEarlyBlock'):{'block','next'},
 ('renpy.sl2.slast','SLDisplayable'):{'children'},('renpy.sl2.slast','SLScreen'):{'children'},
 ('renpy.sl2.slast','SLBlock'):{'children'},('renpy.sl2.slast','SLIf'):{'entries'},
 ('renpy.sl2.slast','SLFor'):{'children'},('renpy.sl2.slast','SLUse'):{'block'},
}

def fail(code,message):raise FormatError(code,message)

@dataclass(frozen=True,slots=True)
class Span:
 key:str
 node:int
 start:int
 stop:int
 begin:int
 end:int
 source:str
 program:str
 controls:tuple
 role:str
 mirror:tuple=()

@dataclass(frozen=True,slots=True)
class Snapshot:
 digest:str
 variant:str
 projection:str
 exclusions:tuple
 spans:tuple

def ui_configuration(config):
 if not isinstance(config,Mapping) or not 1<=len(config)<=8:fail('config','Select an explicit UI dialect and projection')
 result={}
 for ordinal,(key,value) in enumerate(config.items()):
  if ordinal>=8 or type(key)is not str or key in result:fail('config','UI configuration changed during capture')
  if key=='exclude_keys':
   if type(value)not in (tuple,list) or len(value)>10000 or any(type(v)is not str or not 1<=len(v)<=256 for v in value):fail('config','UI exclusions require bounded projected field keys')
   value=tuple(value)
   if len(set(value))!=len(value):fail('config','UI exclusion keys must be unique')
  elif key=='shinrai_display':
   if value not in ('save-slots','window-title','init-window-title'):fail('config','Select an exact SHINRAI display source')
  elif key in ('legacy_render_literals','legacy_save_slot_caption','zodiac_notify_literals','starnova_progress_caption','starnova_save_slot_captions','starnova_window_title'):
   if value is not True:fail('config','Legacy UI roles require explicit opt-in')
  elif key not in ('names','definitions') and type(value)is not str:fail('config','UI dialect and projection require exact strings')
  result[key]=value
 if set(result)-{'variant','projection','exclude_keys','names','definitions','legacy_render_literals','legacy_save_slot_caption','zodiac_notify_literals','starnova_progress_caption','starnova_save_slot_captions','starnova_window_title','shinrai_display'} or 'variant' not in result or len(config)!=len(result):fail('config','Unknown UI configuration field')
 projection=result.get('projection','all')
 if projection not in ('all','ui-only'):fail('config','Select all or UI-only projection')
 variant=result['variant']
 metadata=None
 legacy_literals=result.get('legacy_render_literals',False)
 save_caption=result.get('legacy_save_slot_caption',False)
 notify=result.get('zodiac_notify_literals',False)
 progress=result.get('starnova_progress_caption',False)
 slots=result.get('starnova_save_slot_captions',False)
 if slots and not progress:fail('config','Starnova save-slot captions require the progress projection')
 shinrai=result.get('shinrai_display')
 if shinrai is not None and (variant!='rpyc-7.1.0.882-unlocked-literals-v1' or projection!=('all' if shinrai=='init-window-title' else 'ui-only')):
  fail('config','SHINRAI display requires the exact UI-only dialect')
 if result.get('starnova_window_title'):
  if variant!='rpyc-6.99.14.3.3347-unlocked-literals-v1' or projection!='ui-only' or len(result)!=3:
   fail('config','Starnova title requires its dedicated native options document')
  shinrai='window-title'
 if type(progress) is not bool or (progress and (variant!='rpyc-6.99.14.3.3347-unlocked-literals-v1' or projection!='ui-only')):
  fail('config','Starnova progress caption requires the exact UI-only dialect')
 if notify and (variant!=ZODIAC_START_VARIANT or projection!='ui-only'):
  fail('config','Zodiac notifications require the exact base-screen projection')
 if save_caption and legacy_literals:fail('config','Save-slot caption requires its dedicated projection')
 if (legacy_literals or save_caption) and variant!=RPC2_VARIANT:
  fail('config','Legacy rendered literals require the exact 6.99.12.4 dialect')
 if 'names' in result or 'definitions' in result:
  if variant not in (RPC2_VARIANT,OUR_LIFE_UI_VARIANT) or 'names' not in result or 'definitions' not in result:
   fail('config','Native UI names require the exact 6.99.12.4 dialect and definitions')
  metadata=character_configuration({k:result[k] for k in ('variant','names','definitions')})
 return configuration({'variant':variant}),projection,tuple(sorted(result.get('exclude_keys',()))),metadata,legacy_literals,save_caption,notify,'save-slots' if slots else progress,shinrai

def primitive(value,depth=0):
 if depth>12:fail('snapshot','UI snapshot nesting exceeded')
 if type(value) in (str,int,bool,bytes,type(None)):return
 if type(value) is tuple:
  if len(value)>100000:fail('snapshot','UI snapshot collection exceeded')
  for child in value:primitive(child,depth+1)
 elif type(value) in (Span,Snapshot,Document,Unit,Diagnostic):
  for f in fields(value):primitive(object.__getattribute__(value,f.name),depth+1)
 else:fail('snapshot','UI snapshot contains a foreign field type')

def symbol(g,i):
 n=g.nodes[i]
 return g.nodes[n.children[0]].value if n.kind=='newobj' and n.children else None

def attrs(g,i):
 n=g.nodes[i]
 if n.state is None:return None
 direct=_dictionary(g,n.state,{})
 return direct if direct is not None else (a[1] if (a:=_attributes(g,i,{})) else None)

def exclusive_attrs(g,i):
 n=g.nodes[i]
 if n.state is None or g.incoming[n.state]!=[(i,-1)]:return None
 direct=_dictionary(g,n.state,{})
 if direct is not None:return n.state,direct
 result=_attributes(g,i,{})
 return (result[0],result[1]) if result and result[2] else None

def scalar(g,i):
 n=g.nodes[i]
 if n.kind=='unicode':return i
 if symbol(g,i)==('renpy.ast','PyExpr'):
  args=g.nodes[n.children[1]]
  if args.kind=='tuple' and len(args.children)==3 and g.nodes[args.children[0]].kind=='unicode':return args.children[0]
 return None


def our_life_scalar(g,i):
 """Ren'Py 7.5.3 stores a fourth language-version argument on PyExpr."""
 node=g.nodes[i]
 if symbol(g,i)!=('renpy.ast','PyExpr') or node.items_applied:return None
 args=g.nodes[node.children[1]]
 if args.kind!='tuple' or len(args.children)!=4:return None
 source,filename,line,version=(g.nodes[j] for j in args.children)
 if (source.kind,filename.kind,line.kind,version.kind)!=('unicode','unicode','int','int') or version.value not in (2,3):return None
 state=g.nodes[node.state] if node.state is not None else None
 if state is None or state.kind!='tuple' or len(state.children)!=2 or g.incoming[node.state]!=[(i,-1)]:return None
 missing,settings=(g.nodes[j] for j in state.children)
 if missing.kind!='none' or settings.kind!='dict' or g.incoming[state.children[1]]!=[(node.state,1)]:return None
 attrs=_dictionary(g,state.children[1],{})
 if not attrs or set(attrs)!={'filename','linenumber','py'}:return None
 if any((g.nodes[attrs[key][0]].kind,g.nodes[attrs[key][0]].value)!=(want.kind,want.value)
        for key,want in [('filename',filename),('linenumber',line),('py',version)]):return None
 return args.children[0]

def structural_owner(g,owner):
 """Every inbound alias of the UI owner must be a known structural edge.

 This rejects aliases of an entire display node/container, not just aliases of
 its scalar expression. Unknown constructors/fields never authorize text edits.
 """
 pending=[owner];seen=set();root=False
 while pending:
  i=pending.pop()
  if i in seen:continue
  seen.add(i)
  if i==g.root:root=True;continue
  if not g.incoming[i]:return False
  for p,e in g.incoming[i]:
   parent=g.nodes[p]
   if parent.kind=='dict':
    if e<0 or e%2!=1:return False
    key=_text_name(g.nodes[parent.children[e-1]])
    owners=[]
    for s,se in g.incoming[p]:
     state=g.nodes[s]
     if state.kind=='newobj' and se==-1:owners.append(s)
     elif state.kind=='tuple' and se==1 and len(state.children)==2 and g.nodes[state.children[0]].kind=='none':
      owners.extend(o for o,oe in g.incoming[s] if oe==-1 and g.nodes[o].kind=='newobj')
     else:return False
    if not owners:return False
    for o in owners:
     sym=symbol(g,o)
     allowed=STRUCTURAL.get(sym,{'next'} if isinstance(sym,tuple) and sym[0]=='renpy.ast' else set())
     if key not in allowed:return False
   elif parent.kind not in ('list','tuple','newobj'):return False
   pending.append(p)
 return root

def direct_string(expr):
 if isinstance(expr,ast.Constant) and type(expr.value) is str:return expr
 if (isinstance(expr,ast.Call) and isinstance(expr.func,ast.Name) and expr.func.id in ('_','__')
     and len(expr.args)==1 and not expr.keywords and isinstance(expr.args[0],ast.Constant)
     and type(expr.args[0].value) is str):return expr.args[0]

def tagged_text_positions(call):
 if not isinstance(call,ast.Call) or not isinstance(call.func,ast.Name):
  return ()
 allowed_containers=('VBox','HBox')
 if call.func.id=='Text':
  leaf=direct_string(call.args[0]) if len(call.args)==1 else None
  return (leaf,) if leaf is not None else ()
 if call.func.id not in allowed_containers:
  return ()
 return tuple(leaf for arg in call.args for leaf in tagged_text_positions(arg))

def string_positions(source,kind):
 try:tree=ast.parse(source,mode='exec' if kind in ('input','save-slot-empty','starnova-empty-slot','shinrai-save-slot','shinrai-window-title') else 'eval')
 except (SyntaxError,ValueError,RecursionError):return ()
 values=[]
 if kind in ('display','starnova-progress'):
  if (s:=direct_string(tree.body)) is not None:values.append(s)
 elif kind=='notify':
  call=tree.body
  if (isinstance(call,ast.Call) and isinstance(call.func,ast.Name) and call.func.id=='Notify'
      and len(call.args)==1 and not call.keywords and (leaf:=direct_string(call.args[0])) is not None):
   values.append(leaf)
 elif kind=='about-paragraph':
  call=tree.body
  if (isinstance(call,ast.Call) and isinstance(call.func,ast.Name) and call.func.id=='_p'
      and len(call.args)==1 and not call.keywords and isinstance(call.args[0],ast.Constant)
      and type(call.args[0].value) is str):values.append(call.args[0])
 elif kind in ('shinrai-save-slot','shinrai-window-title'):
  from .shinrai_ui_scoped import slot_text, window_title
  selector=slot_text if kind=='shinrai-save-slot' else window_title
  if (s:=selector(source)) is not None:values.append(s)
 elif kind=='starnova-empty-slot':
  from .starnova_save_slot_fields import empty_slot_literal
  if (s:=empty_slot_literal(source)) is not None:values.append(s)
 elif kind=='save-slot-empty':
  from .compiled_save_slot_caption import empty_caption
  if (s:=empty_caption(source)) is not None:values.append(s)
 elif kind in ('tagged-show-text','atl-child-text'):
  values.extend(tagged_text_positions(tree.body))
 elif kind in ('page-default','file-time'):
  call=tree.body;expected='FilePageNameInputValue' if kind=='page-default' else 'FileTime'
  names={'pattern','auto','quick'} if kind=='page-default' else {'format','empty'}
  if isinstance(call,ast.Call) and isinstance(call.func,ast.Name) and call.func.id==expected:
   for keyword in call.keywords:
    if keyword.arg in names and (s:=direct_string(keyword.value)) is not None:values.append(s)
 else:
  # Only the direct call of a top-level expression/assignment is qualified.
  # Nested functions can shadow `renpy` or `_`; they are not display evidence.
  for statement in tree.body:
   n=statement.value if isinstance(statement,(ast.Assign,ast.AnnAssign,ast.Expr)) else None
   if (isinstance(n,ast.Call) and isinstance(n.func,ast.Attribute) and n.func.attr=='input'
       and isinstance(n.func.value,ast.Name) and n.func.value.id=='renpy'):
    expr=n.args[0] if n.args else next((k.value for k in n.keywords if k.arg=='prompt'),None)
    if expr is not None and (s:=direct_string(expr)) is not None:values.append(s)
 # AST offsets are UTF8 byte columns; convert against the actual original lines.
 lines=source.splitlines(keepends=True); offsets=[0]
 for line in lines:offsets.append(offsets[-1]+len(line.encode('utf8')))
 encoded=source.encode('utf8');result=[]
 for s in sorted(values,key=lambda n:(n.lineno,n.col_offset)):
  a=offsets[s.lineno-1]+s.col_offset;b=offsets[s.end_lineno-1]+s.end_col_offset
  begin=len(encoded[:a].decode('utf8'));end=len(encoded[:b].decode('utf8'))
  result.append((begin,end,s.value))
 return tuple(result)

def ui_controls(text,role):
 if role=='starnova-progress':
  if text.count('%')!=1 or not text.startswith('[completion] % '):return None
  check=_controls(text.replace('%','•',1),percent_s=True)
  return (('[completion]','%'),check[1]) if check is not None and check[0]==('[completion]',) and text[len('[completion] % '):].strip() else None
 if role=='about-paragraph':
  tokens=_controls(text,percent_s=True)
  return (tokens[0]+tuple(re.findall(r'\n+',text)),tokens[1]) if tokens is not None else None
 if role not in ('page-default','file-time','translation'):return _controls(text,percent_s=True)
 # Only native-format syntax is masked, then the ordinary Ren'Py control
 # grammar validates the remainder. Both ordered token sets stay immutable.
 brace=r'\{\}'
 percent=r'%(?:\([A-Za-z_][A-Za-z_0-9]*\))?[-_0^# +]*\d*(?:\.\d+)?(?:hh|ll|I32|I64|[hljztL])?[A-Za-z%]'
 pattern=brace if role=='page-default' else percent if role=='file-time' else f'(?:{brace}|{percent})'
 found=list(re.finditer(pattern,text));masked=re.sub(pattern,'X',text)
 normal=_controls(masked,percent_s=True)
 if normal is None:return None
 tokens=[(m.start(),m.group())for m in found];cursor=0
 for token in normal[0]:
  at=text.find(token,cursor)
  if at<0:return None
  tokens.append((at,token));cursor=at+len(token)
 return tuple(t for _,t in sorted(tokens)),normal[1]

def tagged_show_expression(g, owner):
 # RenPy 6.99 names an expression show with an equal stripped mirror, but
 # the independent explicit tag supplies identity during execution and hide.
 owned=exclusive_attrs(g,owner)
 if not owned or not structural_owner(g,owner):return None
 dictionary,a=owned
 if 'imspec' not in a:return None
 spec_id,spec_index=a['imspec']
 spec=g.nodes[spec_id]
 if spec.kind!='tuple' or len(spec.children)!=7 or g.incoming[spec_id]!=[(dictionary,spec_index)]:return None
 name_id,expr,tag_id,*_=spec.children
 name,tag=g.nodes[name_id],g.nodes[tag_id]
 if name.kind!='tuple' or len(name.children)!=1 or g.incoming[name_id]!=[(spec_id,0)]:return None
 if not _text_name(tag) or not re.fullmatch(r'[A-Za-z_][A-Za-z0-9_]*',_text_name(tag)):return None
 if symbol(g,expr)!=('renpy.ast','PyExpr') or g.incoming[expr]!=[(spec_id,1)]:return None
 leaf=scalar(g,expr)
 if leaf is None:return None
 source=g.nodes[leaf]
 mirror_id=name.children[0]
 mirror=g.nodes[mirror_id]
 if mirror.kind!='unicode' or mirror.value!=source.value.strip() or g.incoming[mirror_id]!=[(name_id,0)]:return None
 return (leaf,'tagged-show-text',expr,mirror_id)

def atl_child_expressions(g, image):
 owned=exclusive_attrs(g,image)
 if not owned or not structural_owner(g,image):return ()
 idict,ia=owned
 if not {'atl','code'}<=set(ia) or g.nodes[ia['code'][0]].kind!='none':return ()
 block_id,block_position=ia['atl']
 if symbol(g,block_id)!=('renpy.atl','RawBlock') or g.incoming[block_id]!=[(idict,block_position)]:return ()
 owned=exclusive_attrs(g,block_id)
 if not owned:return ()
 bdict,ba=owned
 if 'statements' not in ba:return ()
 sequence_id,sequence_position=ba['statements']
 sequence=g.nodes[sequence_id]
 if sequence.kind!='list' or g.incoming[sequence_id]!=[(bdict,sequence_position)]:return ()
 expressions=[]
 for ordinal,statement in enumerate(sequence.children):
  if symbol(g,statement)!=('renpy.atl','RawMultipurpose') or g.incoming[statement]!=[(sequence_id,ordinal)]:continue
  owned=exclusive_attrs(g,statement)
  if not owned:continue
  sdict,sa=owned
  if not {'warper','warp_function','properties','splines','duration','expressions'}<=set(sa):continue
  if any(g.nodes[sa[key][0]].kind!='none' for key in ('warper','warp_function')):continue
  if any(g.nodes[sa[key][0]].kind!='list' or g.nodes[sa[key][0]].children for key in ('properties','splines')):continue
  if g.nodes[sa['duration'][0]].value!=b'0':continue
  expressions_id,expressions_position=sa['expressions']
  ex=g.nodes[expressions_id]
  if ex.kind!='list' or len(ex.children)!=1 or g.incoming[expressions_id]!=[(sdict,expressions_position)]:continue
  row_id=ex.children[0]
  row=g.nodes[row_id]
  if row.kind!='tuple' or len(row.children)!=2 or g.incoming[row_id]!=[(expressions_id,0)]:continue
  expression,transition=row.children
  if g.nodes[transition].kind!='none' or symbol(g,expression)!=('renpy.ast','PyExpr') or g.incoming[expression]!=[(row_id,0)]:continue
  leaf=scalar(g,expression)
  if leaf is not None:expressions.append((leaf,'atl-child-text',expression))
 return tuple(expressions)

def ui_spans(raw,variant,cancellation,*,legacy_literals=False,save_caption=False,notify=False,progress=False,shinrai=None,expression_scalar=scalar):
 frame=_frame(raw,variant);g=parse_graph(frame.payload,cancellation,symbolic_items=True,ascii_int=variant in ASCII_INT_VARIANTS)
 candidates=[];atl_candidates=[];translations=[];string_nodes=set();menu_nodes=set();string_ordinal=0
 for i,n in enumerate(g.nodes):
  cancellation.check();s=symbol(g,i)
  if s==('renpy.ast','Menu'):
   a=attrs(g,i)
   if a and 'items'in a:
    rows=g.nodes[a['items'][0]]
    if rows.kind=='list':
     for rowid in rows.children:
      row=g.nodes[rowid]
      if row.kind=='tuple' and len(row.children)==3:menu_nodes.add(row.children[0])
  elif legacy_literals and s==('renpy.ast','Show'):
   candidate=tagged_show_expression(g,i)
   if candidate is not None:candidates.append(candidate)
  elif legacy_literals and s==('renpy.ast','Image'):
   atl_candidates.extend(atl_child_expressions(g,i))
  elif s==('renpy.ast','TranslateString'):
   ordinal=string_ordinal;string_ordinal+=1
   a=attrs(g,i)
   if a and 'new' in a:string_nodes.add(a['new'][0])
   owned=exclusive_attrs(g,i)
   if not owned:continue
   dictionary,a=owned
   if not {'new','old'}<=set(a) or not structural_owner(g,i):continue
   leaf=a['new'][0];old=g.nodes[a['old'][0]];new=g.nodes[leaf]
   if old.kind!='unicode' or new.kind!='unicode' or g.incoming[leaf]!=[(dictionary,a['new'][1])]:continue
   source=new.value if new.value else old.value
   controls=ui_controls(source,'translation')
   if controls is not None and controls[1]:translations.append(Span(f'ui-string-{ordinal:06d}',leaf,new.start,new.stop,0,len(new.value),source,new.value,controls[0],'translation'))
  elif s==('renpy.sl2.slast','SLDisplayable'):
   owned=exclusive_attrs(g,i)
   if not owned:continue
   dictionary,a=owned
   if not {'displayable','positional'}<=set(a):continue
   display=g.nodes[a['displayable'][0]];pos=g.nodes[a['positional'][0]]
   if notify and i in (4106,4278):
    from .zodiac_notify import exact_notify_span
    candidates.append(exact_notify_span(g,i,dictionary,a))
   if display.kind!='global' or display.value not in DISPLAYS or pos.kind!='list' or len(pos.children)!=1:continue
   if g.incoming[a['positional'][0]]!=[(dictionary,a['positional'][1])]:continue
   expr=pos.children[0];leaf=our_life_scalar(g,expr) if variant==OUR_LIFE_UI_VARIANT else expression_scalar(g,expr)
   if leaf is None:continue
   # This expression must occur only in this text display's positional list.
   if g.incoming[expr]!=[(a['positional'][0],0)]:continue
   if structural_owner(g,i):
    role='file-time' if string_positions(g.nodes[leaf].value,'file-time') else 'display'
    if progress and (i,leaf,expr)==(23322,23358,23361):role='starnova-progress'
    candidates.append((leaf,role,expr))
  elif s==('renpy.sl2.slast','SLDefault'):
   owned=exclusive_attrs(g,i)
   if not owned:continue
   dictionary,a=owned
   if 'expression' not in a:continue
   expression=a['expression'][0];leaf=expression_scalar(g,expression)
   if leaf is None or g.incoming[expression]!=[(dictionary,a['expression'][1])]:continue
   if structural_owner(g,i):candidates.append((leaf,'page-default',expression))
  elif s in (('renpy.ast','Python'),('renpy.ast','Define')):
   owned=exclusive_attrs(g,i)
   if not owned:continue
   dictionary,a=owned
   if not {'code','store'}<=set(a):continue
   store=_text_name(g.nodes[a['store'][0]])
   if s[1]=='Python':
    if store!='store':continue
    role='input'
   else:
    name=_text_name(g.nodes[a['varname'][0]]) if 'varname'in a else None
    if variant==ZODIAC_START_VARIANT and store=='store.gui' and name=='about':role='about-paragraph'
    elif store=='store.config' and name in ('name','window_title'):role='display'
    else:continue
   ci=a['code'][0];code=g.nodes[ci]
   if symbol(g,ci)!=('renpy.ast','PyCode') or code.state is None:continue
   if g.incoming[ci]!=[(dictionary,a['code'][1])] or g.incoming[code.state]!=[(ci,-1)]:continue
   state=g.nodes[code.state]
   if state.kind!='tuple' or len(state.children)!=(5 if variant==OUR_LIFE_UI_VARIANT else 4) or g.nodes[state.children[0]].value!=1:continue
   if variant==OUR_LIFE_UI_VARIANT and (g.nodes[state.children[4]].kind!='int' or g.nodes[state.children[4]].value not in (2,3)):continue
   leaf=state.children[1]
   owner=ci
   if (legacy_literals or variant in (ZODIAC_START_VARIANT,OUR_LIFE_UI_VARIANT)) and s[1]=='Define' and symbol(g,leaf)==('renpy.ast','PyExpr'):
    if (name!='name' and role!='about-paragraph') or _text_name(g.nodes[state.children[3]])!='eval':continue
    location_id=state.children[2]
    location=g.nodes[location_id]
    if (location.kind!='tuple' or len(location.children)!=4 or location.children[2]!=leaf
        or g.incoming[location_id]!=[(code.state,2)] or set(g.incoming[leaf])!={(location_id,2),(code.state,1)}):continue
    owner=leaf
    leaf=our_life_scalar(g,owner) if variant==OUR_LIFE_UI_VARIANT else expression_scalar(g,owner)
    if leaf is None:continue
   elif g.nodes[leaf].kind!='unicode' or g.incoming[leaf]!=[(code.state,1)]:continue
   if structural_owner(g,i):candidates.append((leaf,role,owner))
 if any(symbol(g,i)==('renpy.sl2.slast','SLUse') for i in range(len(g.nodes))):
  from .compiled_ui_bindings import binding_roles
  qualified,calls=binding_roles(g,cancellation)
  for expr,destinations in calls.items():
   if len(destinations)!=1:continue
   callee,formal,caller,args_id,listid,rowid=destinations[0]
   if (callee,formal)not in qualified or not structural_owner(g,caller):continue
   ca=exclusive_attrs(g,caller);aa=exclusive_attrs(g,args_id)
   if not ca or not aa:continue
   cdict,cat=ca;adict,aat=aa
   if g.incoming[args_id]!=[(cdict,cat['args'][1])]:continue
   if g.incoming[listid]!=[(adict,aat['arguments'][1])]:continue
   children=g.nodes[listid].children
   if children.count(rowid)!=1 or g.incoming[rowid]!=[(listid,children.index(rowid))]:continue
   if g.incoming[expr]!=[(rowid,1)]:continue
   leaf=expression_scalar(g,expr)
   if leaf is not None:candidates.append((leaf,'display',expr))
 if save_caption:
  from .compiled_save_slot_caption import caption_field
  caption,owner=caption_field(g)
  candidates.append((caption,'save-slot-empty',owner))
 if progress=='save-slots':
  from .starnova_save_slot_fields import save_slot_fields
  candidates.extend(save_slot_fields(g))
 if shinrai is not None:
  from .shinrai_ui_scoped import fields_for_shinrai
  candidates.extend(fields_for_shinrai(g,shinrai))
 spans=[]
 for leaf,role,owner,*companion in candidates+atl_candidates:
  n=g.nodes[leaf]
  mirror=()
  if companion:
   persisted=g.nodes[companion[0]]
   mirror=(persisted.start,persisted.stop)
  if role!='input':
   if symbol(g,owner)==('renpy.ast','PyExpr'):
    args=g.nodes[owner].children[1]
    if g.incoming[leaf]!=[(args,0)] or g.incoming[args]!=[(owner,1)]:continue
   elif len(g.incoming[leaf])!=1:continue
  if n.kind!='unicode' or len(n.value)>MAX_LITERAL:continue
  for order,(a,b,text) in enumerate(string_positions(n.value,role)):
   control=ui_controls(text,role)
   if control is None or not control[1]:continue
   spans.append(Span(f'ui-{leaf:06d}-{order}',leaf,n.start,n.stop,a,b,text,n.value,control[0],role,mirror))
 if progress and sum(s.role=='starnova-progress' for s in spans)!=1:
  fail('config','The exact Starnova progress caption owner is absent')
 if progress=='save-slots' and sum(s.role=='starnova-empty-slot' for s in spans)!=2:
  fail('config','The two exact Starnova save-slot captions are required')
 if notify:
  notices=[span for span in spans if span.role=='notify']
  if len(notices)!=2:fail('config','The exact saved native notification owners are absent')
  spans=[span for span in spans if span.role!='notify']+notices
 return frame,tuple(translations+spans),frozenset(string_nodes),frozenset(menu_nodes)

class CompiledDisplayText:
 api_version=1
 format_id='vn_renpy_container:rpyc-display-text'
 version='1.0.0'
 can_write=True
 def __init__(self,cancellation=None):
  self.cancellation=cancellation if cancellation is not None else Cancellation()
  self.parent=EditableCompiledRpycLiterals(self.cancellation)
 def validate_config(self,config):
  cfg,_,_,_,_,_,_,_,_=ui_configuration(config)
  if cfg['variant'] not in DIALECTS:fail('config','Select a qualified UI dialect')
  if cfg['variant']=='rpyc-6.99.14.3.3347-unlocked-literals-v1' and config.get('projection')!='ui-only':
   fail('config','Starnova screen text requires the UI-only projection')
 def spans(self,raw,variant,**options):
  return ui_spans(raw,variant,self.cancellation,**options)
 def parse(self,raw,config):
  self.validate_config(config);parent_config,projection,exclusions,metadata,legacy_literals,save_caption,notify,progress,shinrai=ui_configuration(config);variant=parent_config['variant']
  if type(raw)is not bytes or len(raw)>MAX_BYTES:fail('limit','RPYC requires bounded immutable bytes')
  base=self.parent.parse(raw,parent_config);frame,spans,string_nodes,menu_nodes=self.spans(raw,variant,legacy_literals=legacy_literals,save_caption=save_caption,notify=notify,progress=progress,shinrai=shinrai)
  if metadata is not None:base=CharacterNamedRpyc()._project(base,metadata)
  suppressed={f'rpyc-slot-{frame.slot:02d}-literal-{i:06d}' for i in string_nodes}
  menus={f'rpyc-slot-{frame.slot:02d}-literal-{i:06d}' for i in menu_nodes}
  base_units=tuple(u for u in base.units if u.key not in suppressed and (projection=='all' or u.key in menus))
  units=base_units+tuple(Unit(s.key,s.source,order=len(base_units)+i) for i,s in enumerate(spans))
  if set(exclusions)-{u.key for u in units}:fail('config','UI exclusion key is absent from this exact source projection')
  units=tuple(u for u in units if u.key not in exclusions)
  return Document(self.format_id,raw,units,Snapshot(sha256(raw).hexdigest(),variant,projection,exclusions,spans),base.diagnostics)
 def render(self,document,translations,config):
  primitive(document)
  if type(document)is not Document or document.format_id!=self.format_id or type(document.state)is not Snapshot:fail('snapshot','Original UI document required')
  checked=self.parse(document.raw,config)
  if document!=checked:fail('snapshot','UI document or private projection changed')
  if not isinstance(translations,Mapping) or len(translations)>len(checked.units):fail('mapping','Bounded translation mapping required')
  declared=len(translations);targets={}
  for ordinal,(k,v) in enumerate(translations.items()):
   if ordinal>=declared or type(k)is not str or type(v)is not str or len(v)>MAX_LITERAL or k in targets:fail('mapping','UI mapping requires unique bounded string pairs')
   targets[k]=v
  if len(targets)!=declared or len(translations)!=declared:fail('mapping','UI mapping changed during capture')
  primitive(document)
  if document!=checked:fail('snapshot','UI snapshot changed during mapping callbacks')
  known={u.key:u for u in checked.units}
  if set(targets)-known.keys():fail('unknown_key','UI target not projected')
  parent_config,_,_,_,legacy_literals,save_caption,notify,progress,shinrai=ui_configuration(config);base=self.parent.parse(checked.raw,parent_config)
  raw=self.parent.render(base,{k:v for k,v in targets.items() if k in {u.key for u in base.units}},parent_config)
  frame,spans,_,_=self.spans(raw,checked.state.variant,legacy_literals=legacy_literals,save_caption=save_caption,notify=notify,progress=progress,shinrai=shinrai);groups={}
  expected=[]
  for unit in checked.units:
   text=targets.get(unit.key,unit.source)
   if not text.strip():fail('clear_unsupported','This display-text format does not support clearing projected fields')
   expected.append(replace(unit,source=text))
  for s in spans:
   text=targets.get(s.key,s.source)
   materialize=(s.role=='translation' and s.program=='' and s.key in targets)
   if text==s.source and not materialize:continue
   controls=ui_controls(text,s.role)
   if controls is None or controls[0]!=s.controls:fail('control','UI raw text controls must be preserved')
   if not controls[1]:fail('clear_unsupported','A control-only target cannot clear a projected UI field')
   groups.setdefault(s.node,[]).append((s,text))
  if not groups:return raw
  changes=[]
  for group in groups.values():
   s=group[0][0];program=s.program
   if s.role=='translation':
    if len(group)!=1:fail('alias','Native translation field unexpectedly shared')
    program=group[0][1]
   else:
    for span,text in sorted(group,key=lambda p:p[0].begin,reverse=True):
     literal=json.dumps(text,ensure_ascii=False)
     if span.role in ('save-slot-empty','starnova-progress','starnova-empty-slot','shinrai-save-slot','shinrai-window-title') or checked.state.variant in (ZODIAC_START_VARIANT,CANDIDATE_RPC2_VARIANT,OUR_LIFE_UI_VARIANT):literal='u'+literal
     program=program[:span.begin]+literal+program[span.end:]
    # Parsing is lexical validation only; no evaluation or compilation occurs.
    ast.parse(program,mode='exec' if s.role in ('input','save-slot-empty','starnova-empty-slot','shinrai-save-slot','shinrai-window-title') else 'eval')
   encoded=program.encode('utf8')
   if len(encoded)>MAX_LITERAL:fail('limit','Edited UI expression exceeds native literal bound')
   changes.append((s.start,s.stop,b'X'+struct.pack('<I',len(encoded))+encoded))
   if s.mirror:
    mirrored=program.strip().encode('utf8')
    changes.append((*s.mirror,b'X'+struct.pack('<I',len(mirrored))+mirrored))
  payload=frame.payload
  for a,b,replacement in sorted(changes,reverse=True):payload=payload[:a]+replacement+payload[b:]
  if len(payload)>MAX_PICKLE:fail('limit','Edited UI graph exceeds native byte bound')
  active=zlib.compress(payload,9)
  output=(b'RENPY RPC2'+struct.pack('<III',1,46,len(frame.inactive))+struct.pack('<III',2,46+len(frame.inactive),len(active))+bytes(12)+frame.inactive+active+frame.trailer)
  if len(output)>MAX_BYTES:fail('limit','Edited UI RPYC exceeds native byte bound')
  fresh=self.parse(output,config)
  if fresh.units!=tuple(expected):fail('verification','UI fresh projection changed outside requested fields')
  return output

 def validate_native_replacement(self,candidate,canonical,config):
  """Permit only explicit empty-to-lookup fills invisible to unit text diff.

  The host's original-based canonical bytes are authoritative. Reconstruct the
  candidate solely by replacing exclusive projected TranslateString.new empty
  instructions with their unchanged old lookup text. No other representation,
  metadata, inactive bytes or program changes are admitted.
  """
  if type(candidate)is not bytes or type(canonical)is not bytes:fail('native_replacement','Native UI validation requires immutable byte strings')
  before=self.parse(canonical,config);after=self.parse(candidate,config)
  if before.units!=after.units:fail('native_replacement','Explicit lookup fills cannot change projected unit text or identity')
  known={u.key for u in before.units};other={s.key:s for s in after.state.spans};changes=[]
  for span in before.state.spans:
   current=other.get(span.key)
   if current is None:fail('native_replacement','Native UI projection role changed')
   if current.program==span.program:continue
   if (span.key not in known or span.role!='translation' or current.role!='translation'
       or span.program!='' or current.program!=span.source or current.source!=span.source):
    fail('native_replacement','Only an exclusive empty translated value may be filled with its existing lookup text')
   encoded=span.source.encode('utf8');changes.append((span.start,span.stop,b'X'+struct.pack('<I',len(encoded))+encoded))
  if not changes:fail('native_replacement','Candidate differs without a qualified explicit lookup fill')
  frame=_frame(canonical,before.state.variant);payload=frame.payload
  for a,b,value in sorted(changes,reverse=True):payload=payload[:a]+value+payload[b:]
  if len(payload)>MAX_PICKLE:fail('limit','Explicit lookup fill exceeds native pickle bounds')
  active=zlib.compress(payload,9)
  expected=(b'RENPY RPC2'+struct.pack('<III',1,46,len(frame.inactive))+struct.pack('<III',2,46+len(frame.inactive),len(active))+bytes(12)+frame.inactive+active+frame.trailer)
  if expected!=candidate:fail('native_replacement','Candidate changed bytes outside the exclusive translated-value fills')
  return None
