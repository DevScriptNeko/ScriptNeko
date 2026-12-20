# ADR 0010 — Presentation contract and independent overlay client

## Current reading — 2026-10-27

The independent native client and presentation ownership decisions remain.
Current web packages use API 4 and optional DOM contract 2; `appearance.py`
rejects earlier Web API versions. Native CSS API 1 remains a separate contract.
The API 1/2/3 and DOM contract 1 paragraphs below preserve earlier decisions and
migration history. Current author requirements are in [APPEARANCE](../APPEARANCE.md).

Status: accepted, E09, 21.09.2026.

M05c.2b update, 30.09.2026: Web API 1/2 were withdrawn following the owner's
decision to remove superseded contracts. Web presentation supports only API 3;
DOM contract 1 remains an optional, separate declaration. Native CSS API 1 is
unchanged. [Author migration](../APPEARANCE.md#migrating-web-api-12-packages).
The compatibility description below records the original decision.

API 3 separated appearance files from the host, but authors lacked a verifiable
DOM-point inventory. The native client combined HTTP, drafts, Tk and Win32;
preferences were identified only by folder. These boundaries hindered
development and testing outside the UI.

Preserve Web API 1/2/3 and native CSS API 1. API 3 may declare `dom_contract: 1`;
Neko and the example do so. The versioned catalog requires control IDs and
types, slots, assets and host initialization. A validator checks Jinja sources,
while a browser test checks actual extension behavior. Old packages without a
declaration remain compatible; CLI `--require-contract` can require authors to
adopt the contract. A static validator does not verify visibility, every role
branch or CSS.

The minimal example explicitly includes Neko presentation. This is a base-theme
dependency; full independence requires its own HTML/CSS. Controllers and libraries
remain in the host in either case. This neither replaces templating with a
framework nor imposes one stylesheet on every renderer.

The Windows client separates transport/controller/renderer/preferences/Windows.
Workers communicate with the UI through a queue. Tk owns widgets, the controller
owns write state and lifecycle, and transport owns connections. Closing does not
wait for the network. ThemeBindings changes the appearance of existing controls.

The Local Device API 1 handshake returns durable server/project IDs and actor ID.
The host still applies E01, and transport uses the public client's loopback
validation. A random installation identifier is independent of the secret/port.
The migration cost is a new handshake for new clients and explicit recovery of
old folder-based files: assigning drafts automatically to an account and project
could save text in the wrong place.

This adds neither a native webview nor a CSS engine in Tk. Supported token
parsing, refresh, fallback and transparency remain a separate contract. Installer
asset distribution and dependency profiles belong to E10.
