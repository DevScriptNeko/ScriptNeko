import '../../docs/editor-theme-api';

const version:4=ScriptNekoEditor.version;
void version;
void ScriptNekoEditor.actions.navigateToEntry('dialogue.json',42);
void ScriptNekoEditor.actions.openTask(7);
ScriptNekoEditor.actions.toggleSpellcheck(true);
ScriptNekoEditor.actions.setCharacterLimit('72');
ScriptNekoEditor.actions.setDrawTool('pen');

// @ts-expect-error Selection is private to the coordinator.
ScriptNekoEditor.dialogue;
// @ts-expect-error Draft ownership is not a theme capability.
ScriptNekoEditor.actions.editDrafts;
// @ts-expect-error The published command table is immutable.
ScriptNekoEditor.actions.nextDialogue=()=>{};
// @ts-expect-error Entry identity is numeric, not a unit label.
ScriptNekoEditor.actions.navigateToEntry('dialogue.json','unit-key');
// @ts-expect-error Spellcheck accepts a boolean.
ScriptNekoEditor.actions.toggleSpellcheck('false');
// @ts-expect-error A pointer event is required by the drawing action.
ScriptNekoEditor.actions.drawPointerDown('pointerdown');
// @ts-expect-error Unknown tools are outside the media capability.
ScriptNekoEditor.actions.setDrawTool('arbitrary');
// @ts-expect-error A theme cannot replace the page's action namespace.
window.ScriptNekoEditor={version:4,actions:ScriptNekoEditor.actions};
