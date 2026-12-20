'use strict';
const {defineConfig}=require('@playwright/test');
const path=require('node:path'),root=path.resolve(__dirname,'..'),port=20431;
const python=path.join(root,process.platform==='win32'?'.venv/Scripts/python.exe':'.venv/bin/python');
process.env.SCRIPTNEKO_V3_UI_ORIGIN='http://127.0.0.1:'+port;
module.exports=defineConfig({
    testDir:'.',testMatch:['test_workspace_style_regressions_ui.cjs','test_tasks_compact_list_ui.cjs','test_v3_statistics_ui.cjs'],
    grep:/appearance file inputs|editor secondary actions|statistics align|task filters keep|task count uses|seven contextual tasks|compact task filters|compact statistics keep/,
    workers:1,retries:0,timeout:120000,outputDir:'../.artifacts/workspace-style-20261021/results',
    reporter:[['list'],['json',{outputFile:require('node:path').resolve(__dirname,'../.artifacts/workspace-style-20261021/report.json')}]],
    use:{headless:true,trace:'retain-on-failure',screenshot:'only-on-failure'},projects:[{name:'chromium',use:{browserName:'chromium'}}],
    webServer:{command:'"'+python+'" tests/edit_preview.py --port '+port,cwd:root,
        url:process.env.SCRIPTNEKO_V3_UI_ORIGIN+'/__fixture_health',reuseExistingServer:false,
        timeout:60000,stdout:'ignore',stderr:'pipe'}
});
