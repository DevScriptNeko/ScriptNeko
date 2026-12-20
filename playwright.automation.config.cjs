'use strict';
const {defineConfig}=require('@playwright/test');
const path=require('node:path');const port=20590;process.env.SCRIPTNEKO_V3_UI_ORIGIN='http://127.0.0.1:'+port;
module.exports=defineConfig({testDir:'./tests',testMatch:'test_project_automation_ui.cjs',workers:1,retries:0,timeout:90000,fullyParallel:false,
 outputDir:'.artifacts/madman-ui-20261026/results',reporter:[['list'],['json',{outputFile:'.artifacts/madman-ui-20261026/report.json'}]],
 use:{headless:true,viewport:{width:1440,height:941},trace:'retain-on-failure',screenshot:'only-on-failure'},projects:[{name:'chromium',use:{browserName:'chromium'}}],
 webServer:{command:'"'+path.join(__dirname,process.platform==='win32'?'.venv/Scripts/python.exe':'.venv/bin/python')+'" tests/project_automation_preview.py --port '+port,url:process.env.SCRIPTNEKO_V3_UI_ORIGIN+'/__fixture_health',reuseExistingServer:false,timeout:60000,stdout:'ignore',stderr:'pipe'}});