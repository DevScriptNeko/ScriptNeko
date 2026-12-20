/* Keep framework discovery and browser fixture coverage explicit. */
'use strict';
const fs=require('node:fs');
const path=require('node:path');
const acorn=require('acorn');

function references(source) {
    const tree=acorn.parse(source,{ecmaVersion:'latest',sourceType:'script',allowHashBang:true});
    const result=[];
    let playwrightTestBinding=false;
    function walk(node,parent) {
        if(!node || typeof node!=='object')return;
        if(node.type==='CallExpression' && node.callee?.type==='Identifier' && node.callee.name==='require') {
            const argument=node.arguments[0];
            if(node.arguments.length===1 && argument?.type==='Literal' && typeof argument.value==='string') {
                result.push(argument.value);
                if(argument.value==='@playwright/test' && (
                    (parent?.type==='VariableDeclarator' && parent.id.type==='ObjectPattern' && parent.id.properties.some(property=>(property.key?.name||property.key?.value)==='test')) ||
                    (parent?.type==='MemberExpression' && (parent.property.name||parent.property.value)==='test')
                ))playwrightTestBinding=true;
            }
        }
        for(const value of Object.values(node))if(Array.isArray(value))value.forEach(child=>walk(child,node));else if(value && typeof value==='object')walk(value,node);
    }
    walk(tree);return {requests:result,playwrightTestBinding};
}

function imports(source) {return references(source).requests;}

function discover(root) {
    const directory=path.join(root,'tests'),cache=new Map();
    function frameworks(filename,visiting=new Set()) {
        if(cache.has(filename))return cache.get(filename);
        if(visiting.has(filename))return new Set();
        const next=new Set(visiting);next.add(filename);
        const result=new Set();
        const {requests,playwrightTestBinding}=references(fs.readFileSync(filename,'utf8'));
        // Node suites also import Playwright's browser driver and expect helper.
        // Their explicit node:test owner takes precedence over library imports.
        const nodeOwner=requests.includes('node:test');
        for(const request of requests) {
            if(request==='node:test')result.add('node');
            else if(request==='@playwright/test' && (!nodeOwner || playwrightTestBinding))result.add('playwright');
            else if(request.startsWith('.')) {
                let resolved=path.resolve(path.dirname(filename),request);
                if(!path.extname(resolved))resolved+='.cjs';
                if(resolved.startsWith(directory+path.sep) && fs.existsSync(resolved))for(const framework of frameworks(resolved,next))result.add(framework);
            }
        }
        cache.set(filename,result);return result;
    }
    const node=[],playwright=[];
    for(const name of fs.readdirSync(directory).filter(name=>/^test.*\.cjs$/.test(name)).sort()) {
        const found=frameworks(path.join(directory,name));
        if(found.size!==1)throw Error(name+': expected one test framework, found '+[...found].join(', '));
        (found.has('node')?node:playwright).push('tests/'+name);
    }
    return {node,playwright};
}

function configurations(root) {
    const paths=fs.readdirSync(root).filter(name=>/^playwright(?:\.[\w-]+)*\.config\.cjs$/.test(name)).sort();
    for(const directory of ['tests','tools'])for(const name of fs.readdirSync(path.join(root,directory))) {
        if((directory==='tests'?/^playwright.*\.config\.cjs$/:/^[\w-]+\.config\.cjs$/).test(name))paths.push(directory+'/'+name);
    }
    return paths.filter(filename=>fs.existsSync(path.join(root,filename)));
}

function fileMatcher(patterns) {
    const matches=[patterns].flat().map(pattern=>{
        if(pattern instanceof RegExp) {
            const regex=new RegExp(pattern);
            return absolute=>{
                regex.lastIndex=0;
                if(regex.test(absolute))return true;
                regex.lastIndex=0;
                return path.sep!=='/' && regex.test(absolute.split(path.sep).join('/'));
            };
        }
        const lower=pattern.toLowerCase();
        if(/^[\w.-]+$/.test(lower))return absolute=>path.basename(absolute).toLowerCase()===lower;
        // Node's ** skips dot directories. Also match the repository-relative
        // suffix so a hidden parent of the checkout doesn't hide all tests.
        const glob=lower.startsWith('**/')?lower:'**/'+lower;
        return (absolute,file)=>path.matchesGlob(file.toLowerCase(),glob) || path.matchesGlob(absolute.toLowerCase(),glob);
    });
    return (absolute,file)=>matches.some(match=>match(absolute,file));
}

function projectMatcher(base,config,project) {
    const directory=path.resolve(base,project.testDir??config.testDir??'.');
    const include=fileMatcher(project.testMatch??config.testMatch??'**/*.@(spec|test).?(c|m)[jt]s?(x)');
    const ignore=fileMatcher(project.testIgnore??config.testIgnore??[]);
    return (absolute,file)=>{
        const relative=path.relative(directory,absolute);
        return relative!=='..' && !relative.startsWith('..'+path.sep) && !path.isAbsolute(relative)
            && include(absolute,file) && !ignore(absolute,file);
    };
}

function check(root) {
    root=path.resolve(root);
    const inventory=discover(root),covered=new Set(),configs=[];
    const before={...process.env};
    try {
        for(const filename of configurations(root)) {
            const location=path.join(root,filename);
            const config=require(location);
            // Top-level options are defaults, not a separate project.
            const projects=(config.projects??[{}]).map(project=>projectMatcher(path.dirname(location),config,project));
            const files=inventory.playwright.filter(file=>{
                const absolute=path.join(root,file);
                return projects.some(matches=>matches(absolute,file));
            });
            files.forEach(file=>covered.add(file));configs.push({path:filename,files});
        }
    }finally {
        for(const name of Object.keys(process.env))if(!(name in before))delete process.env[name];
        Object.assign(process.env,before);
    }
    const missing=inventory.playwright.filter(file=>!covered.has(file));
    if(missing.length)throw Error('Browser tests without a fixture configuration:\n'+missing.join('\n'));
    return {...inventory,configs};
}

module.exports={imports,discover,check};
if(require.main===module) {
    try {
        const result=check(path.resolve(__dirname,'..'));
        process.stdout.write(JSON.stringify(result,null,2)+'\n');
    }catch(error){process.stderr.write(error.message+'\n');process.exitCode=1;}
}
