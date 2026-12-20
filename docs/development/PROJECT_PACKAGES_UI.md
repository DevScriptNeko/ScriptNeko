# Project package interface

Administrators can open **Project packages** in global settings or in the
settings of an open project. Global settings offer a project selector; project
settings export the current project. Both locations use the same component and
offer import into a separate project.

The project list also offers **Import project** beside **New project**. This
shortcut opens the existing global package section and focuses its ZIP file
input; it does not start an upload or create another import controller. Both
actions stay together on narrow screens.

Export includes files, saved dialogues, comments, historical edits, tasks,
attachments, polls and the project's format definitions. Group conversations
and archived AI request/response history have separate unchecked options.
Accounts, passwords, API keys and access permissions are excluded. The browser
downloads the resulting ZIP through a normal link so it does not hold the whole
archive in a JavaScript Blob.

Import uploads a chosen ZIP as sequential parts of at most 8 MiB. The server
validates the complete archive before presenting its name, file and dialogue
counts, comments, tasks, edits, format definitions and extension data counts.
The administrator reviews the preview and chooses the new project name before
confirming the import. Upload progress is measured from acknowledged parts;
subsequent progress comes from the durable server operation through SSE. A
manual progress check remains available when the connection is interrupted.
Browsers without SSE use this manual check; the component does not poll.
An expired transfer reports that its temporary files are no longer available.
The imported project and its completed import receipt remain available after
temporary package files are discarded or expire.

Contributor mappings default to **Keep as a historical contributor**. This
retains the original label and statistics without creating an account or
granting access. A mapping to an existing account must be selected explicitly;
the interface never matches usernames. Imported authors and assignments keep
their original display labels, including when the live account reference is
NULL. Mapping a historical poll voter lets that account view, change or
withdraw its imported vote without granting project access.

Started requests retain their operation ID and choices after an uncertain
response. **Retry the same transfer** repeats that request or the unacknowledged
part, instead of beginning another operation. Keep the page open until an upload
finishes because the browser owns the selected file. Once complete, the interface
offers **Download ZIP** or **Open imported project**. The imported project starts
private; access can subsequently be configured in its ordinary settings.
**Discard transfer files** removes an upload, preview, or finished transfer's
temporary files. It preserves any imported project and is disabled while a
server operation is actively validating or publishing.

**Retained plugin data** lists imported extension data for the selected project.
Inactive data remains available when the corresponding plugin is missing. After
installing and enabling that plugin, choose **Activate retained data** and confirm
the action. The package interface never installs or enables a plugin itself.

Project settings also show **Imported AI history** when archived requests exist.
The list loads 25 jobs per page. Prompts, replies and attempt metadata are read
only and load individually when the administrator opens a job's details.

`appearance/neko/project-packages.html` owns the accessible markup,
`static/project-packages.js` owns the controller, and `packages.*` locale entries
cover English and Polish. `tests/playwright.project-packages.config.cjs` runs
the browser contract against a disposable fixture at desktop and mobile widths.
