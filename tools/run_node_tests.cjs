/* Node suites are discovered by framework, never by an incomplete hand list. */
'use strict';
const {spawn}=require('node:child_process');
const path=require('node:path');
const {discover}=require('./test_inventory.cjs');
const root=path.resolve(__dirname,'..');
const args=process.argv.slice(2);
// Some Node suites drive real Chromium instances. CPU-count parallelism can
// exhaust a desktop host's memory; callers may explicitly choose another limit.
const concurrency=args.some(value=>value==='--test-concurrency'||value.startsWith('--test-concurrency='))?[]:['--test-concurrency=2'];
const child=spawn(process.execPath,['--test','--test-timeout=600000',...concurrency,...args,...discover(root).node],{cwd:root,env:process.env,stdio:'inherit'});
child.once('error',error=>{process.stderr.write(error.message+'\n');process.exitCode=1;});
child.once('exit',(code,signal)=>{process.exitCode=code??1;if(signal)process.stderr.write('Node tests interrupted by '+signal+'\n');});
