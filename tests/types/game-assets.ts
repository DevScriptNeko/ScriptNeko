import type {GameAssetsModule,GameAssetsWizard,GameAssetReadOptions,GameAssetProfile} from '../../docs/game-assets';
import gameAssets from '../../static/game-assets';
const module:Readonly<GameAssetsModule>=gameAssets;
const wizard:Readonly<GameAssetsWizard>|null=window.ScriptNekoGameAssets;
const progress:GameAssetReadOptions={onProgress(receipt){receipt.project?.id;receipt.progress?.done;}};
module.createClient({api:window.scriptNekoApi,EventSource}).resume('a'.repeat(32),progress);
module.createClient({api:window.scriptNekoApi,EventSource}).cancel('a'.repeat(32),progress);
wizard?.cancelImport();
wizard?.sync({busy:false,projectExists:false,finalizing:false});
wizard?.reset(module.emptyDraft());
wizard?.reset(null,{import_kinds:['image']});
wizard?.setImportKinds(['dialogue','image']);
wizard?.importFiles({name:'Game',folder:'game',source_locale:'en',target_locale:'pl',import_kinds:['image']});
// @ts-expect-error Import kinds use canonical member kinds, not UI category names.
wizard?.setImportKinds(['graphics']);
// @ts-expect-error uploads must retain a structured profile, not a display label
module.createClient({api:window.scriptNekoApi}).importFiles({operation_id:'a'.repeat(32),name:'Game',folder:'game',profile:'Game',files:[]});
// @ts-expect-error the server continuation is an operation ID; no folder aliases
module.createClient({api:window.scriptNekoApi}).resume({folder:'Game'});
// @ts-expect-error no public wizard switch may forge a ready state
wizard?.sync({busy:false,projectExists:false,finalizing:false,ready:true});
const candidate:unknown={};
if(module.validProfile(candidate)){const profile:GameAssetProfile=candidate;profile.availability.write;}
