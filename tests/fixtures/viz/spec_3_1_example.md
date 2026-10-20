# Graph seed-v1

- `graph_id`: seed-v1
- `parent_id`: none
- graph sha256: f89f355069f9712edf2ed09f281e39e94d4ec81f60da30fb8006e3f582bfdc0c
- `schema_version`: 1.1
- `vocabulary_version`: vocab-1.0.0 (frozen; sha256 recorded)
- `vocabulary_sha256`: not recorded
- budget: `max_calls` &lt;set from P0&gt;, `reserved_for_guaranteed` &lt;computed&gt;
- cycle policy: `allow_cycles` true, `max_revisits_per_node` 1
- coverage list: airway&#95;mediastinum, lung&#95;right, lung&#95;left, pleura, heart, bones&#95;soft&#95;tissue, devices

## Diagram

```mermaid
flowchart TD
    n0["assess_pleura<br/>ASSESS_REGION<br/>covers: pleura<br/>input: full_image"]
    n1["verify<br/>VERIFY_EVIDENCE<br/>variant: V1_independent_support"]
    m0["missing node<br/>zoom_pleura_left"]
    n0 -.->|"TRIGGERS E1: conditional"| m0
    classDef mandatory fill:#dbeafe,stroke:#1e3a8a
    classDef missing fill:#fee2e2,stroke:#991b1b,stroke-dasharray:2 2
    class n0,n1 mandatory
    class m0 missing
```

## Problems

- edge E1 target zoom&#95;pleura&#95;left is not a node of this graph

## Nodes

| # | id | type | fields |
|---|---|---|---|
| 1 | assess&#95;pleura | ASSESS&#95;REGION | covers: &#91;"pleura"&#93;<br>operation: vlm&#95;query<br>input: full&#95;image<br>prompt&#95;template: assess&#95;region:pleura<br>output&#95;schema: region&#95;findings&#95;v2:pleura<br>max&#95;calls: 2 |
| 2 | verify | VERIFY&#95;EVIDENCE | variant: V1&#95;independent&#95;support |

## Edges (C8 edge-text audit)

Every edge's full condition, guidance and pitfalls text, for the human review of edge text (spec §7.4, control C8). Nothing is truncated.

| # | source | target | relation | condition | guidance | pitfalls |
|---|---|---|---|---|---|---|
| E1 | assess&#95;pleura | zoom&#95;pleura&#95;left | TRIGGERS | any(e.concept=='PLEURAL&#95;EFFUSION' and e.side in &#91;'left','bilateral'&#93; and e.assertion=='indeterminate') | Re-examine the left costophrenic region on the left-hemithorax crop before recording. | Do not change an entry unless the re-read is independent and agrees with another source. |

