# 11c · Round-to-Round Graph & Decision Navigator

**Status: implementation specification, not a report of measured results.** Extends 11 §2 W3. Use existing 09/09a/10 decision records, archive, F0/C0 contracts and actual Scheduler state; do not redesign search or modify benchmark execution. Any limits shown (2 anchors / 9 candidates) refer to the current planned expansion interface, not new hard budgets. No assumed Round 2 or final winner in a real export.

## 1. Main visualization

```mermaid
flowchart LR
    subgraph R0["Round 0 · shared read-only seeds"]
        S["9 seed configurations"] --> F0["Verified baseline F0"]
    end
    subgraph R1["Round 1"]
        direction TB
        L1["LLM decision"] --> LA1["Accepted anchors ≤ 2"] --> LC1["Expanded candidates ≤ 9"] --> LF1["Measured results + F0"]
        B1["Basic decision"] --> BA1["Accepted anchors ≤ 2"] --> BC1["Expanded candidates ≤ 9"] --> BF1["Measured results + F0"]
    end
    subgraph R2["Round 2"]
        direction TB
        L2["LLM decision"] --> LA2["Accepted anchors"] --> LC2["Expanded candidates"] --> LF2["Measured results + F0"]
        B2["Basic decision"] --> BA2["Accepted anchors"] --> BC2["Expanded candidates"] --> BF2["Measured results + F0"]
    end
    F0 --> L1
    F0 --> B1
    LF1 --> L2
    BF1 --> B2
    LF2 --> LN["Next round or stop + confirmation"]
    BF2 --> BN["Next round or stop + confirmation"]
    S -. "Older parent, if logged" .-> LA2
    classDef llm fill:#e1edff,stroke:#4268a8,color:#142a48;
    classDef basic fill:#e4f4e9,stroke:#44835b,color:#193a28;
    classDef shared fill:#f1f3f6,stroke:#798598,color:#243044;
    class L1,LA1,LC1,LF1,L2,LA2,LC2,LF2,LN llm;
    class B1,BA1,BC1,BF1,B2,BA2,BC2,BF2,BN basic;
    class S,F0 shared;
```

This is a schematic example of the graph structure, not an experimental trace. In the actual HTML, use a horizontally layered DAG with round columns, shared Round 0 at the left and independently expandable LLM/Basic lanes. Every edge represents a recorded relationship. Older parents may connect across multiple columns; do not assume a candidate in Round r must descend from Round r−1. Do not render a shared seed node unless the snapshot/measurement identity really is shared; otherwise show matched seeds separately.

### Graph modes

| Mode | Nodes | Edges | Purpose |
|---|---|---|---|
| Round overview (default) | Round cards, baseline, stop/confirmation | Actual predecessor/successor in each branch | Jump directly to a round, see progress, budget and stop reason |
| Candidate lineage | Measured/attempted candidates, proposal/anchor instances, expansion nodes | Verified parent→proposal, anchor→expanded candidate | See exactly how parameters change between rounds |
| Decision evidence | Selected F0 snapshot, decision, attempts/retries, accepted C0, optional evidence links | Feedback consumption, proposal output, rejection/duplicate reference | Explain what the decision used and why the proposal was accepted/rejected |

Overview may collapse a round into one card; expand in place to show all anchors and measured candidates, including failed and rejected attempts through an expandable section. Evidence references are contextual links, not candidate parentage or causal dependency. A winner that carries over from an earlier round is a reference to its original node, not a new measurement. A repeated proposal refers back to the measured candidate; never create a second measured node unless a separate actual run exists. Show no fictitious edges when logs lack parent/anchor attribution.

## 2. Example round card and inspection

| Card / node | Display |
|---|---|
| Round summary | Branch, round ID/status, accepted anchors, expanded/attempted/valid candidates, cumulative valid count, best-so-far reference, pass count/total, no-trace TPOT, comparable package J/100, delta from prior incumbent, budget consumed, stop reason if present |
| Candidate | Stable ID, concise config diff, requested/effective state, pass count/total, median no-trace TPOT, J/100 if comparable, repetition spread and trace availability |
| Anchor / proposal | Attempt ID, origin (LLM/Basic/fallback), parent ID or unknown, requested changes, accepted/rejected/duplicate state, reason and evidence links; no metrics until measured |
| Decision | Policy, actual F0 hash/reference, included history IDs (if logged), response/retry status, elapsed decision time, budget and selection reason |
| Stop / confirmation | Actual scheduler reason and scope; confirmation measurements separate from search and inaccessible to F0 |

Use the authoritative plan-10 comparator for winner and ranking. Color branch by policy (LLM blue, Basic green), state by icon/border/text, selected metric by optional heat scale; never encode missing energy as zero or better rank. Candidate delta is between comparable observed results, not a predicted gain. Keep same-budget comparisons on the common cumulative completed-candidate count rather than aligning round numbers as if equal effort.

### Node/edge interactions (mandatory)

