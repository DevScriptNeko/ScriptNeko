'use strict';
const {defineConfig}=require('@playwright/test');

// The isolated DOM fixture aborts network requests and never opens user data.
module.exports=defineConfig({
    testDir:'.',testMatch:['test_editor_character_gender_ui.cjs','test_character_gender_popup_ui.cjs'],workers:1,fullyParallel:false,retries:0,timeout:30000,
    outputDir:'../.artifacts/editor-character-gender',reporter:[['list']],
    use:{headless:true,trace:'retain-on-failure',screenshot:'only-on-failure'},
    projects:[{name:'chromium',use:{browserName:'chromium'}}]
});
