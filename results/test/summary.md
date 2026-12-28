| System | Model | Right cause | 95% interval | False blame | All numbers confirmed | Queries | Cost per run |
|---|---|---:|---:|---:|---:|---:|---:|
| no_tools | haiku | 21 of 31 (68%) | 50% to 81% | 0 of 6 | n/a | 0.0 | $0.0008 |
| tools | haiku | 24 of 31 (77%) | 60% to 89% | 0 of 6 | 29 of 31 | 6.0 | $0.0028 |
| tools_runbook | haiku | 31 of 31 (100%) | 89% to 100% | 0 of 6 | 27 of 31 | 7.1 | $0.0034 |
| no_tools | sonnet | 25 of 31 (81%) | 64% to 91% | 0 of 6 | n/a | 0.0 | $0.0118 |
| tools | sonnet | 31 of 31 (100%) | 89% to 100% | 0 of 6 | 30 of 31 | 7.5 | $0.0451 |
| tools_runbook | sonnet | 31 of 31 (100%) | 89% to 100% | 0 of 6 | 29 of 31 | 9.8 | $0.0559 |

Lookup table by alert metric and direction, no model: 17 of 31 (55%).

| Comparison on the same cases | Right | Only the first right | Only the second right | p (exact McNemar) |
|---|---:|---:|---:|---:|
| tools (haiku) against no_tools (haiku) | 24 against 21 of 31 | 4 | 1 | 0.375 |
| tools_runbook (haiku) against tools (haiku) | 31 against 24 of 31 | 7 | 0 | 0.016 |
| tools_runbook (haiku) against no_tools (haiku) | 31 against 21 of 31 | 10 | 0 | 0.002 |
| tools (sonnet) against no_tools (sonnet) | 31 against 25 of 31 | 6 | 0 | 0.031 |
| tools_runbook (sonnet) against tools (sonnet) | 31 against 31 of 31 | 0 | 0 | 1.000 |
| tools_runbook (sonnet) against no_tools (sonnet) | 31 against 25 of 31 | 6 | 0 | 0.031 |
| tools_runbook (sonnet) against tools_runbook (haiku) | 31 against 31 of 31 | 0 | 0 | 1.000 |

| Cause | no_tools haiku | tools haiku | tools_runbook haiku | no_tools sonnet | tools sonnet | tools_runbook sonnet |
|---|---:|---:|---:|---:|---:|---:|
| baseline_artifact | 2 of 3 | 2 of 3 | 3 of 3 | 3 of 3 | 3 of 3 | 3 of 3 |
| bot_traffic | 2 of 3 | 3 of 3 | 3 of 3 | 3 of 3 | 3 of 3 | 3 of 3 |
| broad_change | 3 of 3 | 3 of 3 | 3 of 3 | 2 of 3 | 3 of 3 | 3 of 3 |
| catalog_outage | 0 of 3 | 0 of 3 | 3 of 3 | 1 of 3 | 3 of 3 | 3 of 3 |
| duplicate_events | 2 of 3 | 3 of 3 | 3 of 3 | 2 of 3 | 3 of 3 | 3 of 3 |
| duplicate_orders | 3 of 3 | 3 of 3 | 3 of 3 | 3 of 3 | 3 of 3 | 3 of 3 |
| missing_event_type | 3 of 3 | 3 of 3 | 3 of 3 | 3 of 3 | 3 of 3 | 3 of 3 |
| new_visitor_surge | 3 of 4 | 3 of 4 | 4 of 4 | 2 of 4 | 4 of 4 | 4 of 4 |
| promotion | 3 of 3 | 2 of 3 | 3 of 3 | 3 of 3 | 3 of 3 | 3 of 3 |
| tracking_outage | 0 of 3 | 2 of 3 | 3 of 3 | 3 of 3 | 3 of 3 | 3 of 3 |
