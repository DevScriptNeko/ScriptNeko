'use strict';
const {defineConfig}=require('@playwright/test');
const path=require('node:path');
const root=path.resolve(__dirname,'..'),port=20328;
process.env.SCRIPTNEKO_V3_UI_ORIGIN='http://127.0.0.1:'+port;
const python=path.join(root,process.platform==='win32'?'.venv/Scripts/python.exe':'.venv/bin/python');
module.exports=defineConfig({
    testDir:__dirname,testMatch:['test_translation_subtabs_ui.cjs','test_v3_home_presentation_ui.cjs','test_queue_controls_ui.cjs','test_queue_starts_ui.cjs','test_settings_design_ui.cjs'],
    fullyParallel:false,workers:1,retries:0,timeout:60000,reporter:'list',outputDir:path.join(root,'.artifacts/ui-wizard-formats-20261008/root-ui'),
    use:{headless:true,browserName:'chromium',trace:'retain-on-failure',screenshot:'only-on-failure'},
    webServer:{command:'"'+python+'" tests/edit_preview.py --port '+port,cwd:root,url:process.env.SCRIPTNEKO_V3_UI_ORIGIN+'/__fixture_health',reuseExistingServer:false,timeout:60000,stdout:'ignore',stderr:'ignore'},
});
