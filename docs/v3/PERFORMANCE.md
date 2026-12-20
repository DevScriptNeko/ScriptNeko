# Dashboard scale benchmark — historical limitation

Historical English summary prepared on 26 October 2026. Original `docs/v3/PERFORMANCE.md` is retained in the maintainer archive `reference/documentation-history/2026-10-26/original-documentation.zip`, original-file SHA-256 `eb13bdbee92c3f709012b54d11bbaa17393203ea5d74fb9dee83cb6e309021e3`. This records its dated implementation and evidence, not current release acceptance.

The optional benchmark `pnpm exec playwright test --config tools/dashboard_scale.config.cjs --browser=chromium` used synthetic 2,000 projects/2,000 sources plus a 3,000-file project. It was not the normal functional gate or a fixed-time capacity guarantee.

The first setup exceeded 120 seconds and its abandoned client did not stop seeding; a second case collided with partial folders. A fixture lock/idempotent setup result and 300-second observation/420-second case budget fixed setup only; production timeout/data volume/UI assertions stayed unchanged.

The 6 October fresh run ended 1 PASS/1 FAIL in 9.7 minutes. The 2,000-project view failed. The 3,000-file selection/partial selection/node retention/correct last-file preview passed at 390/1280 px. Later refreshes 17.2/29.1/16.6/27.5 seconds; instrumented renderer 6.8–15.9 ms; browser long tasks reached 596 ms. Renderer timing was not whole-paint performance. The failure was neither a skip nor silently converted to PASS.

Recommended profiling separated lock/snapshot/disk/parser/extraction/serialization/render, cold/warm and explicit/poll reads. Potential caching/scoping changes needed independent acceptance preserving ACLs/identity/stale-response safety. Raising production timeouts or disabling creation journals was not a demonstrated fix. Current performance may differ; exact original metrics remain archived.
