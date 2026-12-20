'use strict';
const {defineConfig}=require('@playwright/test');
const path=require('node:path');
const root=path.resolve(__dirname,'..'),port=20404;
process.env.SCRIPTNEKO_V3_UI_ORIGIN='http://127.0.0.1:'+port;
const python=path.join(root,process.platform==='win32'?'.venv/Scripts/python.exe':'.venv/bin/python');
module.exports=defineConfig({testDir:__dirname,testMatch:['test_project_graphics_ui.cjs'],workers:1,retries:0,timeout:60000,
 outputDir:path.join(root,'.artifacts/project-graphics-gui/playwright'),reporter:[['list'],['json',{outputFile:path.join(root,'.artifacts/project-graphics-ui-results.json')}]],
 use:{headless:true,trace:'retain-on-failure',screenshot:'only-on-failure'},projects:[{name:'chromium',use:{browserName:'chromium'}}],
 webServer:{command:'"'+python+'" tests/graphics_preview.py --port '+port,cwd:root,
 url:process.env.SCRIPTNEKO_V3_UI_ORIGIN+'/__fixture_health',reuseExistingServer:false,timeout:60000,stdout:'ignore',stderr:'ignore'}});
