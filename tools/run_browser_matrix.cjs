/* Run each engine against a new pair of fixture servers and temporary databases. */
'use strict';
const {spawn}=require('node:child_process');
const path=require('node:path');

const browsers=['chromium','firefox','webkit'];
function invocation(browser,args,environment=process.env){
  const forwarded=[];
  let output=path.resolve('.artifacts/browser-matrix');
  for(let index=0;index<args.length;index++){
    const argument=args[index];
    if(argument==='--browser'||argument.startsWith('--browser='))throw Error('Use test:ui for one engine; test:ui:matrix always runs all three.');
    if(argument==='--output'){
      const value=args[++index];
      if(!value||value.startsWith('--'))throw Error('--output requires a directory.');
      output=path.resolve(value);
    }else if(argument.startsWith('--output=')){
      const value=argument.slice('--output='.length);
      if(!value)throw Error('--output requires a directory.');
      output=path.resolve(value);
    }else if(argument!=='--')forwarded.push(argument);
  }
  return {args:[require.resolve('@playwright/test/cli'),'test',...forwarded,
    '--browser='+browser,'--output='+path.join(output,browser)],
    env:{...environment,PLAYWRIGHT_JSON_OUTPUT_NAME:path.join(output,browser+'.json'),
      PLAYWRIGHT_HTML_OUTPUT_DIR:path.join(output,browser+'-html')}};
}

async function main(args=process.argv.slice(2)){
  // Validate every invocation before starting the first fixture process.
  const commands=browsers.map(browser=>({browser,...invocation(browser,args)}));
  let failed=false;
  for(const command of commands){
    process.stdout.write('\nFresh fixture run: '+command.browser+'\n');
    const result=await new Promise((resolve,reject)=>{
      const child=spawn(process.execPath,command.args,{env:command.env,stdio:'inherit'});
      child.once('error',reject);
      child.once('exit',(code,signal)=>resolve({code,signal}));
    });
    // An interrupted engine is an interrupted matrix, not permission to start another.
    if(result.signal)return 1;
    if(result.code!==0)failed=true;
  }
  return failed?1:0;
}

module.exports={invocation,main};
if(require.main===module)main().then(code=>{process.exitCode=code;},error=>{
  process.stderr.write(error.message+'\n');process.exitCode=1;
});
