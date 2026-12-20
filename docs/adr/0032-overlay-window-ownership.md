# ADR 0032 — Instance identity and ownership of the OS overlay window

Status: accepted, 26.09.2026. Scope: M04ad.

## Problem

The editor handler selected the first HWND matching a title prefix containing
the project folder. Win32 operations, validation and session handling were
mixed together. Different windows/folder names could resolve to the same target,
guests could pass the decorator, and style caches did not distinguish reused
HWNDs. Clients retried old settings concurrently. The BAT generator had a second
title scan.

## Decision

Use an explicit OverlayWindows service, registry port and Windows adapter,
with session-based project-ID API v1. Registration creates a random title/ID
bound to account, session and project. Direct loopback in the local profile
and current membership/administrator authority are mandatory. The API accepts
no arbitrary HWND/PID/title.

Exact title/class matching and ambiguity rejection precede binding HWND/PID
with a Win32 property. A lost binding is never rediscovered. Original style
bits and layered attributes are restored; a new binding to the same window
can recover them even if release was lost during reload. OS operations hold
no DB transaction. One runtime lock orders commands, and the client coalesces
pending changes to the latest value.

Close uses PostMessage without waiting for focus/window termination. Release
and shutdown restore appearance. Registry limits protect resources; state is
not persisted. The launcher generator opens the browser and delegates window
control to the same API as the client. The old entry point is removed without
an alias.

## Consequences and boundaries

No DB migration or OS commands in the outbox are needed. Process restart
requires page reload. Style restoration is not guaranteed after a process crash.
Window title/property protects target selection, not a sandbox against other
processes of the same Windows user. No new plugin desktop permission is added;
the native renderer remains a separate client. Regenerating old BAT files
removes their title scans.

Contract, error codes, limitations and evidence:
[OVERLAY_WINDOWS](../development/OVERLAY_WINDOWS.md).
