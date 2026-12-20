'use strict';
/* Static, conservative usage analysis. Application and plugin code is never run. */
const acorn=require('acorn');
const WILD='*', LIMIT=512;
const children=node=>Object.entries(node).flatMap(([key,value])=>['loc','start','end'].includes(key)?[]:
    Array.isArray(value)?value.filter(item=>item?.type):value?.type?[value]:[]);

function analyzeSource(code,file,keys,domBindings={}) {
    let exceededLimit=false;
    const unique=values=>{const result=[...new Set(values)];if(result.length>LIMIT)exceededLimit=true;return result.slice(0,LIMIT);};
    const product=(left,right)=>unique(left.flatMap(a=>right.map(b=>a+b)));
    let tree;
    try {tree=acorn.parse(code,{ecmaVersion:'latest',sourceType:'module',locations:true});}
    catch(error){return {references:[],families:[],forwarders:[],errors:[{file,line:error.loc?.line||1,error:error.message}]};}
    const references=[],families=[],forwarders=[],scopes=new WeakMap(),parents=new WeakMap(),functions=[];
    const root={parent:null,defs:new Map()};
    const add=(scope,name,value)=>{if(name)scope.defs.set(name,value);};
    function bind(pattern,scope,value) {
        if(pattern?.type==='Identifier')add(scope,pattern.name,value);
        else if(pattern?.type==='AssignmentPattern')bind(pattern.left,scope,value?.parameter!==undefined?value:{value:pattern.right,scope});
        else if(pattern?.type==='ObjectPattern')for(const property of pattern.properties)bind(property.value||property.argument,scope,null);
        else if(pattern?.type==='ArrayPattern')for(const part of pattern.elements)bind(part,scope,null);
    }
    function iterationBind(pattern,scope,value,projection=null) {
        if(pattern?.type==='Identifier')add(scope,pattern.name,{iteration:value,scope,projection});
        else if(pattern?.type==='ArrayPattern')pattern.elements.forEach((part,index)=>iterationBind(part,scope,value,index));
    }
    function walk(node,scope=root,parent=null) {
        parents.set(node,parent);
        if(['FunctionDeclaration','FunctionExpression','ArrowFunctionExpression'].includes(node.type)) {
            const fn={node,scope:null,outer:scope,rules:[]};
            if(node.type==='FunctionDeclaration')add(scope,node.id?.name,{fn});
            else if(parent?.type==='VariableDeclarator'&&parent.id.type==='Identifier')add(scope,parent.id.name,{fn});
            scope={parent:scope,defs:new Map(),fn};fn.scope=scope;functions.push(fn);
            node.params.forEach((param,index)=>bind(param,scope,{parameter:index,fn}));
        } else if(['BlockStatement','ForOfStatement','ForStatement','CatchClause'].includes(node.type)) {
            scope={parent:scope,defs:new Map(),fn:scope.fn};
        }
        scopes.set(node,scope);
        if(node.type==='VariableDeclarator'&&!['FunctionExpression','ArrowFunctionExpression'].includes(node.init?.type))bind(node.id,scope,{value:node.init,scope});
        for(const child of children(node))walk(child,scope,node);
        if(node.type==='ForOfStatement') {
            const decl=node.left?.declarations?.[0];
            if(decl)iterationBind(decl.id,scope,node.right);
        }
    }
    walk(tree);
    const all=[];(function visit(node){all.push(node);for(const child of children(node))visit(child);})(tree);
    domBindings={...domBindings};
    for(const node of all)if(node.type==='AssignmentExpression'&&node.left.type==='MemberExpression'&&
        node.left.object.type==='MemberExpression'&&node.left.object.property.name==='dataset'&&node.right.type==='Literal'&&typeof node.right.value==='string') {
        const name=node.left.property.name;domBindings[name]=unique([...(domBindings[name]||[]),node.right.value]);
    }
    // Translation ports are supplied by the composition root; infer the V3 port
    // from that actual binding, rather than assuming every bare t is identical.
    const workspacePort=all.some(node=>node.type==='Property'&&node.key.name==='t'&&
        /ScriptNekoWorkspaceI18n\.text$/.test(code.slice(node.value.start,node.value.end)));
    function lookup(name,scope){for(let current=scope;current;current=current.parent)if(current.defs.has(name))return current.defs.get(name);return undefined;}
    for(const node of all)if(node.type==='AssignmentExpression'&&node.left.type==='Identifier') {
        const def=lookup(node.left.name,scopes.get(node));
        if(def&&!def.fn&&def.parameter===undefined)(def.assignments??=[]).push(node.right);
    }
    for(const node of all)if(node.type==='CallExpression'&&node.callee.type==='MemberExpression'&&node.callee.property.name==='push'&&node.callee.object.type==='Identifier') {
        const def=lookup(node.callee.object.name,scopes.get(node));if(def?.value)(def.arrayAdds??=[]).push(...node.arguments);
    }
    function fnFor(callee,scope){return callee?.type==='Identifier'?lookup(callee.name,scope)?.fn:null;}
    function returned(fn){if(fn.node.body.type!=='BlockStatement')return [fn.node.body];
        const results=[];function visit(node){if(node!==fn.node.body&&/Function/.test(node.type))return;
            if(node.type==='ReturnStatement'&&node.argument)results.push(node.argument);for(const child of children(node))visit(child);}visit(fn.node.body);return results;}
    function iterableItems(node,scope,seen=new Set()) {
        if(!node||seen.has(node))return [];seen=new Set(seen).add(node);
        if(node.type==='Identifier'){const def=lookup(node.name,scope);return [...iterableItems(def?.value,def?.scope||scope,seen),...(def?.arrayAdds||[])];}
        if(node.type==='ArrayExpression')return node.elements.flatMap(part=>part?.type==='SpreadElement'?iterableItems(part.argument,scope,seen):part?[part]:[]);
        if(node.type==='ConditionalExpression')return [...iterableItems(node.consequent,scope,seen),...iterableItems(node.alternate,scope,seen)];
        return [];
    }
    function values(node,scope,params=new Map(),seen=new Set(),depth=0) {
        if(!node||depth>18||seen.has(node))return [WILD];seen=new Set(seen).add(node);
        const next=value=>values(value,scopes.get(value)||scope,params,seen,depth+1);
        if(node.type==='Literal')return typeof node.value==='string'?[node.value]:[];
        if(node.type==='Identifier') {
            const def=lookup(node.name,scope);
            if(def?.parameter!==undefined)return params.get(def.fn)?.[def.parameter]||def.fn.domains?.[def.parameter]||[WILD];
            if(def?.iteration) {
                const parts=iterableItems(def.iteration,def.scope);
                return parts.length?unique(parts.flatMap(part=>values(def.projection===null?part:part.type==='ArrayExpression'?part.elements[def.projection]:null,
                    scopes.get(part)||def.scope,params,seen,depth+1))):[WILD];
            }
            if(def?.value||def?.assignments)return unique([...(def.value?values(def.value,def.scope,params,seen,depth+1):[]),
                ...(def.assignments||[]).flatMap(value=>values(value,scopes.get(value),params,seen,depth+1))]);
            return [WILD];
        }
        if(node.type==='TemplateLiteral')return node.quasis.reduce((parts,part,index)=>{
            const result=product(parts,[part.value.cooked??part.value.raw]);return index<node.expressions.length?product(result,next(node.expressions[index])):result;
        },['']);
        if(node.type==='BinaryExpression'&&node.operator==='+')return product(next(node.left),next(node.right));
        if(node.type==='ConditionalExpression') {
            const choice=condition(node.test,scope,params,seen,depth+1);
            return choice===true?next(node.consequent):choice===false?next(node.alternate):unique([...next(node.consequent),...next(node.alternate)]);
        }
        if(node.type==='LogicalExpression')return unique([...next(node.left),...next(node.right)]);
        if(node.type==='ArrayExpression')return unique(node.elements.flatMap(part=>next(part)));
        if(node.type==='ObjectExpression')return unique(node.properties.flatMap(part=>next(part.value)));
        if(node.type==='MemberExpression') {
            if(node.object.type==='MemberExpression'&&node.object.property.name==='dataset') {
                const attribute=node.computed?node.property.value:node.property.name;
                if(domBindings[attribute])return domBindings[attribute];
            }
            const object=node.object.type==='Identifier'?lookup(node.object.name,scope):null;
            const initializer=object?.value||(['ObjectExpression','ArrayExpression'].includes(node.object.type)?node.object:null);
            if(initializer?.type==='ObjectExpression') {
                const names=node.computed?next(node.property):[node.property.name];
                const unknown=names.some(name=>name.includes(WILD)||name.includes('@'));
                const fields=initializer.properties.filter(property=>!property.key||unknown||names.includes(property.key.name??property.key.value));
                return fields.length?unique(fields.flatMap(property=>values(property.value||property.argument,object?.scope||scope,params,seen,depth+1))):[WILD];
            }
            if(initializer?.type==='ArrayExpression')return values(initializer,object?.scope||scope,params,seen,depth+1);
            return [WILD];
        }
        if(node.type==='CallExpression') {
            if(node.callee.type==='Identifier'&&node.callee.name==='String')return next(node.arguments[0]);
            const fn=fnFor(node.callee,scope);
            if(fn){let choices=[[]];for(const argument of node.arguments)choices=choices.flatMap(choice=>next(argument).map(value=>[...choice,[value]])).slice(0,LIMIT);
                return unique(choices.flatMap(choice=>{const bindings=new Map(params);bindings.set(fn,choice);
                    return returned(fn).flatMap(value=>values(value,fn.scope,bindings,seen,depth+1));}));}
        }
        return [WILD];
    }
    function condition(node,scope,params,seen,depth) {
        if(node.type==='Literal'&&typeof node.value==='boolean')return node.value;
        if(node.type==='CallExpression'&&node.callee.type==='MemberExpression'&&node.callee.property.name==='includes') {
            const items=values(node.callee.object,scope,params,seen,depth+1),query=values(node.arguments[0],scope,params,seen,depth+1);
            if(query.length===1&&!query[0].includes(WILD)&&!query[0].includes('@')&&!items.includes(WILD))return items.includes(query[0]);
        }
        if(node.type==='BinaryExpression'&&['===','==','!==','!='].includes(node.operator)) {
            const left=values(node.left,scope,params,seen,depth+1),right=values(node.right,scope,params,seen,depth+1);
            if(left.length===1&&right.length===1&&![...left,...right].some(value=>value.includes(WILD)||value.includes('@')))
                return node.operator.includes('!')?left[0]!==right[0]:left[0]===right[0];
        }
        return null;
    }
    function baseRules(callee,scope) {
        const name=code.slice(callee.start,callee.end);
        if(/(?:^|\.)ScriptNekoWorkspaceI18n\.text$/.test(name))return [{index:0,pattern:'v3.@0@'}];
        if(/(?:^|\.)ScriptNekoWorkspaceI18n\.label$/.test(name))return [{index:1,pattern:'v3.@1@'}];
        if(/(?:^|\.)I18N\.t$/.test(name))return [{index:0,pattern:'@0@'}];
        if(/^host\.t$/.test(name)) {
            const match=file.match(/(?:^|\/)plugins\/(?:(?:engines|resources|ai|integrations|tools)\/)?([^/]+)\//);
            return match?[{index:0,pattern:`plugins.${match[1]}.@0@`}]:[];
        }
        if(name==='t'&&!fnFor(callee,scope))return [{index:0,pattern:(workspacePort?'v3.':'')+'@0@'}];
        if(/^(?:window|root|ports)\.t$/.test(name))return [{index:0,pattern:'@0@'}];
        return [];
    }
    function rules(callee,scope){return fnFor(callee,scope)?.rules||baseRules(callee,scope);}
    function applied(rule,call,scope,params=new Map(),depth=0) {
        if(depth>12)return [WILD];
        if(rule.owner) {
            const bindings=new Map(params);bindings.set(rule.owner,rule.owner.node.params.map((param,index)=>
                call.arguments[index]?values(call.arguments[index],scope,params):param.type==='AssignmentPattern'?values(param.right,rule.owner.scope,params):[WILD]));
            return applied(rule.sourceRule,rule.sourceCall,rule.owner.scope,bindings,depth+1);
        }
        let patterns=[rule.pattern];
        for(const match of [...rule.pattern.matchAll(/@(\d+)@/g)]) {
            const argument=call.arguments[Number(match[1])];
            const options=values(argument,scope,params);
            patterns=unique(patterns.flatMap(pattern=>options.map(value=>pattern.replaceAll(match[0],value))));
        }
        return patterns;
    }
    // Discover named translation wrappers (including wrappers calling wrappers).
    // Do not turn formal parameters into an all-catalog wildcard: concrete
    // callers and data attributes must supply their own evidence.
    for(let round=0;round<12;round++) {
        let changed=false;
        for(const fn of functions) {
            const found=[];
            const formal=new Map([[fn,fn.node.params.map((_,index)=>[`@${index}@`])]]);
            function visit(node) {
                if(node!==fn.node&&scopes.get(node)?.fn!==fn)return;
                if(node.type==='CallExpression')for(const rule of rules(node.callee,scopes.get(node))) {
                    for(const pattern of applied(rule,node,scopes.get(node),formal)) {
                        const match=pattern.match(/^([^@*]*)@(\d+)@([^@*]*)$/);
                        if(match)found.push({index:Number(match[2]),pattern,owner:fn,sourceRule:rule,sourceCall:node});
                    }
                }
                for(const child of children(node))visit(child);
            }
            visit(fn.node);
            const uniqueRules=[...new Map(found.map(rule=>[rule.pattern,rule])).values()];
            if(JSON.stringify(uniqueRules.map(rule=>rule.pattern))!==JSON.stringify(fn.rules.map(rule=>rule.pattern))){fn.rules=uniqueRules;changed=true;}
        }
        if(!changed)break;
    }
    // Track arguments of named helper functions so a stored status key retains
    // its finite set of labels instead of preserving an entire V3 dictionary.
    const keyPrefix=node=>node.type==='BinaryExpression'&&node.operator==='+'&&node.left.type==='Literal'?node.left.value:
        node.type==='TemplateLiteral'?node.quasis[0].value.cooked:null;
    const prefixes=new Set();for(const key of keys)for(let index=key.indexOf('.');index>=0;index=key.indexOf('.',index+1))prefixes.add(key.slice(0,index+1));
    const hasKeyPrefix=node=>prefixes.has(keyPrefix(node));
    for(const fn of functions)fn.keyRelevant=fn.rules.length>0;
    for(const node of all)if(hasKeyPrefix(node)&&scopes.get(node)?.fn)scopes.get(node).fn.keyRelevant=true;
    for(const call of all)if(call.type==='CallExpression') {
        const fn=fnFor(call.callee,scopes.get(call));if(fn?.keyRelevant)fn.domains=fn.node.params.map(()=>[]);
    }
    for(let round=0;round<12;round++) {
        let changed=false;
        const domains=new Map();
        for(const call of all)if(call.type==='CallExpression') {
            const fn=fnFor(call.callee,scopes.get(call));if(!fn?.keyRelevant)continue;
            const target=domains.get(fn)||fn.node.params.map(()=>[]);domains.set(fn,target);
            fn.node.params.forEach((param,index)=>{target[index].push(...(call.arguments[index]?values(call.arguments[index],scopes.get(call)):
                param.type==='AssignmentPattern'?values(param.right,fn.scope):[WILD]));});
        }
        for(const [fn,options] of domains){const domain=options.map(unique);if(JSON.stringify(domain)!==JSON.stringify(fn.domains)){fn.domains=domain;changed=true;}}
        if(!changed)break;
    }
    function emit(pattern,node,kind) {
        const evidence={file,line:node.loc.start.line,pattern,kind,expression:code.slice(node.start,node.end)};
        if(/@\d+@/.test(pattern)){forwarders.push(evidence);return;}
        if(pattern.includes(WILD)) {if(pattern!==WILD)families.push(evidence);else forwarders.push(evidence);}
        else if(pattern&&!pattern.endsWith('.'))references.push({...evidence,key:pattern});
    }
    for(const node of all) {
        if(node.type==='Literal'&&typeof node.value==='string'&&keys.has(node.value))emit(node.value,node,'literal-map-or-argument');
        // Error-code maps and constants are passed to translation helpers later.
        // A composed exact known key is evidence even outside an immediate t().
        if(hasKeyPrefix(node))
            for(const value of values(node,scopes.get(node)))
                if(keys.has(value)||value.includes(WILD)&&value!==WILD&&!scopes.get(node)?.fn?.rules.length)
                    emit(value,node,'composed-key-map');
        if(node.type==='CallExpression')for(const rule of rules(node.callee,scopes.get(node))) {
            const scope=scopes.get(node),fn=scope.fn;
            const formal=fn?new Map([[fn,fn.node.params.map((_,index)=>[`@${index}@`])]]):new Map();
            for(const pattern of applied(rule,node,scope,formal))emit(pattern,node,'translation-call');
        }
        if(node.type==='Literal'&&typeof node.value==='string'||node.type==='TemplateLiteral') {
            const text=node.type==='Literal'?node.value:node.quasis.map(part=>part.value.cooked??part.value.raw).join('*');
            for(const match of text.matchAll(/data-i18n(?:-placeholder|-title|-aria-label|-label|-data-label)?\s*=\s*["']([^"']+)["']/g))
                emit(match[1],node,'embedded-html');
            for(const match of text.matchAll(/data-account-text\s*=\s*["']([^"']+)["']/g))emit('account.'+match[1],node,'account-dom-binding');
        }
    }
    const dedupe=items=>[...new Map(items.map(item=>[JSON.stringify(item),item])).values()];
    return {references:dedupe(references),families:dedupe(families),forwarders:dedupe(forwarders),errors:exceededLimit?
        [{file,line:1,error:'Static string domain exceeds 512 choices; review before removing keys.'}]:[]};
}
module.exports={analyzeSource};
if(require.main===module) {
    const fs=require('node:fs'),input=JSON.parse(fs.readFileSync(0,'utf8'));
    const keys=new Set(input.keys),result=input.files.map(file=>analyzeSource(fs.readFileSync(file.path,'utf8'),file.relative,keys,input.domBindings||{}));
    process.stdout.write(JSON.stringify(result));
}
