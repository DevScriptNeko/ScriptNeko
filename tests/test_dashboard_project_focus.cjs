'use strict';
const {test,before,after}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const acorn=require('acorn');
const {chromium}=require('@playwright/test');

// Exercise the actual dashboard projection function with native browser focus
// and DOM replacement; the app's HTTP and unrelated presenters are not needed.
const source=fs.readFileSync(path.join(__dirname,'../static/script.js'),'utf8');
const parsed=acorn.parse(source,{ecmaVersion:'latest',sourceType:'script'});
const declaration=parsed.body.find(node=>node.type==='FunctionDeclaration'&&node.id?.name==='renderDashboardProjection');
assert.ok(declaration,'dashboard projection entry point exists');
const production=source.slice(declaration.start,declaration.end);
const a='a'.repeat(32),b='b'.repeat(32);
let browser;
before(async()=>{browser=await chromium.launch({headless:true});});
after(async()=>{await browser?.close();});

async function fixture(kind='link') {
    const page=await browser.newPage();
    await page.setContent('<input id="search" aria-label="Search"><div id="cards"></div>');
    await page.addScriptTag({content:`
        var isProcessingRunning=false,etaStartTime=null,etaStartProgressSum=0,activeMenuId=null;
        var projectActions=new Set(),projectFileFilters=new Map();
        var jobControls={holdFocus:()=>()=>{}};
        function calculateTotalProgressSum(){return 0;}
        function closeFileMenu(){} function updateGlobalButtonUI(){} function updateStatsUI(){}
        function updateActiveTasks(){} function projectListMessage(){} function filterProjectFiles(){} function showFileMenu(){}
        function renderProjects(ids){
            const root=document.getElementById('cards');root.replaceChildren();
            for(const id of ids){
                const card=document.createElement('article');card.className='project-section';card.dataset.projectId=id;
                const trigger=document.createElement(window.fixtureKind==='legacy'?'button':'a');
                if(window.fixtureKind==='legacy')trigger.className='v3-project-open';
                else {trigger.href='/editor/'+id;trigger.dataset.cardEntry='';}
                const caption=document.createElement('span');caption.className='v3-project-open';caption.textContent='Open';
                trigger.append(caption);card.append(trigger);root.append(card);
            }
            if(window.fixtureRenderFocus)document.getElementById(window.fixtureRenderFocus).focus();
            return true;
        }
        ${production}
    `});
    await page.evaluate(({kind,ids})=>{window.fixtureKind=kind;renderProjects(ids);},{kind,ids:[a,b]});
    return page;
}

test('a focused whole-project link survives a reordered polling rebuild with its canonical project identity',async()=>{
    const page=await fixture();
    try {
        const result=await page.evaluate(({a,b})=>{
            const before=document.querySelector('[data-project-id="'+a+'"] a');before.focus();
            renderDashboardProjection({is_processing:false,projects:[b,a]});
            return {tag:document.activeElement.tagName,id:document.activeElement.closest('.project-section')?.dataset.projectId,
                removed:!before.isConnected,entry:document.activeElement.hasAttribute('data-card-entry')};
        },{a,b});
        assert.deepEqual(result,{tag:'A',id:a,removed:true,entry:true});
    } finally {await page.close();}
});

test('a legacy theme project button retains keyboard focus when its card is replaced',async()=>{
    const page=await fixture('legacy');
    try {
        const focused=await page.evaluate(({a,b})=>{
            document.querySelector('[data-project-id="'+b+'"] button').focus();
            renderDashboardProjection({is_processing:false,projects:[b,a]});
            return {tag:document.activeElement.tagName,id:document.activeElement.closest('.project-section')?.dataset.projectId};
        },{a,b});
        assert.deepEqual(focused,{tag:'BUTTON',id:b});
    } finally {await page.close();}
});

test('polling never steals focus from search or another owner and never redirects a removed project to another card',async()=>{
    const page=await fixture();
    try {
        const result=await page.evaluate(({a,b})=>{
            const search=document.getElementById('search');search.focus();
            renderDashboardProjection({is_processing:false,projects:[b,a]});
            const keptSearch=document.activeElement===search;
            document.querySelector('[data-project-id="'+a+'"] a').focus();
            window.fixtureRenderFocus='search';
            renderDashboardProjection({is_processing:false,projects:[a,b]});
            const keptOtherOwner=document.activeElement===search;window.fixtureRenderFocus=null;
            document.querySelector('[data-project-id="'+a+'"] a').focus();
            renderDashboardProjection({is_processing:false,projects:[b]});
            return {keptSearch,keptOtherOwner,removedStaysUnfocused:document.activeElement===document.body};
        },{a,b});
        assert.deepEqual(result,{keptSearch:true,keptOtherOwner:true,removedStaysUnfocused:true});
    } finally {await page.close();}
});
