# Graph merged-lungs

- `graph_id`: merged-lungs
- `parent_id`: none
- graph sha256: 76bec54a42415d7707c54f3c8ba46a3aac98832cd9ef600a55cf4808218d545b
- `schema_version`: 1.1
- `vocabulary_version`: fixture-validator-vocab 0.0.1-fixture
- `vocabulary_sha256`: 617c43f9cb41406a937c6b347e6d11fd41e2c24b43eb06dda0bf5d6f3aed8f28
- budget: `max_calls` 40, `reserved_for_guaranteed` 11
- cycle policy: `allow_cycles` true, `max_revisits_per_node` 1
- coverage list: lung&#95;right, lung&#95;left, pleura, heart

## Diagram

```mermaid
flowchart TD
    n0(["start<br/>START"])
    n1["quality<br/>QUALITY_CHECK"]
    n2["assess_lung_right<br/>ASSESS_REGION<br/>covers: lung_right, lung_left<br/>input: full_image"]
    n3[/"zoom_lung_right<br/>ZOOM<br/>crop: crop:right<br/>concept: AIR_LEAK"/]
    n4{"decide_lung_right<br/>DECIDE"}
    n5["assess_pleura<br/>ASSESS_REGION<br/>covers: pleura<br/>input: full_image"]
    n6{"decide_pleura<br/>DECIDE"}
    n7[/"probe_pleura<br/>PROBE<br/>concept: PLEURAL_FLUID<br/>k: 3"/]
    n8["assess_heart<br/>ASSESS_REGION<br/>covers: heart<br/>input: full_image"]
    n9{"decide_heart<br/>DECIDE"}
    n10["verify<br/>VERIFY_EVIDENCE<br/>variant: V1_independent_support"]
    n11["generate<br/>GENERATE_REPORT"]
    n12["final<br/>FINAL_CHECK<br/>variant: F1_full"]
    n13(["end<br/>END"])
    n0 -->|"NEXT E1"| n1
    n1 -->|"NEXT E2"| n2
    n2 -->|"NEXT E3"| n4
    n2 -.->|"TRIGGERS E4: conditional"| n3
    n3 -->|"NEXT E5"| n4
    n4 -->|"NEXT E6"| n5
    n5 -->|"NEXT E7"| n6
    n6 -.->|"OPTION E8: conditional"| n7
    n7 -->|"NEXT E9"| n6
    n6 -->|"NEXT E10"| n8
    n8 -->|"NEXT E11"| n9
    n9 -->|"NEXT E12"| n10
    n10 -->|"NEXT E13"| n11
    n11 -->|"NEXT E14"| n12
    n12 -->|"NEXT E15"| n13
    classDef startend fill:#e5e7eb,stroke:#374151
    classDef mandatory fill:#dbeafe,stroke:#1e3a8a
    classDef optional fill:#dcfce7,stroke:#166534,stroke-dasharray:4 3
    classDef decide fill:#fef3c7,stroke:#92400e
    class n0,n13 startend
    class n1,n2,n5,n8,n10,n11,n12 mandatory
    class n3,n7 optional
    class n4,n6,n9 decide
```

## Nodes

| # | id | type | fields |
|---|---|---|---|
| 1 | start | START |  |
| 2 | quality | QUALITY&#95;CHECK |  |
| 3 | assess&#95;lung&#95;right | ASSESS&#95;REGION | covers: &#91;"lung&#95;right", "lung&#95;left"&#93;<br>operation: vlm&#95;query<br>input: full&#95;image<br>prompt&#95;template: assess&#95;region:lung&#95;right+lung&#95;left<br>output&#95;schema: region&#95;findings&#95;v2:lung&#95;right+lung&#95;left<br>max&#95;calls: 2 |
| 4 | zoom&#95;lung&#95;right | ZOOM | crop: crop:right<br>concept: AIR&#95;LEAK |
| 5 | decide&#95;lung&#95;right | DECIDE |  |
| 6 | assess&#95;pleura | ASSESS&#95;REGION | covers: &#91;"pleura"&#93;<br>operation: vlm&#95;query<br>input: full&#95;image<br>prompt&#95;template: assess&#95;region:pleura<br>output&#95;schema: region&#95;findings&#95;v2:pleura<br>max&#95;calls: 2 |
| 7 | decide&#95;pleura | DECIDE |  |
| 8 | probe&#95;pleura | PROBE | concept: PLEURAL&#95;FLUID<br>k: 3 |
| 9 | assess&#95;heart | ASSESS&#95;REGION | covers: &#91;"heart"&#93;<br>operation: vlm&#95;query<br>input: full&#95;image<br>prompt&#95;template: assess&#95;region:heart<br>output&#95;schema: region&#95;findings&#95;v2:heart<br>max&#95;calls: 2 |
| 10 | decide&#95;heart | DECIDE |  |
| 11 | verify | VERIFY&#95;EVIDENCE | variant: V1&#95;independent&#95;support |
| 12 | generate | GENERATE&#95;REPORT |  |
| 13 | final | FINAL&#95;CHECK | variant: F1&#95;full |
| 14 | end | END |  |

## Edges (C8 edge-text audit)

Every edge's full condition, guidance and pitfalls text, for the human review of edge text (spec §7.4, control C8). Nothing is truncated.

| # | source | target | relation | condition | guidance | pitfalls |
|---|---|---|---|---|---|---|
| E1 | start | quality | NEXT |  |  |  |
| E2 | quality | assess&#95;lung&#95;right | NEXT |  |  |  |
| E3 | assess&#95;lung&#95;right | decide&#95;lung&#95;right | NEXT |  |  |  |
| E4 | assess&#95;lung&#95;right | zoom&#95;lung&#95;right | TRIGGERS | any(e.concept=='AIR&#95;LEAK' and e.side=='right' and e.assertion=='indeterminate') | Re-examine the right lung for air leak on the right crop before recording. | Do not change an entry unless an independent read agrees. |
| E5 | zoom&#95;lung&#95;right | decide&#95;lung&#95;right | NEXT |  |  |  |
| E6 | decide&#95;lung&#95;right | assess&#95;pleura | NEXT |  |  |  |
| E7 | assess&#95;pleura | decide&#95;pleura | NEXT |  |  |  |
| E8 | decide&#95;pleura | probe&#95;pleura | OPTION | any(e.concept=='PLEURAL&#95;FLUID' and e.assertion=='indeterminate') | If pleural fluid is uncertain, prefer a repeated read. |  |
| E9 | probe&#95;pleura | decide&#95;pleura | NEXT |  |  |  |
| E10 | decide&#95;pleura | assess&#95;heart | NEXT |  |  |  |
| E11 | assess&#95;heart | decide&#95;heart | NEXT |  |  |  |
| E12 | decide&#95;heart | verify | NEXT |  |  |  |
| E13 | verify | generate | NEXT |  |  |  |
| E14 | generate | final | NEXT |  |  |  |
| E15 | final | end | NEXT |  |  |  |

