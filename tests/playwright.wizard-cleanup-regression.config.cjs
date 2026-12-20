'use strict';
const {defineConfig}=require('@playwright/test'),path=require('node:path');
const root=path.resolve(__dirname,'..'),port=20615;
process.env.SCRIPTNEKO_V3_UI_ORIGIN='http://127.0.0.1:'+port;
const python=path.join(root,process.platform==='win32'?'.venv/Scripts/python.exe':'.venv/bin/python');
module.exports=defineConfig({testDir:__dirname,
 testMatch:['test_wizard_step2_neon_ui.cjs','test_default_prompt_preset_ui.cjs','test_project_links_ui.cjs','test_v3_project_cards_ui.cjs'],
 grep:/confirmed installed recipe|manual plain imports|empty library|wizard instructions expose|project default preset|wizard link and tunnel|project cards share real progress/,
 workers:1,retries:0,timeout:60000,reporter:[['list'],['json',{outputFile:path.join(root,'.artifacts/wizard-cleanup-20261101/regressions/playwright.json')}]],
 outputDir:path.join(root,'.artifacts/wizard-cleanup-20261101/regressions/screenshots'),
 use:{headless:true,browserName:'chromium',trace:'retain-on-failure',screenshot:'only-on-failure'},
 webServer:{command:'"'+python+'" -X utf8 -B tests/game_library_preview.py --port '+port,cwd:root,
 url:process.env.SCRIPTNEKO_V3_UI_ORIGIN+'/__fixture_health',reuseExistingServer:false,timeout:90000,stdout:'ignore',stderr:'ignore'}});
