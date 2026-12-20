'use strict';
const base=require('./playwright.task-list.config.cjs');
module.exports={
    ...base,
    testMatch:['test_tasks_compact_list_ui.cjs','test_tasks_list_ui.cjs'],
    timeout:120000,
    outputDir:'../.artifacts/task-list-compact',
    reporter:[['list'],['json',{outputFile:require('node:path').resolve(__dirname,'../.artifacts/task-list-compact/report.json')}]],
    webServer:{...base.webServer,timeout:180000}
};
