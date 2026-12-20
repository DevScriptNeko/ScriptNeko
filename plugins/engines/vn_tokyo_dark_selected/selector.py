"""Independent bounded Construct2 selector research; no execution or JS eval."""
from collections import Counter,defaultdict
import json
import re

MAX_RAW=16*1024**2
MAX_NODES=4_000_000
MAX_DEPTH=48
MAX_TEXT=4096
PATH=re.compile(r'(/textscript/levels(?:/[A-Za-z_][A-Za-z0-9_.-]*)+)/text\(\s*\)\Z')
SIMPLE_NAME=r'[A-Za-z_][A-Za-z0-9_.-]*'
PARENT=re.compile(r'(/textscript/levels(?:/'+SIMPLE_NAME+r')+)/'+SIMPLE_NAME+r'\(\s*\)\Z')
OTHER_PATH=re.compile(r'(/'+SIMPLE_NAME+r'(?:/'+SIMPLE_NAME+r')+)/text\(\s*\)\Z')
DISPLAY_PATH=re.compile(r'(/textscript/(?:UI|KScredits)(?:/'+SIMPLE_NAME+r')+)/text\(\s*\)\Z')
RAILWORKER_NAME='/textscript/levels/kamakura3/ticketoffice/railworkername'
TV_CHOICE_PARENT='/textscript/levels/REINAPATH/shinjuku23/managersoffice24/room1/r1mo2/option1'
TV_CHOICE_SUFFIX='/TVscene/tvmo1/option1'
TV_CHOICE_PATH=TV_CHOICE_PARENT+TV_CHOICE_SUFFIX
TV_CHOICE_XPATH=TV_CHOICE_PARENT+'/'+TV_CHOICE_SUFFIX
DISPLAY_HANDLERS={
 'OPTIONSexit1': ((773,0),(775,1)),
 'OPTIONSsetup2': ((492,0),(493,1),(494,2),(495,3)),
 'INTROresettext': ((297,0),),
}

class Refusal(ValueError):pass

def unique_pairs(pairs):
 result={}
 for key,value in pairs:
  if type(key) is not str or key in result:raise Refusal('duplicate JSON key')
  result[key]=value
 return result

def bad_constant(_):raise Refusal('nonfinite JSON value')

def number(value,expected):return type(value) is int and value==expected

def literal_name(value):
 if (type(value) is not list or len(value)!=2 or not number(value[0],1)
     or type(value[1]) is not list or len(value[1])!=2 or not number(value[1][0],2)
     or type(value[1][1]) is not str):return None
 return value[1][1]

def expr(value,method):
 return (type(value) is list and len(value)==6 and number(value[0],20)
         and number(value[1],766 if method==51 else 770) and number(value[2],method)
         and value[4] is None and type(value[5]) is list)

def on_function(condition):
 return function_condition(condition)=='TALKresettext'

def function_condition(condition):
 return (type(condition) is list and len(condition)==10 and number(condition[0],770)
         and number(condition[1],236) and condition[2] is None
         and type(condition[9]) is list and len(condition[9])==1 and literal_name(condition[9][0]))

def direct_talk(action,expression):
 if (type(action) is not list or len(action)!=6 or not number(action[0],770)
     or not number(action[1],35) or action[2] is not None or action[4] is not False):return False
 p=action[5]
 if (type(p) is not list or len(p)!=2 or literal_name(p[0])!='TALKresettext'
     or type(p[1]) is not list or len(p[1])!=3 or not number(p[1][0],13)):return False
 args=p[1][1:]
 return (all(type(arg) is list and len(arg)==2 and number(arg[0],7) for arg in args)
         and any(arg[1] is expression for arg in args))

def handler_ok(event):
 if type(event) is not list or len(event)!=7 or type(event[5]) is not list or len(event[5])!=1 or not on_function(event[5][0]):return False
 actions=event[6]
 if type(actions) is not list:return False
 found=[]; all_params=0
 stack=[event]
 while stack:
  value=stack.pop()
  if type(value) is list:
   if expr(value,244):all_params+=1
   stack.extend(value)
  elif type(value) is dict:stack.extend(value.values())
 for action in actions:
  if type(action) is not list or len(action)!=6 or not number(action[1],50) or action[2] is not None:continue
  params=action[5]
  if type(params) is not list or len(params)!=1 or type(params[0]) is not list or len(params[0])!=2 or not number(params[0][0],7):continue
  v=params[0][1]
  if not expr(v,244) or v[3] is not False or len(v[5])!=1:continue
  arg=v[5][0]
  if type(arg) is list and len(arg)==2 and number(arg[0],0) and type(arg[1]) is int:
   found.append((action[0],arg[1]))
 return all_params==2 and sorted(found)==[(773,0),(775,1)]

