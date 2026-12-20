import '../../docs/project-configuration';
import type {ConfigurationOwner} from '../../docs/project-configuration';

declare const owner:ConfigurationOwner;
owner.capture({templates:['json'],engine:'workbench',source_locale:'en',target_locale:'pl',prompt_mode:'default',story_context:'',prompt:'',characters:[]});
void owner.retry();
// @ts-expect-error Glossary belongs to its own aggregate and panel.
owner.capture({templates:['json'],engine:'workbench',source_locale:'en',target_locale:'pl',prompt_mode:'default',prompt:'',characters:[],glossary:[]});
// @ts-expect-error Folder is not the canonical identity or a configuration field.
owner.save({folder:'Fixture'});
// @ts-expect-error The submitted state is a read-only observation.
owner.state().busy=false;
// @ts-expect-error Snapshot lists are immutable, not a second writable catalog.
owner.state().snapshot?.templates.push('other');
// @ts-expect-error Pending command data must not be mutated by a consumer.
if(owner.state().pending)owner.state().pending!.characters[0].desc='Changed';
// @ts-expect-error The frozen factory namespace cannot be reassigned.
ScriptNekoProjectConfiguration.init=()=>null;
ScriptNekoCharacterCsv.parse('Alice,F,Calm',(source,options)=>({data:[[source,'F',options.delimiter]],errors:[]}));
// @ts-expect-error CSV parsing requires an explicit host parser port.
ScriptNekoCharacterCsv.parse('Alice,F,Calm');
// @ts-expect-error A parser result must be string rows with an explicit error list.
ScriptNekoCharacterCsv.parse('Alice,F,Calm',()=>({data:[{name:'Alice'}]}));
// @ts-expect-error The shared parser namespace is immutable.
ScriptNekoCharacterCsv.parse=()=>[];