- Click a round card or column header: navigate to that exact branch/round; expand/collapse; preserve selection when switching workspaces. Previous/Next follows the recorded branch order; shared Round 0 opens the baseline; first/last and stop handled explicitly.
- Click a candidate: open Inspector with eight search axes, requested/effective config, clean results, per-task scores, energy, diagnostic summary, repetition IDs, source refs. Buttons jump to corresponding Config Map cell, Execution Timeline and Evidence Registry; return restores graph viewport.
- Click a lineage edge: show parent→child parameter diff (old/new values, changed-axis count), actual measurement delta only if comparable, origin and raw decision/expansion record. Highlight complete verified upstream/downstream path; use an optional ±2-round viewport around selection (CGRA-style window navigation) and allow jumping to an older parent outside the window.
- Click a decision: show F0 as actually submitted to policy (including selected history if truncated), rule/LLM reasoning summary, response, accepted/rejected anchors, retries/duplicate evidence and expansion provenance. Redact unavailable or held-out inputs; do not reconstruct a prompt from later archive contents and call it the original.
- Filters: branch (both/LLM/Basic), rounds, winner lineage, anchor/expansion origin, state, changed axis; show rejected proposals on demand. Zoom/pan, fit, keyboard previous/next, direct round selector. Provide a tabular accessibility/export fallback. Use URL hash or equivalent local selection state for deep links to branch/round/candidate.

## 3. Graph projection contract

This is a versioned **read-only dashboard projection**, not a second archive or new F0/C0 contract. Map onto existing persisted fields. Source identity includes experiment ID/branch; a config hash alone is not a unique graph node across branches. IDs for proposal attempts, decision calls, expansions and measurements must remain distinct. Shared baseline provenance must be verified before coalescing display nodes.

| Object | Required projection fields (nullable if source cannot prove) |
|---|---|
| RoundNode | node_id, experiment_id, branch, round_id, status, previous_round_ref, decision_ref, candidate_refs, incumbent_ref, counts, budget, stop_reason, evidence_refs |
| CandidateNode | node_id, experiment_id, branch, round_id, candidate_id, config_hash, requested/effective config refs, outcome/metric refs, run_refs, state |
| ProposalNode | node_id, decision_id, attempt_id, parent_ref, proposed_config_ref, origin, accepted state, rejection/duplicate reason, source_ref |
| DecisionNode | node_id, round_id, branch, policy, f0_ref/hash, response_ref, retry refs, accepted anchor refs, latency if observed |
| Edge | edge_id, from_node, to_node, relation, origin, changed_axes (when defined), evidence_refs, verification status |

Allowed edge relations: `round_next`, `feedback_input`, `proposed_from`, `expanded_from`, `materialized_as`, `duplicate_of`, `incumbent_reference`, `confirmed_as`. Round transition and lineage layers are distinct. Duplicate and incumbent links are reference edges, not new causal DAG edges. Do not infer parent solely from similar config or chronological proximity. `unknown` parent is rendered unlinked with a missing reason. Keep raw source records immutable; if old archives do not persist provenance, display partial graph and report the gap. Add only optional future logging at the existing decision/expansion boundary if needed, with no change to decisions or timing protocol.

## 4. Offline HTML implementation

Reuse current dashboard exporter/template. Recommended local SVG + JS with deterministic round-column and branch-lane layout (no external service/CDN). For many candidates, collapse round groups, render selected window, and lazily expand evidence. Do not make a force-directed hairball the default. Keep cross-round parent edges visible using offscreen continuation markers when clipped. Export `round_graph.json` with compact node/edge index plus bounded evidence refs; single-file HTML can embed it. Large raw traces remain in scoped existing exports. Mermaid source is a design reference only, not the runtime graph renderer.

Suggested additive files (adapt to actual tree):

```text
src/edgellm/dashboard/
  export.py                  # extend existing exporter
  round_graph.py             # archive -> validated graph projection
  templates/
    round_graph.js           # layout, click navigation, filters
    round_graph.css          # reuse dashboard style tokens
results/<experiment>/observatory/
  round_graph.json           # or embedded JSON in HTML
  dashboard.html
```

## 5. Implementation / acceptance

| Gate | Work | Pass condition |
|---|---|---|
| 11C-G1 | Audit round/decision/expansion record sources and existing HTML | Reconcile actual IDs and counts; document missing lineage rather than inventing it |
| 11C-G2 | Generate read-only graph index | Same archive gives identical nodes/edges; distinct branches do not share follow-up results; shared baseline dedup only when proven |
| 11C-G3 | Render and implement round-to-round jump | Click Round 0→1→2 and backward; branch selection, expand/collapse, selected round/viewport restoration, keyboard navigation; partial rounds and stop states handled |
| 11C-G4 | Lineage and evidence drill-down | Click candidate/edge→config diff→decision F0→actual run/trace evidence; test older parent across rounds, repeated proposal, rejected anchor, expansion origin, missing source, carried incumbent |
| 11C-G5 | Real archive regression | Compare graph counts to existing archive and scheduler; formal/smoke separate; no held-out leakage, no trace-on ranking, no remeasurement or changes to recommendations; offline HTML works with network disabled |

If actual 09/10 logs are unavailable during development, use explicitly labeled test fixtures for UI tests only. Production output must exclusively reflect real archived records. Plan 11A verifies the real repository's exact field names before implementation.
