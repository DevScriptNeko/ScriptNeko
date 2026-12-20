'use strict';
const test=require('node:test'),assert=require('node:assert/strict'),vm=require('node:vm'),fs=require('node:fs'),path=require('node:path');
const source=fs.readFileSync(path.join(__dirname,'../static/editor-devices.js'),'utf8');
async function launcher(lunaPath,exec,folder='Fixture') {
    const nodes=new Map(Object.entries({'launch-luna-path':{value:lunaPath},'launch-luna-exec':{value:exec},'launch-open-overlay':{checked:false},'launch-open-native-overlay':{checked:false}}));
    const downloads=[],preferences=[],requests=[],messages=[];let pendingBlob;
    const document={getElementById:id=>nodes.get(id),querySelector:()=>null,querySelectorAll:()=>[],body:{appendChild(){}},createElement:()=>({click(){downloads.push(pendingBlob);},remove(){}})};
    const context=vm.createContext({Blob,btoa,URL:{createObjectURL(blob){pendingBlob=blob;return 'blob:fixture';},revokeObjectURL(){}}});
    vm.runInContext(source,context);
    const api=context.ScriptNekoEditorDevices.create({document,window:{location:{port:'20378'}},folder,projectId:'a'.repeat(32),serverPython:'C:\\Host%20!\\python.exe',serverAppDir:'C:\\Host%20!\\app',serverDataDir:'C:\\Host%20!\\data',localAllowed:true,
        request:async(...args)=>{requests.push(args);return {success:true,token:'synthetic-launcher-hook-credential',hook_client:'# synthetic hook client'};},readPreference:()=>null,writePreference:(...args)=>preferences.push(args),language:()=> 'en',t:key=>key,toast:(...args)=>messages.push(args),
        createLifetime:()=>({current:()=>true,ticket:()=>()=>true,own:cleanup=>cleanup,listen:()=>()=>{},suspend(){},resume(){},dispose(){}})});
    await api.downloadGameLauncher();return {bats:await Promise.all(downloads.map(blob=>blob.text())),preferences,requests,messages};
}
test('launcher rejects shell metacharacters and control characters before storing preferences or issuing credentials',async()=>{
    for(const [luna,exec] of [['C:\\Game\\LunaTranslator.exe','123&echo AUDIT'],['C:\\Game\\LunaTranslator.exe','123\r\necho AUDIT'],['C:\\Game\\LunaTranslator.exe" & echo AUDIT & "','123'],['C:\\Game\n\\LunaTranslator.exe','123'],['LunaTranslator.exe','123']]) {
        const result=await launcher(luna,exec);assert.equal(result.bats.length,0,JSON.stringify([luna,exec]));assert.equal(result.preferences.length,0);assert.equal(result.requests.length,0);assert.equal(result.messages.length,1);
    }
});
test('launcher encodes Windows path literals and project URL without command expansion',async()=>{
    const result=await launcher('C:\\Game%20! & A\\LunaTranslator.exe','1785603066.5248275_88c8','Folder %20 & 日本語');assert.equal(result.bats.length,1);
    const bat=result.bats[0];assert.ok(bat.includes('setlocal enableextensions DisableDelayedExpansion'));assert.ok(bat.includes('set "LUNA=C:\\Game%%20! & A\\LunaTranslator.exe"'));
    assert.ok(bat.includes('set "PYW=C:\\Host%%20!\\pythonw.exe"'));assert.ok(bat.includes('/editor/Folder%%20%%2520%%20%%26%%20%%E6%%97%%A5%%E6%%9C%%AC%%E8%%AA%%9E/'));
    assert.ok(bat.includes('--Exec "%LUNAEXEC%"'));
    assert.ok(bat.includes('#luna_launch=synthetic-launcher-hook-credential"'));
    assert.equal(JSON.stringify(result.requests),JSON.stringify([['/local-devices/credentials','POST',{scope:'luna-launch'}]]));
});
test('launcher accepts the quoted target of a legitimate Luna shortcut',async()=>{
    const result=await launcher('','"C:\\Program Files\\LunaTranslator.exe" --Exec "1785603066.5248275_88c8"');assert.equal(result.bats.length,1);assert.ok(result.bats[0].includes('set "LUNAEXEC=1785603066.5248275_88c8"'));
});
