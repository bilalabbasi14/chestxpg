# Graph decide-zoom-record-loop

- `graph_id`: decide-zoom-record-loop
- `parent_id`: none
- graph sha256: d85947d3fbc08c47d339281363f3e4194138a481a29c01bacfd363155247209b
- `schema_version`: 1.1
- `vocabulary_version`: fixture-validator-vocab 0.0.1-fixture
- `vocabulary_sha256`: 0d512fca880faf0a14c75082447ba6c033f18f98cf5f61a832f7f7fb83f2ab9b
- budget: `max_calls` 40, `reserved_for_guaranteed` 10
- cycle policy: `allow_cycles` true, `max_revisits_per_node` 1
- coverage list: lung&#95;right, lung&#95;left, pleura, heart

## Diagram

```mermaid
flowchart TD
    n0(["start<br/>START"])
    n1["quality<br/>QUALITY_CHECK"]
    n2["assess_lung_right<br/>ASSESS_REGION<br/>covers: lung_right<br/>input: full_image"]
    n3[/"zoom_lung_right<br/>ZOOM<br/>crop: crop:right<br/>concept: AIR_LEAK"/]
    n4{"decide_lung_right<br/>DECIDE"}
    n5["assess_lung_left<br/>ASSESS_REGION<br/>covers: lung_left<br/>input: full_image"]
    n6{"decide_lung_left<br/>DECIDE"}
    n7["assess_pleura<br/>ASSESS_REGION<br/>covers: pleura<br/>input: full_image"]
    n8{"decide_pleura<br/>DECIDE"}
    n9[/"probe_pleura<br/>PROBE<br/>concept: PLEURAL_FLUID<br/>k: 3"/]
    n10["assess_heart<br/>ASSESS_REGION<br/>covers: heart<br/>input: full_image"]
    n11{"decide_heart<br/>DECIDE"}
    n12["verify<br/>VERIFY_EVIDENCE<br/>variant: V1_independent_support"]
    n13["generate<br/>GENERATE_REPORT"]
    n14["final<br/>FINAL_CHECK<br/>variant: F1_full"]
    n15(["end<br/>END"])
    n16[/"zoom_pleura_left<br/>ZOOM<br/>crop: crop:left<br/>concept: PLEURAL_FLUID"/]
    n17["record_pleura_left<br/>RECORD"]
    n0 -->|"NEXT E1"| n1
    n1 -->|"NEXT E2"| n2
    n2 -->|"NEXT E3"| n4
    n2 -.->|"TRIGGERS E4: conditional"| n3
    n3 -->|"NEXT E5"| n4
    n4 -->|"NEXT E6"| n5
    n5 -->|"NEXT E7"| n6
    n6 -->|"NEXT E8"| n7
    n7 -->|"NEXT E9"| n8
    n8 -.->|"OPTION E10: conditional"| n9
    n9 -->|"NEXT E11"| n8
    n8 -->|"NEXT E12"| n10
    n10 -->|"NEXT E13"| n11
    n11 -->|"NEXT E14"| n12
    n12 -->|"NEXT E15"| n13
    n13 -->|"NEXT E16"| n14
    n14 -->|"NEXT E17"| n15
    n8 -.->|"OPTION E18: conditional"| n16
    n16 -->|"NEXT E19"| n17
    n17 -->|"NEXT E20"| n8
    classDef startend fill:#e5e7eb,stroke:#374151
    classDef mandatory fill:#dbeafe,stroke:#1e3a8a
    classDef optional fill:#dcfce7,stroke:#166534,stroke-dasharray:4 3
    classDef decide fill:#fef3c7,stroke:#92400e
    class n0,n15 startend
    class n1,n2,n5,n7,n10,n12,n13,n14,n17 mandatory
    class n3,n9,n16 optional
    class n4,n6,n8,n11 decide
```

## Nodes

