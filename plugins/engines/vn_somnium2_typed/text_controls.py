# SPDX-License-Identifier: GPL-3.0-only
"""Conservative native message literals with ordered immutable control spans."""
import re
import unicodedata

PRINTF=re.compile(r'%%|%[-+0-9.#]*[A-Za-z]|%[0-9]+')
PAIRS={'[':']','{':'}','<':'>'}

def literal(value):
 return (type(value)is str and 0<len(value)<=4096 and bool(value.strip())
         and not any(unicodedata.category(c) in ('Cs','Zl','Zp') or (unicodedata.category(c)=='Cc' and c not in '\r\n\t') for c in value))

def controls(value):
 result=[];pos=0
 while pos<len(value):
  char=value[pos]
  if char in PAIRS:
   start=pos;stack=[PAIRS[char]];pos+=1
   while pos<len(value) and stack:
    if value[pos]=='\\' and pos+1<len(value):pos+=2;continue
    if value[pos] in PAIRS:stack.append(PAIRS[value[pos]])
    elif value[pos]==stack[-1]:stack.pop()
    pos+=1
   result.append(value[start:pos]);continue
  if char=='\\':
   result.append(value[pos:pos+2]);pos+=min(2,len(value)-pos);continue
  if char=='%':
   token=PRINTF.match(value,pos);end=token.end() if token else pos+1
   result.append(value[pos:end]);pos=end;continue
  if char in ']}>' or char in '$@#|^_' or unicodedata.category(char) in ('Cc','Cf','Co'):
   result.append(char)
  pos+=1
 return tuple(result)
