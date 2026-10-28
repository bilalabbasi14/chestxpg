# Graph no-quality-check

- `graph_id`: no-quality-check
- `parent_id`: none
- graph sha256: e1a412b555b5386ac102160e1e3603f76f429730050640ad35615351492eefd5
- `schema_version`: 1.1
- `vocabulary_version`: fixture-validator-vocab 0.0.1-fixture
- `vocabulary_sha256`: 617c43f9cb41406a937c6b347e6d11fd41e2c24b43eb06dda0bf5d6f3aed8f28
- budget: `max_calls` 40, `reserved_for_guaranteed` 13
- cycle policy: `allow_cycles` true, `max_revisits_per_node` 1
- coverage list: lung&#95;right, lung&#95;left, pleura, heart

## Diagram

```mermaid
flowchart TD
    n0(["start<br/>START"])
    n1["assess_lung_right<br/>ASSESS_REGION<br/>covers: lung_right<br/>input: full_image"]
    n2[/"zoom_lung_right<br/>ZOOM<br/>crop: crop:right<br/>concept: AIR_LEAK"/]
    n3{"decide_lung_right<br/>DECIDE"}
    n4["assess_lung_left<br/>ASSESS_REGION<br/>covers: lung_left<br/>input: full_image"]
    n5{"decide_lung_left<br/>DECIDE"}
    n6["assess_pleura<br/>ASSESS_REGION<br/>covers: pleura<br/>input: full_image"]
    n7{"decide_pleura<br/>DECIDE"}
    n8[/"probe_pleura<br/>PROBE<br/>concept: PLEURAL_FLUID<br/>k: 3"/]
    n9["assess_heart<br/>ASSESS_REGION<br/>covers: heart<br/>input: full_image"]
    n10{"decide_heart<br/>DECIDE"}
    n11["verify<br/>VERIFY_EVIDENCE<br/>variant: V1_independent_support"]
    n12["generate<br/>GENERATE_REPORT"]
    n13["final<br/>FINAL_CHECK<br/>variant: F1_full"]
    n14(["end<br/>END"])
    n0 -->|"NEXT E1"| n1
    n1 -->|"NEXT E2"| n3
    n1 -.->|"TRIGGERS E3: conditional"| n2
    n2 -->|"NEXT E4"| n3
    n3 -->|"NEXT E5"| n4
    n4 -->|"NEXT E6"| n5
    n5 -->|"NEXT E7"| n6
    n6 -->|"NEXT E8"| n7
    n7 -.->|"OPTION E9: conditional"| n8
    n8 -->|"NEXT E10"| n7
    n7 -->|"NEXT E11"| n9
    n9 -->|"NEXT E12"| n10
    n10 -->|"NEXT E13"| n11
    n11 -->|"NEXT E14"| n12
    n12 -->|"NEXT E15"| n13
    n13 -->|"NEXT E16"| n14
    classDef startend fill:#e5e7eb,stroke:#374151
    classDef mandatory fill:#dbeafe,stroke:#1e3a8a
    classDef optional fill:#dcfce7,stroke:#166534,stroke-dasharray:4 3
    classDef decide fill:#fef3c7,stroke:#92400e
    class n0,n14 startend
    class n1,n4,n6,n9,n11,n12,n13 mandatory
    class n2,n8 optional
    class n3,n5,n7,n10 decide
```

## Nodes

| # | id | type | fields |
|---|---|---|---|
| 1 | start | START |  |
| 2 | assess&#95;lung&#95;right | ASSESS&#95;REGION | covers: &#91;"lung&#95;right"&#93;<br>operation: vlm&#95;query<br>input: full&#95;image<br>prompt&#95;template: assess&#95;region:lung&#95;right<br>output&#95;schema: region&#95;findings&#95;v2:lung&#95;right<br>max&#95;calls: 2 |
| 3 | zoom&#95;lung&#95;right | ZOOM | crop: crop:right<br>concept: AIR&#95;LEAK |
| 4 | decide&#95;lung&#95;right | DECIDE |  |
| 5 | assess&#95;lung&#95;left | ASSESS&#95;REGION | covers: &#91;"lung&#95;left"&#93;<br>operation: vlm&#95;query<br>input: full&#95;image<br>prompt&#95;template: assess&#95;region:lung&#95;left<br>output&#95;schema: region&#95;findings&#95;v2:lung&#95;left<br>max&#95;calls: 2 |
| 6 | decide&#95;lung&#95;left | DECIDE |  |
| 7 | assess&#95;pleura | ASSESS&#95;REGION | covers: &#91;"pleura"&#93;<br>operation: vlm&#95;query<br>input: full&#95;image<br>prompt&#95;template: assess&#95;region:pleura<br>output&#95;schema: region&#95;findings&#95;v2:pleura<br>max&#95;calls: 2 |
| 8 | decide&#95;pleura | DECIDE |  |
| 9 | probe&#95;pleura | PROBE | concept: PLEURAL&#95;FLUID<br>k: 3 |
| 10 | assess&#95;heart | ASSESS&#95;REGION | covers: &#91;"heart"&#93;<br>operation: vlm&#95;query<br>input: full&#95;image<br>prompt&#95;template: assess&#95;region:heart<br>output&#95;schema: region&#95;findings&#95;v2:heart<br>max&#95;calls: 2 |
| 11 | decide&#95;heart | DECIDE |  |
| 12 | verify | VERIFY&#95;EVIDENCE | variant: V1&#95;independent&#95;support |
| 13 | generate | GENERATE&#95;REPORT |  |
| 14 | final | FINAL&#95;CHECK | variant: F1&#95;full |
| 15 | end | END |  |

## Edges (C8 edge-text audit)

Every edge's full condition, guidance and pitfalls text, for the human review of edge text (spec §7.4, control C8). Nothing is truncated.

| # | source | target | relation | condition | guidance | pitfalls |
|---|---|---|---|---|---|---|
| E1 | start | assess&#95;lung&#95;right | NEXT |  |  |  |
| E2 | assess&#95;lung&#95;right | decide&#95;lung&#95;right | NEXT |  |  |  |
| E3 | assess&#95;lung&#95;right | zoom&#95;lung&#95;right | TRIGGERS | any(e.concept=='AIR&#95;LEAK' and e.side=='right' and e.assertion=='indeterminate') | Re-examine the right lung for air leak on the right crop before recording. | Do not change an entry unless an independent read agrees. |
| E4 | zoom&#95;lung&#95;right | decide&#95;lung&#95;right | NEXT |  |  |  |
| E5 | decide&#95;lung&#95;right | assess&#95;lung&#95;left | NEXT |  |  |  |
| E6 | assess&#95;lung&#95;left | decide&#95;lung&#95;left | NEXT |  |  |  |
| E7 | decide&#95;lung&#95;left | assess&#95;pleura | NEXT |  |  |  |
| E8 | assess&#95;pleura | decide&#95;pleura | NEXT |  |  |  |
| E9 | decide&#95;pleura | probe&#95;pleura | OPTION | any(e.concept=='PLEURAL&#95;FLUID' and e.assertion=='indeterminate') | If pleural fluid is uncertain, prefer a repeated read. |  |
| E10 | probe&#95;pleura | decide&#95;pleura | NEXT |  |  |  |
| E11 | decide&#95;pleura | assess&#95;heart | NEXT |  |  |  |
| E12 | assess&#95;heart | decide&#95;heart | NEXT |  |  |  |
| E13 | decide&#95;heart | verify | NEXT |  |  |  |
| E14 | verify | generate | NEXT |  |  |  |
| E15 | generate | final | NEXT |  |  |  |
| E16 | final | end | NEXT |  |  |  |

