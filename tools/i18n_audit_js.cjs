'use strict';
// AST extraction for the audit. It does not evaluate application/plugin code.
const fs=require('node:fs'),acorn=require('acorn');
const files=JSON.parse(fs.readFileSync(0,'utf8'));
const results=[];
for(const {path,relative} of files){
  const code=fs.readFileSync(path,'utf8');
  const source=acorn.parse(code,{ecmaVersion:'latest',sourceType:'module',locations:true});
  function visit(node,parents=[]){
    if(node.type==='Literal'&&typeof node.value==='string'||node.type==='TemplateLiteral'){
      // A template is a single finding, without duplicate head/tail fragments.
      const value=node.type==='TemplateLiteral'?code.slice(node.start,node.end):node.value;
      let context='';
      for(const owner of parents.slice(-4).reverse()){
        if(owner.type==='BinaryExpression'&&['===','!==','==','!=','in','instanceof'].includes(owner.operator)){context='comparison';break;}
        if(owner.type==='CallExpression'||owner.type==='NewExpression'){
          if(['FunctionExpression','ArrowFunctionExpression'].includes(owner.callee.type))break;
          context='call:'+code.slice(owner.callee.start,owner.callee.end).slice(0,160);break;
        }
        if(owner.type==='AssignmentExpression'){context='assign:'+code.slice(owner.left.start,owner.left.end);break;}
        if(owner.type==='Property'){context='property:'+code.slice(owner.key.start,owner.key.end);break;}
      }
      results.push({file:relative,line:node.loc.start.line,column:node.loc.start.column+1,value,context,kind:'javascript',
        ...(node.type==='TemplateLiteral'?{static_fragments:node.quasis.map(part=>part.value.cooked??part.value.raw).join(' {dynamic} ')}:{})});
    }
    for(const [key,value] of Object.entries(node)){
      if(['start','end','loc'].includes(key))continue;
      if(Array.isArray(value)){for(const child of value)if(child&&typeof child.type==='string')visit(child,[...parents,node]);}
      else if(value&&typeof value==='object'&&typeof value.type==='string')visit(value,[...parents,node]);
    }
  }
  visit(source);
}
process.stdout.write(JSON.stringify(results));
