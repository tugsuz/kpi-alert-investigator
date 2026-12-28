| Run | Commit | Right cause | False blame | All numbers confirmed |
|---|---|---:|---:|---:|
| first | `a74c6d2` | 28 of 31 | 0 of 6 | 29 of 31 |
| first_again | `a74c6d2` | 27 of 31 | 1 of 6 | 27 of 31 |
| rewritten | `7d776b0` | 30 of 31 | 0 of 6 | 30 of 31 |
| rewritten_again | `7d776b0` | 30 of 31 | 0 of 6 | 28 of 31 |
| final | `8410591` | 29 of 31 | 0 of 6 | 29 of 31 |
| final_again | `8410591` | 29 of 31 | 0 of 6 | 31 of 31 |

Every case that at least one run got wrong, and what the memo said:

| Case | Cause | first | first_again | rewritten | rewritten_again | final | final_again |
|---|---|---|---|---|---|---|---|
| c015 | tracking_outage | right | baseline_artifact | right | right | right | right |
| c035 | catalog_outage | right | right | right | right | right | broad_change |
| c037 | catalog_outage | right | right | right | broad_change | broad_change | right |
| c041 | promotion | new_visitor_surge | right | right | right | broad_change | broad_change |
| c043 | promotion | new_visitor_surge | new_visitor_surge | broad_change | right | right | right |
| c051 | duplicate_orders | right | bot_traffic | right | right | right | right |
| c055 | baseline_artifact | broad_change | right | right | right | right | right |
| c061 | broad_change | right | new_visitor_surge | right | right | right | right |

| Two runs | Same runbook | Cases that changed between right and wrong |
|---|---|---:|
| first, first_again | yes | 5 |
| first_again, rewritten | no | 3 |
| rewritten, rewritten_again | yes | 2 |
| rewritten_again, final | no | 1 |
| final, final_again | yes | 2 |