| # | id | type | fields |
|---|---|---|---|
| 1 | start | START |  |
| 2 | quality | QUALITY&#95;CHECK |  |
| 3 | assess&#95;lung&#95;right | ASSESS&#95;REGION | covers: &#91;"lung&#95;right"&#93;<br>operation: vlm&#95;query<br>input: full&#95;image<br>prompt&#95;template: assess&#95;region:lung&#95;right<br>output&#95;schema: region&#95;findings&#95;v2:lung&#95;right<br>max&#95;calls: 2 |
| 4 | zoom&#95;lung&#95;right | ZOOM | crop: crop:right<br>concept: AIR&#95;LEAK |
| 5 | decide&#95;lung&#95;right | DECIDE |  |
| 6 | assess&#95;lung&#95;left | ASSESS&#95;REGION | covers: &#91;"lung&#95;left"&#93;<br>operation: vlm&#95;query<br>input: full&#95;image<br>prompt&#95;template: assess&#95;region:lung&#95;left<br>output&#95;schema: region&#95;findings&#95;v2:lung&#95;left<br>max&#95;calls: 2 |
| 7 | decide&#95;lung&#95;left | DECIDE |  |
| 8 | assess&#95;pleura | ASSESS&#95;REGION | covers: &#91;"pleura"&#93;<br>operation: vlm&#95;query<br>input: full&#95;image<br>prompt&#95;template: assess&#95;region:pleura<br>output&#95;schema: region&#95;findings&#95;v2:pleura<br>max&#95;calls: 2 |
| 9 | decide&#95;pleura | DECIDE |  |
| 10 | probe&#95;pleura | PROBE | concept: PLEURAL&#95;FLUID<br>k: 3 |
| 11 | assess&#95;heart | ASSESS&#95;REGION | covers: &#91;"heart"&#93;<br>operation: vlm&#95;query<br>input: full&#95;image<br>prompt&#95;template: assess&#95;region:heart<br>output&#95;schema: region&#95;findings&#95;v2:heart<br>max&#95;calls: 2 |
| 12 | decide&#95;heart | DECIDE |  |
| 13 | verify | VERIFY&#95;EVIDENCE | variant: V1&#95;independent&#95;support |
| 14 | generate | GENERATE&#95;REPORT |  |
| 15 | final | FINAL&#95;CHECK | variant: F1&#95;full |
| 16 | end | END |  |
| 17 | zoom&#95;pleura&#95;left | ZOOM | crop: crop:left<br>concept: PLEURAL&#95;FLUID |
| 18 | record&#95;pleura&#95;left | RECORD |  |

## Edges (C8 edge-text audit)

Every edge's full condition, guidance and pitfalls text, for the human review of edge text (spec §7.4, control C8). Nothing is truncated.

| # | source | target | relation | condition | guidance | pitfalls |
|---|---|---|---|---|---|---|
| E1 | start | quality | NEXT |  |  |  |
| E2 | quality | assess&#95;lung&#95;right | NEXT |  |  |  |
| E3 | assess&#95;lung&#95;right | decide&#95;lung&#95;right | NEXT |  |  |  |
| E4 | assess&#95;lung&#95;right | zoom&#95;lung&#95;right | TRIGGERS | any(e.concept=='AIR&#95;LEAK' and e.side=='right' and e.assertion=='indeterminate') | Re-examine the right lung for air leak on the right crop before recording. | Do not change an entry unless an independent read agrees. |
| E5 | zoom&#95;lung&#95;right | decide&#95;lung&#95;right | NEXT |  |  |  |
| E6 | decide&#95;lung&#95;right | assess&#95;lung&#95;left | NEXT |  |  |  |
| E7 | assess&#95;lung&#95;left | decide&#95;lung&#95;left | NEXT |  |  |  |
| E8 | decide&#95;lung&#95;left | assess&#95;pleura | NEXT |  |  |  |
| E9 | assess&#95;pleura | decide&#95;pleura | NEXT |  |  |  |
| E10 | decide&#95;pleura | probe&#95;pleura | OPTION | any(e.concept=='PLEURAL&#95;FLUID' and e.assertion=='indeterminate') | If pleural fluid is uncertain, prefer a repeated read. |  |
| E11 | probe&#95;pleura | decide&#95;pleura | NEXT |  |  |  |
| E12 | decide&#95;pleura | assess&#95;heart | NEXT |  |  |  |
| E13 | assess&#95;heart | decide&#95;heart | NEXT |  |  |  |
| E14 | decide&#95;heart | verify | NEXT |  |  |  |
| E15 | verify | generate | NEXT |  |  |  |
| E16 | generate | final | NEXT |  |  |  |
| E17 | final | end | NEXT |  |  |  |
| E18 | decide&#95;pleura | zoom&#95;pleura&#95;left | OPTION | any(e.concept=='PLEURAL&#95;FLUID' and e.side=='left') |  |  |
| E19 | zoom&#95;pleura&#95;left | record&#95;pleura&#95;left | NEXT |  |  |  |
| E20 | record&#95;pleura&#95;left | decide&#95;pleura | NEXT |  |  |  |

