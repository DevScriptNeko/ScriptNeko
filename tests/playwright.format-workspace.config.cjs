'use strict';
const {defineConfig}=require('@playwright/test');
const path=require('node:path');
const root=path.resolve(__dirname,'..'),port=20324;
process.env.SCRIPTNEKO_V3_UI_ORIGIN='http://127.0.0.1:'+port;
const python=path.join(root,process.platform==='win32'?'.venv/Scripts/python.exe':'.venv/bin/python');
module.exports=defineConfig({
    testDir:__dirname,testMatch:['test_format_workspace_ui.cjs','test_recipe_sources_ui.cjs','test_spreadsheet_workspace_ui.cjs'],
    fullyParallel:false,workers:1,retries:0,timeout:60000,reporter:'list',
    outputDir:path.join(root,'.artifacts/format-workspace'),
    use:{headless:true,browserName:'chromium',trace:'retain-on-failure',screenshot:'only-on-failure'},
    webServer:{command:'"'+python+'" tests/edit_preview.py --port '+port,cwd:root,
        url:process.env.SCRIPTNEKO_V3_UI_ORIGIN+'/__fixture_health',reuseExistingServer:false,
        timeout:60000,stdout:'ignore',stderr:'ignore'},
});
