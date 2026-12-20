'use strict';
const {defineConfig}=require('@playwright/test');
const path=require('node:path');
const root=path.resolve(__dirname,'..');
const port=20322;
process.env.SCRIPTNEKO_V3_UI_ORIGIN='http://127.0.0.1:'+port;
const python=path.join(root,process.platform==='win32'?'.venv/Scripts/python.exe':'.venv/bin/python');
module.exports=defineConfig({
    testDir:__dirname,
    testMatch:['test_global_settings_ui.cjs','test_plugin_settings_ui.cjs','test_settings_design_ui.cjs','test_settings_account_dialog_ui.cjs','test_v3_workspace_ui.cjs','test_admin_workflows_ui.cjs'],
    fullyParallel:false,workers:1,retries:0,timeout:60000,
    outputDir:path.join(root,'.artifacts/settings-regroup'),reporter:[['list']],
    use:{headless:true,trace:'retain-on-failure',screenshot:'only-on-failure'},
    projects:[{name:'chromium',testIgnore:['test_v3_workspace_ui.cjs','test_admin_workflows_ui.cjs'],use:{browserName:'chromium'}},
        {name:'workspace-settings',testMatch:'test_v3_workspace_ui.cjs',grep:/projects open the editor; full global settings/,use:{browserName:'chromium'}},
        {name:'formats-keyboard',testMatch:'test_admin_workflows_ui.cjs',grep:/recipe keyboard: Escape restores its launcher/,use:{browserName:'chromium'}}],
    // edit_preview creates disposable data, themes and plugins in temp dirs.
    webServer:{command:'"'+python+'" tests/edit_preview.py --port '+port,cwd:root,
        url:process.env.SCRIPTNEKO_V3_UI_ORIGIN+'/__fixture_health',reuseExistingServer:false,
        timeout:60000,stdout:'ignore',stderr:'ignore'}
});
