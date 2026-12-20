import type {EditorLifetime} from '../../docs/editor-runtime';

const lifetime: EditorLifetime = ScriptNekoEditorLifetime.create(window);
const remainsCurrent: () => boolean = lifetime.ticket();
lifetime.listen(document, 'click', event => { event.preventDefault(); });
lifetime.timeout(() => { remainsCurrent(); }, 50);
lifetime.suspend(); lifetime.resume(); lifetime.dispose();
// @ts-expect-error delays must be numeric
lifetime.interval(() => {}, '50');
// @ts-expect-error listener targets must own add/removeEventListener
lifetime.listen({selector: 'body'}, 'click', () => {});
// @ts-expect-error snapshots of validity are callable tickets, not mutable status objects
remainsCurrent.active = true;

import type {RealtimeController, Participant} from '../../docs/editor-realtime';
declare const realtime: RealtimeController;
realtime.select('a'.repeat(32), 1);
const participants: ReadonlyArray<Readonly<Participant>> = realtime.snapshot();
// @ts-expect-error a transport snapshot cannot be mutated by a panel
participants.push({});
// @ts-expect-error a participant snapshot cannot become panel-owned state
participants[0].entry_id = 9;
// @ts-expect-error transport does not expose its socket or protocol client
realtime.socket.disconnect();

import type {ChatPorts, ChatController} from '../../docs/editor-chat';
declare const chatPorts: ChatPorts;
const chat: ChatController = ScriptNekoEditorChat.create(chatPorts);
chat.selectGroup(1, 'Translation');
chat.onGroupMessage({project_id: 'a'.repeat(32)});
// @ts-expect-error a chat panel cannot expose its mutable thread or command collection
chat.commands.clear();
// @ts-expect-error composition must pass a canonical project ID string
ScriptNekoEditorChat.create({...chatPorts, projectId: 1});
// @ts-expect-error a user ID must be numeric, independent of the visible name
chat.selectUser('1', 'Translator');

import type {FileController} from '../../docs/editor-files';
declare const catalogue: FileController;
// @ts-expect-error consumers cannot append to the catalogue
catalogue.snapshot().push({});
// @ts-expect-error selection and workflow cannot mutate a shared file
catalogue.find('dialogue.json')!.pipeline_status = 'approved';
// @ts-expect-error assignees are immutable too
catalogue.find('dialogue.json')!.assigned_to!.username = 'Another user';
// @ts-expect-error catalogue ownership does not expose mutable implementation collections
catalogue._allFiles = [];

import type {SearchController} from '../../docs/editor-search';
declare const search: SearchController;
// @ts-expect-error immutable filtering output cannot mutate the owner's selection
search.fileKeys()!.add('foreign.json');
// @ts-expect-error a panel does not expose query generations or accumulated pages
search.searchGeneration = 5;
// @ts-expect-error navigation predicates require canonical numeric entry IDs
search.matches({id: '5'});

import type {WorkflowController} from '../../docs/editor-workflow';
declare const workflow: WorkflowController;
// @ts-expect-error project members cannot be overwritten by another panel
workflow.users()[0].username = 'New name';
// @ts-expect-error role arrays cannot be altered by a consumer
workflow.users()[0].effective_roles!.push('admin');
// @ts-expect-error uncertain command attempts are private to their owner
workflow.assignments.clear();

import type {GroupController} from '../../docs/editor-file-groups';
declare const groups: GroupController;
// @ts-expect-error file membership input is a boolean action
groups.selectAll(['a.json']);
// @ts-expect-error consumers do not own the active form revision
groups.groupsForm.revision = 8;

import type {ImportController} from '../../docs/editor-imports';
declare const imports: ImportController;
// @ts-expect-error preview takes a canonical file key, not mutable catalogue data
imports.openReview(null, {file_key:'dialogue.json'});
// @ts-expect-error import attempts are private and cannot be replaced by a panel
imports.importReviewSession.attempt = {};

import type {MediaController} from '../../docs/editor-media';
declare const media: MediaController;
// @ts-expect-error consumers cannot change the original owner of an upload
media.drawAttempt.entryId = 8;
// @ts-expect-error the drawing tool has a finite supported action set
media.setTool('arbitrary');

