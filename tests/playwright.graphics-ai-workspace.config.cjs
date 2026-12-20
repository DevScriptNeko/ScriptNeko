'use strict';
const path=require('node:path');
const {defineConfig}=require('@playwright/test');
const root=path.resolve(__dirname,'..'),port=20532;
const python=path.join(root,process.platform==='win32'?'.venv/Scripts/python.exe':'.venv/bin/python');
process.env.SCRIPTNEKO_V3_UI_ORIGIN='http://127.0.0.1:'+port;
module.exports=defineConfig({testDir:__dirname,testMatch:['test_graphics_ai_workspace_ui.cjs'],
    workers:1,retries:0,timeout:60000,outputDir:path.join(root,'.artifacts/graphics-ai-workspace'),
    use:{headless:true,trace:'retain-on-failure',screenshot:'only-on-failure'},
    webServer:{command:'"'+python+'" tests/graphics_preview.py --port '+port,cwd:root,
        url:process.env.SCRIPTNEKO_V3_UI_ORIGIN+'/__fixture_health',reuseExistingServer:false,timeout:60000,stdout:'ignore',stderr:'pipe'}});
