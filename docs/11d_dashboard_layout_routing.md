# 11d · Dashboard Layout & Graph Routing Refinement

**Status: UI refinement specification.** This amends the rendering/layout portions of 11 and 11c; it does not replace the existing 11D trace milestone, change search, rerank archived data, or require remeasurement. Scope: existing HTML dashboard and read-only projection. Audit the actual repository before choosing files or dependencies. The screenshot of `amd_feedback_10_weighted_v1` shows a clipped round column, wide fixed panels, long hashes and overlapping edges in the expanded Basic lane; the exact renderer/root cause must be confirmed from code.

## A. Responsive shell

- Use CSS grid `auto minmax(0,1fr) auto` and a graph container with its own bounded viewport; `min-width:0; min-height:0` on relevant flex/grid children. Graph width/height derives from the available container via ResizeObserver, not window size or a hardcoded SVG width. Keep body from horizontal overflow; only graph pans and Inspector scrolls internally.
- At a 1440–1920 CSS-pixel desktop viewport, target left rail 56–176 px, right Inspector 280–340 px (resizable, collapsible), and remaining width for graph. Default left rail compact and Inspector collapsed until selection on narrower screens; under 1000 px use overlay Inspector, not three squeezed columns. Fullscreen graph mode hides both side panels; Escape restores them.
- Compact header/toolbar; put advanced filters in a popover or secondary row. Inspector displays short IDs (8–12 chars), with copy full ID and evidence link. Long values wrap without resizing grid. Keep selection, zoom and scroll state across panel toggles and workspace navigation.
- Fit computes visible graph content bounds plus padding, including routes/labels, with a sensible minimum zoom: if the whole graph would be unreadable, fit selected window instead. On ResizeObserver recompute viewport, preserve selected node when possible. Zoom around pointer, pan independently, provide reset and fit selected/fit window. Text labels remain readable; no forced compression of all rounds into one screen.

## B. Graph modes and layout

Default Round Overview: only Round cards and recorded `round_next` transitions; shared baseline only when verified. Two distinct LLM and Basic lanes; use the actual archive ranking metadata, e.g. historical weighted score, not the current plan's objective if different. Cards show round, valid/attempted counts, optional incumbent short ID. Click round to open detail; no candidate/feedback/reference edges by default.

Candidate Lineage: a separate detail mode, with selected branch and round window (default ±2, narrower fit if necessary). Round columns are ordered by actual round index. Within each expanded round, use horizontal subcolumns for decision/proposals (when visible) → accepted anchors → attempted/measured candidates. Do not place all node types on one x coordinate. Keep anchors grouped with children by logged expansion provenance; stable within-group order, minimize crossings using barycenter/median ordering on edges when appropriate. Compute round widths and lane heights from actual expanded content; never use fixed lane y offsets. Maintain a minimum node gap (suggest 12–18 px) and routing gutters (24–48 px initially), dynamically growing as needed. Cards compact (suggest 150–200 px width, 32–44 px height), no full hashes. Avoid duplicated measured nodes for retries/incumbents. Long-range parent references keep true endpoints and may use dedicated top/bottom bypass channels or clickable continuation ports when outside window. Unknown lineage remains unlinked.

Decision Evidence: isolate the selected F0 → decision → attempt/retry → accepted/rejected anchor chain. Evidence, duplicate and incumbent references are a distinct overlay/links, not all visible in lineage mode. Keep Round Overview one click away. Allow selected-node full upstream/downstream highlight and an explicit Show all edges toggle; full graph stays available but not the default view.

## C. Edge routing