def speaker_pair(action, body_expression, with_exact_names=False):
 if not direct_talk(action,body_expression):return None
 first,second=(arg[1] for arg in action[5][1][1:])
 if second is not body_expression or not expr(first,51) or first[3] is not True:return None
 args=first[5]
 if len(args)!=1 or type(args[0]) is not list or len(args[0])!=2 or not number(args[0][0],2) or type(args[0][1]) is not str:return None
 match=PATH.fullmatch(args[0][1])
 if match is None or not is_speaker_path(match[1],with_exact_names):return None
 return match[1]

def direct_display(action,expression,objects):
 if (action is None or action[1]!=50 or action[4] is not False or len(action[5])!=1
     or not 0<=action[0]<len(objects)):return False
 target=objects[action[0]]
 argument=action[5][0]
 return (type(target) is list and len(target)>1 and number(target[1],17)
         and type(argument) is list and len(argument)==2 and number(argument[0],7)
         and argument[1] is expression)

def routed_call(action,expression):
 if (action is None or action[0]!=770 or action[1]!=35 or action[4] is not False
     or len(action[5])!=2):return None
 name=literal_name(action[5][0])
 if name not in DISPLAY_HANDLERS:return None
 args=action[5][1]
 if type(args) is not list or len(args)!=len(DISPLAY_HANDLERS[name])+1 or not number(args[0],13):return None
 if not all(type(arg) is list and len(arg)==2 and number(arg[0],7) for arg in args[1:]):return None
 for index,arg in enumerate(args[1:]):
  if arg[1] is expression:
   return name,index,args[1][1]
 return None

def verify_display_handler(event,expected,objects):
 if type(event[6]) is not list:return False
 found=[]
 stack=[event[6]]
 all_params=0
 while stack:
  value=stack.pop()
  if type(value) is list:
   if expr(value,244):all_params+=1
   if (len(value)==6 and type(value[0]) is int and value[2] is None
       and type(value[5]) is list and len(value[5])==1):
    param=value[5][0]
    if type(param) is list and len(param)==2 and expr(param[1],244) and direct_display(value,param[1],objects):
     args=param[1][5]
     if (param[1][3] is False and len(args)==1 and type(args[0]) is list and len(args[0])==2
         and number(args[0][0],0) and type(args[0][1]) is int):
      found.append((value[0],args[0][1]))
   stack.extend(value)
  elif type(value) is dict:stack.extend(value.values())
 return all_params==len(expected) and tuple(sorted(found))==expected

def is_speaker_path(path,with_exact_names):
 return '/names/' in path or (with_exact_names and path==RAILWORKER_NAME)

def name_path(expression,with_exact_names=False):
 if not expr(expression,51) or expression[3] is not True or len(expression[5])!=1:return None
 operand=expression[5][0]
 if type(operand) is not list or len(operand)!=2 or not number(operand[0],2) or type(operand[1]) is not str:return None
 match=PATH.fullmatch(operand[1])
 return match[1] if match and is_speaker_path(match[1],with_exact_names) else None

