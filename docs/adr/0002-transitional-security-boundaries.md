# ADR 0002 — Access boundaries before service extraction

Status: accepted, 11.09.2026.

## Context

The old backend has inconsistent decorators and direct file/SQLite access.
The audit found unauthenticated reads, directory-boundary bypass through a
shared prefix, status mutation without an account, missing file ACLs, secrets
in settings and tunnel requests treated as local. Waiting until every service
was rebuilt would leave known defects in subsequent stages.

## Decision

E01 introduces a working central HTTP boundary, a shared path resolver,
session/CSRF protection, controlled Socket.IO delivery and separate local
credentials. Existing endpoints remain adapters with their additional editing
rules. Unclassified routes are denied. A local IP address alone does not
authenticate a client. The local profile requires no additional infrastructure.

Device tokens are signed and scoped to user/project/client type, with an expiry
and a durable revocation generation. Proxy rules distinguish the HTTPS scheme
from client identity. Every event delivery checks current ACLs.
Contract and migration: [ACCESS_POLICY](../development/ACCESS_POLICY.md).

## Consequences

This does not yet introduce a second project model or a general RBAC engine.
The guard imports the legacy DB/editor; E02/E03 will move composition and rules
into explicit dependencies. Delivery checks increase query counts when many
tabs are open; optimizations must not rely on irrevocably cached permissions.
Connection state and rate limiting are process-local. Old sessions and
launchers need renewal. Plugins remain trusted code with the process's rights.
