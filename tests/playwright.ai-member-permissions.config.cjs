'use strict';
const {defineConfig}=require('@playwright/test'),path=require('node:path');
const workspace=path.resolve(__dirname,'..'),port=20396;
process.env.SCRIPTNEKO_V3_UI_ORIGIN='http://127.0.0.1:'+port;
const python=path.join(workspace,process.platform==='win32'?'.venv/Scripts/python.exe':'.venv/bin/python');
module.exports=defineConfig({testDir:'.',testMatch:['test_ai_member_permissions_ui.cjs'],workers:1,retries:0,timeout:90000,
 outputDir:'../.artifacts/ai-member-permissions-ui',reporter:[['list'],['json',{outputFile:path.join(workspace,'.artifacts','ai-member-permissions-ui-acceptance.json')}]],use:{headless:true,trace:'retain-on-failure',screenshot:'only-on-failure'},
 webServer:{cwd:workspace,command:'"'+python+'" tests/edit_preview.py --port '+port,url:process.env.SCRIPTNEKO_V3_UI_ORIGIN+'/__fixture_health',reuseExistingServer:false,timeout:60000,stdout:'ignore',stderr:'ignore'}});