def derive(raw,*,expected_expressions=None,cancellation=None,with_speakers=False,with_display=False,
           with_exact_names=False,with_tv_choice=False):
 if type(raw) is not bytes or not 0<len(raw)<=MAX_RAW:raise Refusal('bounded JSON bytes required')
 if cancellation is not None:cancellation.check()
 try:obj=json.loads(raw.decode('utf-8-sig','strict'),object_pairs_hook=unique_pairs,parse_constant=bad_constant)
 except (ValueError,UnicodeError,RecursionError) as error:raise Refusal('invalid or unsupported JSON') from error
 if cancellation is not None:cancellation.check()
 objects=()
 if with_display:
  if not with_speakers or type(obj) is not dict or type(obj.get('project')) is not list or len(obj['project'])<4 or type(obj['project'][3]) is not list:
   raise Refusal('unsupported display object table')
  objects=obj['project'][3]
 speaker_refs=defaultdict(set);selectors=defaultdict(Counter);all_literals=Counter();noncanonical=[];counts=Counter();handlers=[];display_handlers=defaultdict(list);stack=[(obj,(),0)]
 while stack:
  item,parents,depth=stack.pop();counts['nodes']+=1
  if cancellation is not None and counts['nodes']%8192==0:cancellation.check()
  if counts['nodes']>MAX_NODES or depth>MAX_DEPTH:raise Refusal('JSON structural budget')
  if type(item) is list:
   if on_function(item):counts['handler_conditions']+=1
   if len(item)==7 and type(item[5]) is list and any(on_function(c) for c in item[5]):handlers.append(item)
   if with_display and len(item)==7 and type(item[5]) is list:
    for condition in item[5]:
     name=function_condition(condition)
     if name in DISPLAY_HANDLERS:display_handlers[name].append(item)
   if len(item)==6 and number(item[0],20) and number(item[2],51):
    counts['xml_expressions']+=1
    if (not expr(item,51) or item[3] is not True or len(item[5])!=1
        or type(item[5][0]) is not list or len(item[5][0])!=2
        or not number(item[5][0][0],2) or type(item[5][0][1]) is not str):raise Refusal('dynamic XML selector')
    literal=item[5][0][1]
    if len(literal)>MAX_TEXT:raise Refusal('selector length')
    match=PATH.fullmatch(literal) or (DISPLAY_PATH.fullmatch(literal) if with_display else None)
    if match:
     action=next((p for p in reversed(parents) if type(p) is list and len(p)==6 and type(p[0]) is int and type(p[1]) is int and p[2] is None and type(p[5]) is list),None)
     cat='direct_talk' if direct_talk(action,item) else 'other'
     speaker=speaker_pair(action,item,with_exact_names) if cat=='direct_talk' else None
     if with_display and cat=='other' and direct_display(action,item,objects):cat='direct_display'
     if with_display and cat=='other':
      routed=routed_call(action,item)
      if routed:
       name,index,first=routed
       if name!='OPTIONSexit1' or index==1:
        cat='routed_display'
        if name=='OPTIONSexit1':speaker=name_path(first,with_exact_names)
     selectors[match.group(1)][cat]+=1;counts[cat]+=1
     if with_speakers:
      speaker_refs[match[1]].add(speaker)
    elif 'textscript/levels' in literal:
     counts['noncanonical_level_expressions']+=1
     if with_tv_choice and re.fullmatch(re.escape(TV_CHOICE_XPATH)+r'/text\(\s*\)',literal):
      action=next((p for p in reversed(parents) if type(p) is list and len(p)==6 and type(p[0]) is int and type(p[1]) is int and p[2] is None and type(p[5]) is list),None)
      if not direct_display(action,item,objects) or action[0]!=492:raise Refusal('TV choice display route')
      counts['tv_choice_display']+=1
    else:
     other=OTHER_PATH.fullmatch(literal)
     if other is None:raise Refusal('unclassified XPath may address project text')
     segments=other.group(1).split('/')[1:]
     if segments[:2]==['textscript','levels']:raise Refusal('unclassified XPath may address project text')
     counts['disjoint_expressions']+=1
   if depth>=MAX_DEPTH and item:raise Refusal('JSON nesting')
   stack.extend((child,parents+(item,),depth+1) for child in item)
  elif type(item) is dict:
   if depth>=MAX_DEPTH and item:raise Refusal('JSON nesting')
   stack.extend((child,parents+(item,),depth+1) for child in item.values())
  elif type(item) is str and len(item)<=MAX_TEXT:
   match=PATH.fullmatch(item) or (DISPLAY_PATH.fullmatch(item) if with_display else None)
   if match:all_literals[match.group(1)]+=1
   elif 'textscript/levels' in item:noncanonical.append(item)
 if len(handlers)!=1 or counts['handler_conditions']!=1 or not handler_ok(handlers[0]):raise Refusal('display handler grammar')
 if expected_expressions is not None and counts['xml_expressions']!=expected_expressions:raise Refusal('expression census differs')
 approved={path for path,uses in selectors.items() if set(uses)=={'direct_talk'} and all_literals[path]==sum(uses.values())}
 if with_display:
  for name,expected in DISPLAY_HANDLERS.items():
   matches=display_handlers[name]
   if len(matches)!=1 or not verify_display_handler(matches[0],expected,objects):raise Refusal('display handler grammar')
  admitted={'direct_talk','direct_display','routed_display'}
  approved.update(path for path,uses in selectors.items() if set(uses)<=admitted and all_literals[path]==sum(uses.values()))
 for literal in noncanonical:
  text_suffix=re.search(r'/text\(\s*\)\Z',literal)
  prefix=literal[:text_suffix.start()] if text_suffix else ''
  if text_suffix and prefix.startswith('/textscript/levels/') and prefix.count('//')==1:
   parts=prefix.split('//')
   if not all(re.fullmatch(r'/'+SIMPLE_NAME+r'(?:/'+SIMPLE_NAME+r')*',part if part.startswith('/') else '/'+part) for part in parts):
    raise Refusal('unsupported descendant XPath')
   pattern='^'+re.escape(prefix).replace('//',r'(?:/'+SIMPLE_NAME+r')*/')+'$'
   try:match=re.compile(pattern)
   except re.error as error:raise Refusal('invalid XPath') from error
   excluded={candidate for candidate in approved if match.fullmatch(candidate)}
  else:
   parent=PARENT.fullmatch(literal)
   if parent is None:raise Refusal('unsupported noncanonical XPath')
   prefix=parent.group(1);excluded={candidate for candidate in approved if candidate==prefix or candidate.startswith(prefix+'/')}
  approved.difference_update(excluded);counts['excluded_noncanonical']+=len(excluded)
 if with_tv_choice:
  if counts['tv_choice_display']!=1:raise Refusal('TV choice display census')
  approved.add(TV_CHOICE_PATH)
 if with_speakers:
  approved={path for path in approved if not is_speaker_path(path,with_exact_names)}
  links=tuple((path,next(iter(speaker_refs[path]))) for path in sorted(approved)
              if len(speaker_refs[path])==1 and None not in speaker_refs[path])
  return tuple(sorted(approved)),dict(counts),links
 return tuple(sorted(approved)),dict(counts)