import type {ActivityController} from '../../docs/editor-activity';
declare const activity: ActivityController;
// @ts-expect-error feed offsets belong to the activity owner
activity.offset = 50;
// @ts-expect-error closing a feed takes a view policy, not a mutable selection
activity.close({entryId:8});

import type {ProjectSettingsController} from '../../docs/editor-project-settings';
declare const settings: ProjectSettingsController;
// @ts-expect-error settings snapshots and their CAS revisions remain private
settings.projectFeaturesSnapshot.revision = 'foreign';
// @ts-expect-error consumers cannot inject a revision into the save action
settings.saveInfo({revision:'foreign'});

import type {GlossaryClient,GlossaryController} from '../../docs/editor-glossary';
declare const glossaryClient: GlossaryClient;
declare const glossaryOwner: GlossaryController;
// @ts-expect-error canonical glossary rows cannot be mutated by a consuming panel
glossaryClient.snapshot()!.terms[0].translation = 'Foreign write';
// @ts-expect-error pending glossary replacements belong to the existing client
glossaryClient.pending = {};
// @ts-expect-error the glossary owner does not expose its mutable form or store
glossaryOwner.draftBase = {};

import type {DownloadController} from '../../docs/editor-download';
declare const downloads: DownloadController;
// @ts-expect-error export target is fixed by canonical project identity at construction
downloads.download({projectId:'foreign'});
// @ts-expect-error pending blobs and response state belong to the download owner
downloads.outcome = {};

import type {BatchClient,BatchController} from '../../docs/editor-batch';
declare const batchClient: BatchClient;
declare const batchOwner: BatchController;
// @ts-expect-error pending batch options cannot be changed by a consuming panel
batchClient.get('replace')!.options.document_id = 'foreign';
// @ts-expect-error the batch view does not expose another owner's selection
batchOwner.dialogue.index = 10;

import type {TasksController, TasksPorts} from '../../docs/editor-tasks';
declare const taskOwner: TasksController;
declare const taskPorts: TasksPorts;
// @ts-expect-error command attempts and mutable forms remain private to their owner
taskOwner.drafts.clear();
// @ts-expect-error other panels cannot overwrite the task view generation
taskOwner.generation = 10;
// @ts-expect-error a task panel receives a readonly selection projection
taskPorts.selectedContext()!.entry_id = 10;
// @ts-expect-error tasks no longer accept the whole dialogue controller
taskPorts.dialogue.index = 10;

import type {EditingController, EditingPorts, EntryView} from '../../docs/editor-editing';
declare const editingOwner: EditingController;
declare const editingPorts: EditingPorts;
declare const entryView: EntryView;
// @ts-expect-error canonical selection is a readonly projection
editingPorts.selected()!.target_text = 'Foreign write';
// @ts-expect-error a panel cannot mutate the durable pending request
editingPorts.drafts.get(1)!.request!.operation_id = 'foreign';
// @ts-expect-error the editing owner does not expose private pending commands
editingOwner.saving.clear();
// @ts-expect-error entry rendering has no save or receipt authority
entryView.save(1, 'Foreign write');
// @ts-expect-error editing receives no whole DialogueController
editingPorts.dialogue.index = 4;

import type {HookController,HookPorts,HookEntry} from '../../docs/editor-hook';
declare const hookOwner: HookController;
declare const hookPorts: HookPorts;
declare const hookEntry: HookEntry;
// @ts-expect-error the hook exposes neither a mutable socket nor a second selection store
hookOwner.hookWS.close();
// @ts-expect-error navigation projections cannot be changed by a consumer
hookEntry.source_text = 'Foreign write';
// @ts-expect-error matching has no save or receipt authority
hookOwner.save(1, 'Foreign write');
// @ts-expect-error matching never receives the whole dialogue controller
hookPorts.dialogue.index = 2;

import type {OverlayController,OverlayPorts} from '../../docs/editor-overlay';
declare const overlayOwner: OverlayController;
declare const overlayPorts: OverlayPorts;
// @ts-expect-error popup bindings never mutate canonical selection
overlayPorts.selection().entry!.target_text='Foreign write';
// @ts-expect-error the overlay owns no mutable draft store
overlayPorts.drafts.edit({id:1},'Foreign write');
// @ts-expect-error private windows/timers cannot be replaced by consumers
overlayOwner.frame.win=null;
