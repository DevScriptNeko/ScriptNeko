'use strict';
const {defineConfig}=require('@playwright/test');
const path=require('node:path');
const root=path.resolve(__dirname,'..'),port=20323;
process.env.SCRIPTNEKO_V3_UI_ORIGIN='http://127.0.0.1:'+port;
const python=path.join(root,process.platform==='win32'?'.venv/Scripts/python.exe':'.venv/bin/python');
module.exports=defineConfig({testDir:__dirname,
    testMatch:['test_v3_configuration_ui.cjs','test_project_settings_ui.cjs','test_v3_settings_layout_ui.cjs','test_wizard_languages_ui.cjs'],
    grep:/project language pickers|project settings save a real CAS|member roles use|settings keyboard: validation|Settings sections retain|source and target search/,
    workers:1,retries:0,timeout:60000,outputDir:path.join(root,'.artifacts/project-language-settings-20261010/playwright'),reporter:[['list']],
    use:{headless:true,trace:'retain-on-failure',screenshot:'only-on-failure'},projects:[{name:'chromium',use:{browserName:'chromium'}}],
    webServer:{command:'"'+python+'" tests/edit_preview.py --port '+port,cwd:root,url:process.env.SCRIPTNEKO_V3_UI_ORIGIN+'/__fixture_health',
        reuseExistingServer:false,timeout:60000,stdout:'ignore',stderr:'ignore'}});
