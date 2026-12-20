# SPDX-License-Identifier: GPL-3.0-only
"""Conservative inert SL2 display-parameter dataflow, never evaluates code."""
import ast
from scriptneko.sdk import Cancellation,FormatError
from .compiled import _text_name

def binding_roles(g,cancellation=None):
 from .compiled_ui import attrs,symbol,scalar,DISPLAYS
 cancellation=cancellation if cancellation is not None else Cancellation()
 visits=0;parsed={}
 def budget():
  nonlocal visits
  visits+=1
  if visits>8000000:raise FormatError('limit','SL2 display binding traversal exceeds its independent budget')
  if visits%256==0:cancellation.check()
 screens={};duplicates=set()
 for i,n in enumerate(g.nodes):
  budget()
  if symbol(g,i)!=('renpy.sl2.slast','SLScreen'):continue
  a=attrs(g,i)
  if not a or not {'name','parameters'}<=set(a):continue
  name=_text_name(g.nodes[a['name'][0]])
  if name in screens:duplicates.add(name);continue
  p=attrs(g,a['parameters'][0])
  if not p or 'positional' not in p:continue
  positional=g.nodes[p['positional'][0]]
  if positional.kind!='list':continue
  if len(positional.children)>64:raise FormatError('limit','SL2 display binding has too many formal parameters')
  names=tuple(_text_name(g.nodes[c]) for c in positional.children)
  if any(not s or not s.isidentifier() for s in names):continue
  seen=set();pending=[i]
  while pending:
   budget()
   c=pending.pop()
   if c in seen:continue
   seen.add(c);v=g.nodes[c];pending.extend(v.children)
   if v.state is not None:pending.append(v.state)
   pending.extend(v.items)
  screens[name]=(i,names,seen)
  if len(screens)>256:raise FormatError('limit','SL2 display binding has too many named screens')
 for name in duplicates:screens.pop(name,None)
 # For every argument expression, record its exact formal destination.
 calls={};display=set()
 for i,n in enumerate(g.nodes):
  budget()
  a=attrs(g,i);s=symbol(g,i)
  if not a:continue
  if s==('renpy.sl2.slast','SLDisplayable') and {'displayable','positional'}<=set(a):
   d=g.nodes[a['displayable'][0]];p=g.nodes[a['positional'][0]]
   if d.kind=='global' and d.value in DISPLAYS and p.kind=='list' and len(p.children)==1:display.add(p.children[0])
  elif s==('renpy.sl2.slast','SLUse') and {'target','args'}<=set(a):
   callee=_text_name(g.nodes[a['target'][0]])
   if callee not in screens:continue
   args_id=a['args'][0];arg=attrs(g,args_id)
   if not arg or 'arguments' not in arg:continue
   rows=g.nodes[arg['arguments'][0]]
   if rows.kind!='list':continue
   position=0
   for rowid in rows.children:
    row=g.nodes[rowid]
    if row.kind!='tuple' or len(row.children)!=2:continue
    key,value=row.children;keyword=g.nodes[key]
    if keyword.kind=='none':
     formal=screens[callee][1][position] if position<len(screens[callee][1]) else None;position+=1
    else:formal=_text_name(keyword)
    if formal in screens[callee][1]:calls.setdefault(value,[]).append((callee,formal,i,args_id,arg['arguments'][0],rowid))
 qualified=set();changed=True
 while changed:
  changed=False
  for screen,(_,names,subtree) in screens.items():
   for formal in names:
    if (screen,formal) in qualified:continue
    used=False;valid=True
    for i in subtree:
     budget()
     n=g.nodes[i];s=symbol(g,i)
     if n.items_applied:valid=False;break
     if s==('renpy.ast','PyCode'):
      # A tiny independent assignment is safe for unrelated formals. No calls,
      # indirection, control flow or shadowed parameter assignment is admitted.
      state=g.nodes[n.state] if n.state is not None else None
      if not state or state.kind!='tuple' or len(state.children)!=4:valid=False;break
      code=g.nodes[state.children[1]]
      if code.kind!='unicode':valid=False;break
      try:program=ast.parse(code.value,mode='exec')
      except (SyntaxError,ValueError,RecursionError):valid=False;break
      allowed=(ast.Module,ast.Assign,ast.Name,ast.Load,ast.Store,ast.Constant,ast.BinOp,ast.Add,ast.Sub,ast.Mult,ast.Div,ast.FloorDiv,ast.Mod,ast.USub,ast.UnaryOp)
      if any(not isinstance(c,allowed) or isinstance(c,ast.Name) and c.id==formal for c in ast.walk(program)):
       valid=False;break
     a=attrs(g,i)
     if a and s in (('renpy.sl2.slast','SLFor'),('renpy.sl2.slast','SLDefault')):
      if any(_text_name(g.nodes[a[k][0]])==formal for k in ('name','variable') if k in a):valid=False;break
     if s!=('renpy.ast','PyExpr'):continue
     leaf=scalar(g,i)
     if leaf is None:valid=False;break
     if leaf not in parsed:
      try:
       tree=ast.parse(g.nodes[leaf].value,mode='eval')
       if sum(1 for _ in ast.walk(tree))>50000:raise FormatError('limit','SL2 binding expression exceeds its AST budget')
       parsed[leaf]=tree
      except (SyntaxError,ValueError,RecursionError):parsed[leaf]=None
     tree=parsed[leaf]
     if tree is None:valid=False;break
     if any(isinstance(c,ast.Call) and isinstance(c.func,ast.Name) and c.func.id in ('eval','exec','locals','globals','vars','compile') for c in ast.walk(tree)):
      valid=False;break
     references=[c for c in ast.walk(tree) if isinstance(c,ast.Name) and c.id==formal]
     if not references:continue
     used=True
     if not isinstance(tree.body,ast.Name) or tree.body.id!=formal:valid=False;break
     if i in display:continue
     destinations=calls.get(i,())
     if not destinations or any((callee,param)not in qualified for callee,param,*_ in destinations):valid=False;break
    if valid and used:qualified.add((screen,formal));changed=True
 return qualified,calls
