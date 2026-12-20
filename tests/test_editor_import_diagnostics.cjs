// SPDX-License-Identifier: GPL-3.0-only
const {test}=require('node:test'),assert=require('node:assert/strict');
const fs=require('node:fs'),path=require('node:path');
const {chromium}=require('@playwright/test');
const root=path.resolve(__dirname,'..');

test('import diagnostics localize structured codes, resolve document IDs and deduplicate only repeated display lines',async()=>{
    const browser=await chromium.launch({headless:true});
    try{
        const page=await browser.newPage();
        await page.setContent('<button id="sync-btn"></button><button id="import-review-btn"></button>');
        await page.addScriptTag({path:path.join(root,'static/editor-lifetime.js')});
        await page.addScriptTag({path:path.join(root,'static/editor-imports.js')});
        await page.evaluate(()=>{
            const files=[{file_key:'first.json',document_id:'first'},{file_key:'second.json',document_id:'second'},{file_key:'third.json',document_id:'third'}];
            window.notices=[];window.response={success:true,results:[
                {source:{document_id:'first'},status:'error',code:'invalid',import_code:'format',error:'Document cannot be imported with the selected format recipe'},
                {source:{document_id:'first'},status:'error',code:'invalid',import_code:'format',error:'Duplicate SDK English'},
                {source:{document_id:'second'},status:'error',code:'invalid',import_code:'encoding',error:'Private encoding details'}]};
            const labels={'imports.formatMismatch':'Dokument nie pasuje do wybranego formatu.','imports.formatEncoding':'Nieobsługiwane kodowanie dokumentu.','imports.rejected':'Import odrzucony.','imports.readFailed':'Nie można odczytać dokumentu.','imports.document':'Dokument','imports.chooseRecipe':'Wybierz format dla {file}'};
            window.controller=ScriptNekoEditorImports.create({document,createLifetime:()=>ScriptNekoEditorLifetime.create(),
                request:async path=>path==='/files'?{success:true,files}:window.response,files:()=>[],selectedFileKey:()=>files[0].file_key,
                navigationToken:()=>'',selectionKey:()=>'',refreshSelection:async()=>{},toast:(message)=>notices.push(message),t:(key,values={})=>(labels[key]||key).replace('{file}',values.file||''),confirm:()=>true});
        });
        await page.evaluate(()=>controller.startupSync());
        assert.deepEqual(await page.evaluate(()=>notices),['first.json: Dokument nie pasuje do wybranego formatu.\nsecond.json: Nieobsługiwane kodowanie dokumentu.']);
        await page.evaluate(()=>{notices.length=0;response={success:true,results:Array.from({length:3},()=>({status:'error',import_code:'__proto__',error:'Private SDK English'}))};});
        await page.evaluate(()=>controller.startupSync());
        assert.deepEqual(await page.evaluate(()=>notices),['Dokument: Import odrzucony.']);
        await page.evaluate(()=>{notices.length=0;response={success:true,results:[{source:{document_id:'first'},status:'error',code:'ambiguous_recipe',error:'Choose a format recipe'},{status:'synchronized'},{status:'synchronized'}]};});
        await page.evaluate(()=>controller.startupSync());
        assert.deepEqual(await page.evaluate(()=>notices),['Wybierz format dla first.json']);
        await page.evaluate(()=>{notices.length=0;response={success:false,current:{import_code:'encoding'},error:'Raw English'};});
        await page.evaluate(()=>controller.openReview());
        assert.deepEqual(await page.evaluate(()=>notices),['Nieobsługiwane kodowanie dokumentu.']);
    }finally{await browser.close();}
});

test('wizard source cards stretch equally on desktop and retain natural mobile height',async()=>{
    const browser=await chromium.launch({headless:true});
    try{
        const page=await browser.newPage();
        await page.setViewportSize({width:1280,height:900});
        await page.setContent('<html class="neko-base"><body><div class="sn-wizard-source-grid"><dialog open class="sn-game-library sn-game-library-inline"><h2>Installed games</h2><p>Short source choice</p></dialog><section class="sn-wizard-manual-panel"><h2>Add files manually</h2><p>Folder, files, or ZIP</p><div style="height:320px">Owned upload fixture</div></section></div></body></html>');
        await page.addStyleTag({path:path.join(root,'appearance/neko/theme.css')});
        const bounds=()=>page.locator('.sn-wizard-source-grid > :is(dialog,section)').evaluateAll(nodes=>nodes.map(node=>({height:node.getBoundingClientRect().height,top:node.getBoundingClientRect().top})));
        let result=await bounds();assert.ok(Math.abs(result[0].height-result[1].height)<1);assert.equal(result[0].top,result[1].top);
        const cards=page.locator('.sn-wizard-source-grid > :is(dialog,section)');
        const gridWidth=await page.locator('.sn-wizard-source-grid').evaluate(node=>node.getBoundingClientRect().width);
        for(const index of [0,1]){
            await cards.nth(index).evaluate(node=>node.hidden=true);
            assert.equal(await cards.nth(index).isVisible(),false);
            assert.equal(await cards.nth(1-index).evaluate(node=>node.getBoundingClientRect().width),gridWidth);
            await cards.nth(index).evaluate(node=>node.hidden=false);
        }
        await page.setViewportSize({width:390,height:844});result=await bounds();
        assert.ok(result[1].top>result[0].top);assert.ok(result[1].height>result[0].height);
    }finally{await browser.close();}
});
