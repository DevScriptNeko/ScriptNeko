# Native overlay startup — 7 October 2026

Historical English summary prepared on 26 October 2026. Original `docs/v3/NATIVE_STARTUP_ACCEPTANCE.md` is retained in the maintainer archive `reference/documentation-history/2026-10-26/original-documentation.zip`, original-file SHA-256 `1bda7951870c3f2f96f251fa1b19b96aa3d7382fb57cbc986af644022a04bf1a`. This records its dated implementation and evidence, not current release acceptance.

Real Windows/Tk reproduced split layers at 0,0 despite cached 520×300+402+315 geometry. Mapping Toplevels during update_idletasks on a hidden root yielded provisional coordinates; helper geometry was set too late. The fix mapped root at alpha 0, waited for Map, assigned every layer's geometry before mapping, then restored opacity. A real Tk test checked background/header/eight resize zones/both inputs before construction returned.

Verified identity/localizations were forwarded instead of a second handshake/catalog read; first-state delay was removed, BGRA→RGB used C-backed channel slicing, root was raised once. Comparable isolated processes measured imports 419.9→291.8 ms, constructor 1,992.8→1,183.2 ms, combined 2,412.7→1,475.0 ms. Synthetic transport/real Tk does not equal user click-to-ready time. startup-report omitted tokens/content/project/account IDs.

Recorded passes: startup 4/layout 5/themes 7/workflow 4/client 12/close 5. Two old Polish-message expectations were corrected to the active English catalog. No live 20134 data/preferences changed. Multi-monitor geometry was synthetic; real game and mixed-DPI hardware remain separate acceptance.
