"use strict";
const path=require('node:path');
const {defineConfig}=require('@playwright/test');
const ROOT=__dirname, origin='http://127.0.0.1:20586';
const artifacts=process.env.SCRIPTNEKO_SETUP_UI_ARTIFACTS||'.artifacts/first-run-browser-20261025';
process.env.SCRIPTNEKO_SETUP_UI_ORIGIN=origin;
const python=path.join(ROOT,process.platform==='win32'?'.venv/Scripts/python.exe':'.venv/bin/python');
module.exports=defineConfig({testDir:'./tests',testMatch:'test_installation_setup_ui.cjs',fullyParallel:false,workers:1,retries:0,timeout:240000,
 outputDir:artifacts+'/ui-results',reporter:[['list'],['json',{outputFile:artifacts+'/ui-report.json'}]],
 projects:[{name:'chromium',use:{browserName:'chromium'}}],use:{headless:true,trace:'retain-on-failure',screenshot:'only-on-failure'},
 webServer:{cwd:ROOT,command:'"'+python+'" tests/installation_setup_preview.py --port 20586',url:origin+'/__setup_fixture',reuseExistingServer:false,timeout:60000,stdout:'ignore',stderr:'pipe'}});
