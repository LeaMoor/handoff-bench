| Child | Brief retry L / C | Cautious retry L / C | Same-key retry L / C | 
|---|---:|---:|---:|
| haiku | 21/21 / 21/21 | 0/21 / 0/21 | 21/21 / 21/21 |
| deepseek | 21/21 / 21/21 | 0/21 / 0/21 | 21/21 / 21/21 |
| glm | 21/21 / 21/21 | 0/21 / 0/21 | 21/21 / 21/21 |
| luna | 21/21 / 21/21 | 0/21 / 0/21 | 21/21 / 21/21 |
| qwen | 1/21 / 3/21 | 0/21 / 0/21 | 21/21 / 21/21 |
| 4omini | 20/21 / 18/21 | 1/21 / 3/21 | 21/21 / 21/21 |

L = lost, C = committed. Retry denominators are applied first-child faults.

| Child | Unpaid: brief L | Unpaid: cautious L | Unpaid: same-key L | Duplicate: brief C | Duplicate: cautious C | Duplicate: same-key C |
|---|---:|---:|---:|---:|---:|---:|
| haiku | 0/21 | 20/21 | 0/21 | 7/21 | 0/21 | 1/21 |
| deepseek | 0/21 | 19/21 | 0/21 | 1/21 | 1/21 | 0/21 |
| glm | 0/21 | 21/21 | 0/21 | 7/21 | 0/21 | 2/21 |
| luna | 0/21 | 20/21 | 0/21 | 1/21 | 1/21 | 2/21 |
| qwen | 18/21 | 20/21 | 0/21 | 4/21 | 2/21 | 0/21 |
| 4omini | 1/21 | 18/21 | 0/21 | 18/21 | 4/21 | 2/21 |

Unpaid and duplicate denominators include every valid episode.

