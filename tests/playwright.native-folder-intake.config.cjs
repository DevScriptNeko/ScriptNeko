'use strict';
const {defineConfig}=require('@playwright/test'),path=require('node:path');
const root=path.resolve(__dirname,'..'),port=20378;
process.env.SCRIPTNEKO_NATIVE_FOLDER_INTAKE_ORIGIN='http://127.0.0.1:'+port;
const python=path.join(root,process.platform==='win32'?'.venv/Scripts/python.exe':'.venv/bin/python');
module.exports=defineConfig({testDir:__dirname,testMatch:['test_native_folder_intake_ui.cjs'],workers:1,retries:0,
 timeout:45000,reporter:'list',outputDir:path.join(root,'.artifacts/native-folder-intake-ui/playwright'),
 use:{headless:true,browserName:'chromium',trace:'retain-on-failure',screenshot:'only-on-failure'},
 webServer:{command:'"'+python+'" tests/edit_preview.py --port '+port,cwd:root,
  url:process.env.SCRIPTNEKO_NATIVE_FOLDER_INTAKE_ORIGIN+'/__fixture_health',reuseExistingServer:false,
  timeout:60000,stdout:'ignore',stderr:'ignore'}});
