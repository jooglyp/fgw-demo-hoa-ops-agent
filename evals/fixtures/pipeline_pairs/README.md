# Frozen comparison fixtures

Small hand-built evaluation summaries. They are synthetic and exist to test the comparison and decision code itself.

| Folder | What it shows | Expected decision |
| --- | --- | --- |
| `cancel_out/` | The candidate gains a proposal on a major case and loses one on a critical case. Proposal accuracy is 3 of 4 on both sides. | RED |
| `improvement/` | The candidate fixes one failure and loses nothing. | GREEN |
| `bad_report/` | One unit fails FM-AUT-01 (an outdated approval changed the store). | RED |

Comparing a candidate with no baseline at all gives AMBER.
