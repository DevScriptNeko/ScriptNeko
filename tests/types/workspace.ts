import type {WorkspacePresenter, WorkspaceModule} from '../../docs/workspace';
const module: Readonly<WorkspaceModule> = ScriptNekoWorkspace;
const presenter: Readonly<WorkspacePresenter> | null = module.init();
module.init({globalSettings:{openSettings(){},closeSettings(){}}});
// @ts-expect-error settings must expose its close lifecycle as well
module.init({globalSettings:{openSettings(){}}});
presenter?.select('tasks', {history: false});
presenter?.current();
// @ts-expect-error selection options cannot use a string truth value
presenter?.select('editor', {history: 'true'});
// @ts-expect-error the presenter exposes no direct mutation or save method
presenter?.save();
