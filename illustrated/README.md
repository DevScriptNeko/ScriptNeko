# Illustrated handbook

Open docs/site/index.html in a browser. The gallery, search and theme
selector work offline. Select a screenshot in a chapter to enlarge it. On the home page, use the
text below a preview to open its guide. Use the left and right
arrows to browse and Escape to return. Zoom in for small controls.

Use the chapter selector to jump to a different walkthrough. In technical chapters, the linked diagrams lead to each part of the task.

The guides use an isolated installation with English controls and fictional projects. Foreign-language examples show the source and translation fields. Capture sessions use synthetic files, accounts and provider responses. The
Moon Archive lesson includes the same three lines as its downloadable JSON.
The library examples show a controlled Steam list and a local file check.
The editor close-up and native export use original practice lines and a test
profile. The shared project shows both member and guest access. The Cloudflare example
uses a simulated tunnel and hides the entire editing address.
The Luna examples use a simulated local installation and a test WebSocket
message from Moon Archive. The browser overlay uses a test picture-in-picture
window and saves a real edit to the sample project. The launcher ID is fictional.
AI examples use a test provider. The installer example uses a synthetic game
profile. The manual contains no game installation, service credentials or
project database. Visible controls depend on permissions and configuration.

The experimental scan uses a fictional Moon Archive installation with three
Ren’Py dialogue lines and a test Preferences screen. ScriptNeko scanned the
files and exported the language add-on without running a game. The folder
picker and library used controlled inputs. The English overlay and player
captures show the Windows controls with sample reader lists and fictional
OCR and Luna events. The sample recording comes from the recorder. Its three
French originals match the JSON exercise. The separate Japanese editor
example demonstrates an import with two translations and one empty line.
The exported player ZIP was checked for the two translated lines.

## Build from source

In a Python environment with the pinned documentation dependencies in
tools/manual-site/requirements.txt, run these commands from the source root.

    python -B illustrated/build.py
    python -B illustrated/build.py --check

Use the same commands in an extracted downloads/manual-source.zip. The builder
reads the existing English guides. To refresh a screenshot, replace its PNG in
illustrated/screens with a capture from a clean sample account and verify
the section, title and caption in illustrated/shots.json. List the images in
gallery order. Keep chapter names unique and section IDs aligned with the guide.
The build stops if a referenced section disappears. The default tools/build_manual_site.py command and illustrated/build.py both write the same website under docs/site. The --profile user option selects its in-app help subset. Register linked chapter diagrams in illustrated/routes.json. Each step must target an existing heading.
