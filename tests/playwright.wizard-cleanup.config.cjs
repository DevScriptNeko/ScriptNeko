'use strict';
const {defineConfig}=require('@playwright/test'),path=require('node:path');
const root=path.resolve(__dirname,'..'),port=20614;
process.env.SCRIPTNEKO_V3_UI_ORIGIN='http://127.0.0.1:'+port;
const python=path.join(root,process.platform==='win32'?'.venv/Scripts/python.exe':'.venv/bin/python');
module.exports=defineConfig({testDir:__dirname,testMatch:'test_wizard_cleanup_ui.cjs',workers:1,retries:0,timeout:60000,
 reporter:[['list'],['json',{outputFile:path.join(root,'.artifacts/wizard-cleanup-20261101/r2/playwright.json')}]],
 outputDir:path.join(root,'.artifacts/wizard-cleanup-20261101/r2/screenshots'),
 use:{headless:true,trace:'retain-on-failure',screenshot:'only-on-failure'},
 projects:['chromium','firefox','webkit'].map(browserName=>({name:browserName,use:{browserName}})),
 webServer:{command:'"'+python+'" -X utf8 -B tests/game_library_preview.py --port '+port,cwd:root,
 url:process.env.SCRIPTNEKO_V3_UI_ORIGIN+'/__fixture_health',reuseExistingServer:false,timeout:90000,stdout:'ignore',stderr:'ignore'}});