1. Audit and reuse the current graph renderer if it supports ports/obstacle routing. Otherwise prefer a local bundled layered layout engine (e.g. ELK layered with orthogonal routing and fixed-side ports, evaluated against round/lane constraints) or a small deterministic lane-aware orthogonal router. Do not use a force layout. Do not introduce network/CDN dependencies.
2. Treat each node bounding box plus padding as an obstacle. Source ports on right, target ports on left for forward lineage; use dedicated channels for non-forward reference edges in their separate mode. Allocate distinct ports/track indices for unrelated edges, with at least ~6–10 px track gap at 100% zoom. Use route points in gutters and between rows, not center-to-center lines. If insufficient space, enlarge gutter or use continuation markers, never stack unrelated paths on the same segment.
3. For actual fan-out from one anchor, optionally share a clearly labeled trunk with distinct branches; clicking/hovering selects the real edge and highlights endpoint. Do not bundle unrelated provenance or create fake shared edges. Preserve individual edges in export.
4. Optimize for fewer crossings, not impossible universal zero crossing. Avoid all node intersections; keep selected edges individually traceable. At unavoidable crossings use bridge/gap or clear z-order. Use subdued unselected strokes, selected path high contrast and wider with arrowheads, fade unrelated edges to ~10–20% opacity. Invisible wide hit targets for edge inspection; keyboard/table equivalent. Show full graph only on demand.
5. Runtime geometry validation: check node rectangles for overlap; check all visible edge segments against non-endpoint padded rectangles; check unrelated coincident segments; report failures instead of hiding links. All edges must resolve to recorded provenance, or explicit clipped continuation with a resolvable target. Display summary counts and unknowns.

## D. Timeline routing

If Execution Timeline also suffers from overlap, use separate resource tracks for CPU thread/process, HIP/HSA API, GPU queue/stream, copies/sync and telemetry. Within each track, assign concurrent intervals to stacked subtracks via interval partitioning; do not serialize real concurrency or infer event dependencies from proximity. Event correlation overlay off by default; enable only for selected request/event or explicit relationship mode. Sampled power/memory curves are separate panels. Do not conflate independently captured clean, energy and diagnostic runs or unaligned clocks. Preserve actual timestamps and evidence.

## E. Acceptance / regressions

| Gate | Required pass |
|---|---|
| UI-1 viewport | Test 1440×900, 1920×1080, 1280×800, 768×1024 CSS viewport and 125% zoom. No whole-page horizontal overflow; collapse/resize panels, fit/pan/fullscreen. Selected round visible after navigation; full hash cannot change shell width. |
| UI-2 overview | Both branches with >=4 rounds, actual screenshot archive if available. Default only round nodes/edges. Round 0/1/2/3 reachable; counts and branch separation match archive. |
| UI-3 expanded lineage | 2 anchors and up to 9 candidates, both branches expanded, older parent, failed/rejected and unknown records. Zero overlapping node boxes; zero edge-through-unrelated-node intersections; zero unintended collinear route overlap. Same input gives deterministic layout. |
| UI-4 interaction | Click any visible node or edge; display correct parent/child and real evidence; focus lineage, hide other edges, ±2 window and offscreen jump; collapse/expand and branch toggles preserve navigation. |
| UI-5 timeline | On trace with overlaps, event lanes remain readable, intervals preserved and selectable; unrelated or unaligned evidence not joined. Missing trace data explicit. |
| UI-6 regression | Compare existing round counts, candidate IDs, edge provenance, original F0 and raw refs before/after. No rank/search/benchmark change. Offline HTML works with network disabled. |

Produce before/after screenshots of overview and expanded lineage at 1440×900 and 1920×1080, actual browser regression results and geometry violation counts. Test fixture only if real archive unavailable; label fixtures clearly. Do not claim UI implemented based solely on the plan or a screenshot.

## F. Implementation order

1. Inspect actual CSS, SVG viewBox/container resize behavior, layout and edge creation, graph data projection. Reproduce the user's screenshot on the original archive. Do not start by changing graph data.
2. Implement responsive shell, compact controls and fit/pan behavior.
3. Separate overview, lineage and decision evidence; implement dynamic lane/column dimensions and port-based routing; add selected path focus.
4. Apply track stacking to timeline if needed; add geometry/browser checks. Export from same immutable archive and compare before/after.

Done means readable at normal zoom, navigable and traceable; not merely fewer lines or smaller fonts.
