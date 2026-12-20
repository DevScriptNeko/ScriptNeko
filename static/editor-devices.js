/* Local device actions own their UI lifetime; credentials remain server-issued. */
(function(root) {
    'use strict';
    /** @param {import('../docs/editor-devices.d.ts').DevicePorts} ports */
    function create({document,window,folder:FOLDER,projectId,serverPython:SERVER_PYTHON,
        serverAppDir:SERVER_APPDIR,serverDataDir:SERVER_DATADIR,localAllowed:LOCAL_OVERLAY_ALLOWED,
        request:projectApi,readPreference:lsGet,writePreference:lsSet,prepareHookSettings,
        spellcheckEnabled,openPiP:toggleOverlay,openStandalone:openStandaloneOverlayWindow,language,t,toast,createLifetime}) {
        const resources=createLifetime();
        /** @type {import('../docs/editor-devices.d.ts').LunaInstallation|null} */ let lunaInstallation=null;
        let installationRead=0,uiMounted=false;
        /** @type {string|null} */ let installationMessage=null;
        /** @type {(() => void)|null} */ let releaseButtons=null;
        /** @param {string} id */
        const byId=id=>/** @type {HTMLInputElement} */(document.getElementById(id));
        function disableButtons() {
            releaseButtons?.();
            const buttons=[...document.querySelectorAll('button[onclick], button[data-editor-action]')]
                .filter(button=>/^(chooseLunaFolder|openSelectedOverlay|launchNativeOverlay|downloadSelfbuildSnippet|revokeLocalCredentials|downloadGameLauncher)\(/.test((button.getAttribute('onclick')||'').replace(/^ScriptNekoEditor\.actions\./,''))
                    || ['chooseLunaFolder','openSelectedOverlay','launchNativeOverlay','downloadSelfbuildSnippet','revokeLocalCredentials','downloadGameLauncher'].includes(button.getAttribute('data-editor-action')||''))
                .map(button=>/** @type {HTMLButtonElement} */(button));
            const disabled=buttons.map(button=>button.disabled);
            buttons.forEach(button=>{button.disabled=true;});
            releaseButtons=resources.own(()=>{buttons.forEach((button,index)=>{button.disabled=disabled[index];});releaseButtons=null;});
        }
async function launchNativeOverlay() {
    closeOverlaySettings();
    if (!LOCAL_OVERLAY_ALLOWED) return toggleOverlay();
    return runLocalDeviceAction(async current => {
        const result = await projectApi('/local-devices/native-launch', 'POST', {language:language()});
        if (!current()) return;
        if (result.success === true) {
            toast(t('hook.nativeOverlayStarted'), 'ok');
        } else {
            toast((t('hook.nativeOverlayFailed')) + ': ' + (result.error || ''), 'err');
        }
    });
}


function openHookSettings() {
    closeOverlaySettings();
    prepareHookSettings();
    const lp = lsGet('launch_luna_path'); if (lp) byId('launch-luna-path').value = lp;
    const le = lsGet('launch_exec'); if (le) byId('launch-luna-exec').value = le;
    const nativeOverlay = LOCAL_OVERLAY_ALLOWED && lsGet('launch_native_overlay') === '1';
    byId('launch-open-native-overlay').checked = nativeOverlay;
    byId('launch-open-overlay').checked = LOCAL_OVERLAY_ALLOWED
        ? (!nativeOverlay && (lsGet('launch_overlay') === '1'||lsGet('launch_standalone_overlay') === '1'))
        : true;
    // Launchers now offer native transparency or browser PiP. Migrate the
    // earlier separate-browser preference without opening an extra window.
    if(lsGet('launch_standalone_overlay')==='1') {
        lsSet('launch_overlay',byId('launch-open-overlay').checked?'1':'0');
        lsSet('launch_standalone_overlay','0');
    }
    if (!LOCAL_OVERLAY_ALLOWED) {
        [
            'overlay-native-btn',
            'launch-native-overlay-row',
        ].forEach(id => { byId(id).style.display = 'none'; });
        setLauncherOverlayMode('pip', true);
    }
    for(const id of ['hook-launcher','luna-manual-setup']) {
        const details=/** @type {HTMLDetailsElement|null} */(document.getElementById(id));
        if(details)details.open=false;
    }
    byId('hook-settings-modal').style.display = 'flex';
    renderLunaInstallation();
    void readLunaInstallation();
}

function renderLunaInstallation() {
    if(!resources.current())return;
    const installed=lunaInstallation?.installed===true;
    const live=document.getElementById('luna-live-options');
    if(live)live.hidden=!installed;
    const save=document.getElementById('luna-save-footer');
    if(save)save.hidden=!installed;
    const path=document.getElementById('luna-folder-path');
    if(path)path.textContent=lunaInstallation?.folder_name||'';
    document.querySelector('.sn-luna-setup')?.classList.toggle('is-installed',installed);
    const heading=document.getElementById('luna-install-heading');
    if(heading){heading.removeAttribute('data-i18n');heading.textContent=t(installed?'hook.redesign.installedTitle':'hook.redesign.setupTitle');}
    const button=/** @type {HTMLButtonElement|null} */(document.getElementById('luna-select-folder'));
    if(button){button.disabled=!LOCAL_OVERLAY_ALLOWED||lunaInstallation?.supported===false||localDeviceActionPending;
        button.textContent=t(installed?'hook.redesign.changeFolder':'hook.compact.chooseFolder');
        button.title=t('hook.compact.changeFolder');}
    const status=document.getElementById('luna-install-status');
    if(status){
        status.removeAttribute('data-i18n');
        const state=lunaInstallation?.state;
        const key=!LOCAL_OVERLAY_ALLOWED||lunaInstallation?.supported===false?'hook.compact.localOnly'
            :installed?'hook.redesign.installedHint'
            :state==='expired'||state==='revoked'?'hook.compact.reconnect'
            :state==='missing'||state==='changed'?'hook.compact.changed':'hook.compact.folderHint';
        status.textContent=installationMessage||t(key);
        status.classList.toggle('is-installed',installed&&!installationMessage);
        const failed=!!installationMessage&&installationMessage!==t('hook.compact.selecting');
        status.classList.toggle('is-error',failed);
        status.setAttribute('role',failed?'alert':'status');
    }
}
/** @param {import('../docs/editor-devices.d.ts').DeviceResult} result */
function acceptLunaInstallation(result) {
    if(result.success!==true||typeof result.installed!=='boolean'||typeof result.supported!=='boolean')return false;
    lunaInstallation={installed:result.installed,supported:result.supported,state:result.state||'unavailable',
        folder_name:typeof result.folder_name==='string'?result.folder_name:null};
    if(typeof result.executable_path==='string'&&result.installed) {
        byId('launch-luna-path').value=result.executable_path;
        lsSet('launch_luna_path',result.executable_path);
    }
    installationMessage=null;renderLunaInstallation();return true;
}
async function readLunaInstallation() {
    if(!LOCAL_OVERLAY_ALLOWED||!resources.current()||localDeviceActionPending)return;
    const read=++installationRead,current=resources.ticket();
    try {
        const result=await projectApi('/local-devices/luna-installation','GET');
        if(!current()||read!==installationRead)return;
        if(!acceptLunaInstallation(result)){
            installationMessage=result.error||t('hook.compact.checkFailed');renderLunaInstallation();
        }
    }catch{
        if(current()&&read===installationRead){installationMessage=t('hook.compact.checkFailed');renderLunaInstallation();}
    }
}
async function chooseLunaFolder() {
    if(!LOCAL_OVERLAY_ALLOWED)return;
    return runLocalDeviceAction(async current=>{
        ++installationRead;
        installationMessage=t('hook.compact.selecting');renderLunaInstallation();
        try {
            // The OS picker can stay open longer than a normal API request.
            // Its Cancel button and server shutdown own that lifetime.
            const result=await projectApi('/local-devices/luna-installation','POST',{}, {timeoutMs:0});
            if(!current())return;
            if(result.cancelled){installationMessage=null;renderLunaInstallation();return;}
            if(!acceptLunaInstallation(result)){
                installationMessage=result.error||t('hook.compact.installFailed');renderLunaInstallation();
            }
        }catch{
            if(current()){installationMessage=t('hook.compact.installFailed');renderLunaInstallation();}
        }
    });
}

function placeOverlaySettings() {
    const menu=document.getElementById('overlay-settings-menu'),trigger=document.getElementById('overlay-quick-btn');
    if(!menu?.matches(':popover-open')||!trigger)return;
    const rect=trigger.getBoundingClientRect(),width=menu.offsetWidth,height=menu.offsetHeight,gap=8;
    menu.style.left=Math.max(gap,Math.min(rect.right-width,window.innerWidth-width-gap))+'px';
    menu.style.top=(rect.bottom+gap+height<=window.innerHeight?rect.bottom+gap:Math.max(gap,rect.top-height-gap))+'px';
}
function openOverlaySettings() {
    if(!resources.current())return;
    closeHookSettings();
    const menu=document.getElementById('overlay-settings-menu');
    if(!menu)return;
    byId('settings-spellcheck-toggle').checked=spellcheckEnabled();
    if(!menu.matches(':popover-open'))menu.showPopover();
    document.getElementById('overlay-quick-btn')?.setAttribute('aria-expanded','true');
    placeOverlaySettings();
    const first=/** @type {HTMLElement|null} */(menu.querySelector('.sn-overlay-menu-options > button:not([hidden]):not([disabled])'));
    first?.focus({preventScroll:true});
}
function closeOverlaySettings() {
    const menu=document.getElementById('overlay-settings-menu');
    const focused=menu?.contains(document.activeElement);
    if(menu?.matches(':popover-open'))menu.hidePopover();
    document.getElementById('overlay-quick-btn')?.setAttribute('aria-expanded','false');
    if(focused)document.getElementById('overlay-quick-btn')?.focus({preventScroll:true});
}
function mountDeviceUI() {
    if(uiMounted||!resources.current())return;
    uiMounted=true;resources.own(()=>{uiMounted=false;});
    const menu=document.getElementById('overlay-settings-menu');
    if(menu)resources.listen(menu,'toggle',()=>{
        document.getElementById('overlay-quick-btn')?.setAttribute('aria-expanded',String(menu.matches(':popover-open')));
    });
    resources.listen(window,'resize',placeOverlaySettings);
    resources.listen(document,'scroll',placeOverlaySettings,{capture:true,passive:true});
    resources.listen(document,'i18n:changed',renderLunaInstallation);
}
mountDeviceUI();

/** @param {'pip'|'standalone'|'native'} mode @param {boolean} checked */
function setLauncherOverlayMode(mode, checked) {
    // Preserve the public action for older themes while using the browser
    // choice instead of the retired launcher-only standalone mode.
    if(mode==='standalone')mode='pip';
    const ids = {
        pip: 'launch-open-overlay',
        native: 'launch-open-native-overlay',
    };
    if (!LOCAL_OVERLAY_ALLOWED) {
        mode = 'pip';
        checked = true;
        byId(ids.pip).checked = true;
    }
    if (checked) {
        Object.entries(ids).forEach(([name, id]) => {
            if (name !== mode) byId(id).checked = false;
        });
    }
    lsSet('launch_overlay', byId(ids.pip).checked ? '1' : '0');
    lsSet('launch_standalone_overlay', '0');
    lsSet('launch_native_overlay', byId(ids.native).checked ? '1' : '0');
}

async function openSelectedOverlay() {
    // This editor action uses the host's verified desktop capability. Launcher
    // preferences belong to the generated game launcher, not this quick button.
    closeOverlaySettings();
    return LOCAL_OVERLAY_ALLOWED ? launchNativeOverlay() : toggleOverlay();
}
function closeHookSettings() {
    byId('hook-settings-modal').style.display = 'none';
}

let localDeviceActionPending = false;
/** @param {(current: () => boolean) => Promise<void>} action */
async function runLocalDeviceAction(action) {
    if (!resources.current() || localDeviceActionPending) return;
    localDeviceActionPending = true;
    const current = resources.ticket();
    disableButtons();
    try { await action(current); }
    finally { localDeviceActionPending = false; releaseButtons?.();if(resources.current())renderLunaInstallation(); }
}
/** @param {'hook'|'native'|'luna-launch'} scope @param {() => boolean} current */
async function pairLocalDevice(scope, current) {
    const credential = await projectApi('/local-devices/credentials', 'POST', {scope});
    if (!current()) return null;
    if (credential.success !== true) {
        toast(credential.error || t('devices.signInLocally'), 'err'); return null;
    }
    if (typeof credential.token !== 'string' || !/^[A-Za-z0-9_.-]{16,8192}$/.test(credential.token)
            || (scope === 'hook' && (typeof credential.hook_client !== 'string' || !credential.hook_client.trim()))) {
        toast(t('devices.invalidCredential'), 'err'); return null;
    }
    return {token:credential.token,hook_client:credential.hook_client || ''};
}

async function consumeLunaLaunchIntent() {
    if(!resources.current())return false;
    const location=new URL(window.location.href);
    const fragment=new URLSearchParams(location.hash.slice(1));
    if(!fragment.has('luna_launch'))return false;
    const tokens=fragment.getAll('luna_launch');
    // The fragment is not sent in an HTTP URL. Remove it from the current
    // history entry before validation, including malformed attempts.
    fragment.delete('luna_launch');location.hash=fragment.toString();
    window.history.replaceState(window.history.state,'',location);
    if(!LOCAL_OVERLAY_ALLOWED||tokens.length!==1||!/^[A-Za-z0-9_.-]{16,8192}$/.test(tokens[0]))return false;
    const current=resources.ticket();
    try {
        const result=await projectApi('/local-devices/luna-launch-intent','POST',{token:tokens[0]});
        return current()&&result.success===true;
    } catch {return false;}
}

async function downloadSelfbuildSnippet() {
    return runLocalDeviceAction(async current => {
        const credential = await pairLocalDevice('hook', current);
        if (!credential) return;
        const blob = new Blob([credential.hook_client], { type: 'text/x-python' });
        const url = URL.createObjectURL(blob);
        const a = document.createElement('a');
        a.href = url;
        a.download = 'selfbuild.py';
        document.body.appendChild(a);
        a.click();
        a.remove();
        URL.revokeObjectURL(url);
    });
}

async function revokeLocalCredentials() {
    return runLocalDeviceAction(async current => {
        const result = await projectApi('/local-devices/credentials', 'DELETE');
        if (!current()) return;
        toast(result.success === true ? t('devices.disconnected') : result.error, result.success === true ? 'ok' : 'err');
        if(result.success===true){
            ++installationRead;
            lunaInstallation=lunaInstallation?{...lunaInstallation,installed:false,state:'revoked'}:null;
            installationMessage=null;renderLunaInstallation();
        }
    });
}

// Self-contained Windows launcher for THIS project: starts app.py (via the
// same interpreter this server runs under, minus the console), launches the
// game through LunaTranslator, and opens this editor. Server paths come from
// the backend (SERVER_PYTHON / SERVER_APPDIR); the game bits are user-supplied.
/** Encode a literal in a quoted `set` command in a batch file, never shell code.
 * @param {string} value */
function batchLiteral(value) {
    if (/[\u0000-\u001f\u007f"]/.test(value)) throw new Error('Invalid launcher literal');
    return value.replace(/%/g, '%%');
}

/** @param {string} lunaPath @param {string} execId @param {boolean} openOverlay
 * @param {boolean} openNativeOverlay @param {string} launchToken @param {string} [deviceToken] */
function buildGameLauncherBat(lunaPath, execId, openOverlay, openNativeOverlay, launchToken, deviceToken = '') {
    const port = window.location.port || '80';
    const pyw = SERVER_PYTHON.replace(/python\.exe$/i, 'pythonw.exe');
    const bat = `@echo off
chcp 65001 >nul
REM Auto-generated one-click launcher for this project:
REM  1) start the translator server if it isn't running
REM  2) launch the game through LunaTranslator
REM  3) open this dialogue editor
setlocal enableextensions DisableDelayedExpansion
set "TRANSLATOR_DIR=${batchLiteral(SERVER_APPDIR)}"
set "SCRIPTNEKO_DATA_DIR=${batchLiteral(SERVER_DATADIR)}"
set "PYW=${batchLiteral(pyw)}"
set "LUNA=${batchLiteral(lunaPath)}"
set "PORT=${port}"
set "LUNAEXEC=${execId}"
set "EDITOR_URL=http://127.0.0.1:%PORT%/editor/${batchLiteral(encodeURIComponent(FOLDER))}/?project_id=${projectId}${openOverlay ? '&overlay=1' : ''}#luna_launch=${launchToken}"

curl -s -o nul --max-time 1 "http://127.0.0.1:%PORT%/"
if errorlevel 1 (
    echo Starting translator server...
    set "PYTHONIOENCODING=utf-8"
    start "translator-server" /d "%TRANSLATOR_DIR%" "%PYW%" app.py
    for /l %%i in (1,1,60) do (
        curl -s -o nul --max-time 1 "http://127.0.0.1:%PORT%/" && goto :server_up
        ping -n 2 127.0.0.1 >nul
    )
)
:server_up

if not "%LUNAEXEC%"=="" start "" "%LUNA%" --Exec "%LUNAEXEC%"
start "" "%EDITOR_URL%"
${openNativeOverlay ? `set "SCRIPTNEKO_DEVICE_TOKEN=${deviceToken}"
REM Launch the native two-layer overlay with independent background and text opacity.
start "" "%PYW%" "%TRANSLATOR_DIR%\\native_overlay.py" --base "http://127.0.0.1:%PORT%" --project-id "${projectId}" --language "${language()}"
` : ''}
${openOverlay ? `REM Chromium requires a real user gesture before opening Document Picture-in-Picture.
REM Focus the newly opened editor and press Enter on its pre-focused overlay button.
powershell.exe -NoProfile -WindowStyle Hidden -Command "$ws=New-Object -ComObject WScript.Shell; Start-Sleep -Milliseconds 1000; for($i=0;$i -lt 60;$i++){if($ws.AppActivate('GTR Overlay Launcher')){Start-Sleep -Milliseconds 300; $ws.SendKeys('{ENTER}'); break}; Start-Sleep -Milliseconds 250}"
` : ''}endlocal
`;
    return bat.replace(/\n/g, '\r\n');  // cmd is happiest with CRLF
}

async function downloadGameLauncher() {
    return runLocalDeviceAction(async current => {
        let lunaPath = (byId('launch-luna-path').value || '').trim();
        const execRaw = (byId('launch-luna-exec').value || '').trim();
        const openOverlay = byId('launch-open-overlay').checked;
        const openNativeOverlay = byId('launch-open-native-overlay').checked;
        if (!execRaw) { toast(t('hook.launchNeedExec') || t('devices.missingShortcut'), 'err'); return; }
        // Pull the --Exec id out of a full shortcut target if one was pasted.
        const m = execRaw.match(/--Exec\s+("[^"]+"|\S+)/i);
        const execId = (m ? m[1] : execRaw).replace(/^"|"$/g, '');
        // Luna's Exec identity is data, not a command tail. Reject malformed
        // targets before saving them or issuing a native credential.
        if (/[\u0000-\u001f\u007f]/.test(execRaw) || !/^[A-Za-z0-9_.-]{1,256}$/.test(execId)) {
            toast(t('hook.launchNeedExec') || t('devices.missingShortcut'), 'err'); return;
        }
        // If no Luna path was given, try to lift the .exe out of the pasted target.
        if (!lunaPath) {
            const pm = execRaw.match(/^"?(.*?LunaTranslator\.exe)"?/i);
            if (pm) lunaPath = pm[1];
        }
        if (lunaPath.startsWith('"') && lunaPath.endsWith('"')) lunaPath=lunaPath.slice(1,-1);
        if (/[\u0000-\u001f\u007f"<>|?*]/.test(lunaPath) || !/^(?:[A-Za-z]:\\|\\\\[^\\]+\\[^\\]+\\).*LunaTranslator\.exe$/i.test(lunaPath)) {
            toast(t('hook.launchNeedPath') || t('devices.missingLuna'), 'err'); return;
        }

        lsSet('launch_luna_path', lunaPath);           // installation/account/project preference
        lsSet('launch_exec', execRaw);       // per project
        lsSet('launch_overlay', openOverlay ? '1' : '0');
        lsSet('launch_standalone_overlay', '0');
        lsSet('launch_native_overlay', openNativeOverlay ? '1' : '0');

        const launcherCredential=await pairLocalDevice('luna-launch',current);
        if(!launcherCredential)return;
        let deviceToken = '';
        if (openNativeOverlay) {
            const credential = await pairLocalDevice('native', current);
            if (!credential) return;
            deviceToken = credential.token;
        }
        const blob = new Blob([buildGameLauncherBat(lunaPath, execId, openOverlay, openNativeOverlay, launcherCredential.token, deviceToken)], { type: 'application/bat' });
        const url = URL.createObjectURL(blob);
        const a = document.createElement('a');
        a.href = url;
        a.download = 'play-' + FOLDER + '.bat';
        document.body.appendChild(a);
        a.click();
        a.remove();
        URL.revokeObjectURL(url);
        toast(t('hook.launchDone') || t('devices.launcherDownloaded'), 'ok');
    });
}


        return Object.freeze({launchNativeOverlay,openHookSettings,closeHookSettings,setLauncherOverlayMode,
            chooseLunaFolder,openOverlaySettings,closeOverlaySettings,
            openSelectedOverlay,downloadSelfbuildSnippet,revokeLocalCredentials,downloadGameLauncher,consumeLunaLaunchIntent,
            suspend(){++installationRead;closeOverlaySettings();resources.suspend();},
            resume(){resources.resume();mountDeviceUI();if(localDeviceActionPending)disableButtons();
                if(byId('hook-settings-modal').style.display!=='none')void readLunaInstallation();},
            dispose(){++installationRead;closeOverlaySettings();resources.dispose();}});
    }
    Object.assign(root,{ScriptNekoEditorDevices:Object.freeze({create})});
})(globalThis);
