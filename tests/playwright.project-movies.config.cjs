// SPDX-License-Identifier: GPL-3.0-only
'use strict';
const {defineConfig} = require('@playwright/test');
const path = require('node:path');
const root = path.resolve(__dirname, '..');
const port = 20783;
const origin = process.env.SCRIPTNEKO_V3_UI_ORIGIN = 'http://127.0.0.1:' + port;
const python = path.join(root, process.platform === 'win32' ? '.venv/Scripts/python.exe' : '.venv/bin/python');
const executablePath = process.env.SCRIPTNEKO_CHROMIUM_PATH;
module.exports = defineConfig({
  testDir: __dirname,
  testMatch: ['test_project_movies_ui.cjs'],
  outputDir: path.join(root, '.artifacts/project-movies-gui/playwright'),
  workers: 1,
  retries: 0,
  timeout: 90000,
  expect: {timeout: 10000},
  reporter: [['list'], ['json', {outputFile: path.join(root, '.artifacts/project-movies-ui-results.json')}]],
  use: {
    headless: true,
    trace: 'retain-on-failure',
    screenshot: 'only-on-failure',
    launchOptions: executablePath ? {executablePath} : {}
  },
  projects: [{name: 'chromium', use: {browserName: 'chromium'}}],
  webServer: {
    command: '"' + python + '" tests/graphics_preview.py --empty-plugins --port ' + port,
    cwd: root,
    url: origin + '/__fixture_health',
    reuseExistingServer: false,
    timeout: 120000,
    stderr: 'ignore'
  }
});
