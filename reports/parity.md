# Parity: the v2.5.1 extract against the v2.8 extract

**SYNTHETIC DATA. Not results from any client.**

The same run was read twice: once from the v2.8 messages and once from the v2.5.1 messages. Each rule must flag the same records both times.

| rule | flags, v2.8 | flags, v2.5.1 | only in v2.8 | only in v2.5.1 | same records |
|---|---:|---:|---:|---:|---|
| E01 | 153 | 153 | 0 | 0 | yes |
| E02 | 44 | 44 | 0 | 0 | yes |
| E03 | 99 | 99 | 0 | 0 | yes |
| E04 | 79 | 79 | 0 | 0 | yes |
| E05 | 1218 | 1218 | 0 | 0 | yes |
| E06 | 859 | 859 | 0 | 0 | yes |
| E07 | 297 | 297 | 0 | 0 | yes |
| E08 | 152 | 152 | 0 | 0 | yes |
| E09 | 181 | 181 | 0 | 0 | yes |
| E11 | 138 | 138 | 0 | 0 | yes |
| E12 | 100 | 100 | 0 | 0 | yes |
| E13 | 60 | 60 | 0 | 0 | yes |
| E14 | 54 | 54 | 0 | 0 | yes |
| E15 | 142 | 142 | 0 | 0 | yes |

Total flags: 3,576 from v2.8 and 3,576 from v2.5.1.
Every rule raised at least one flag.
Result: the two forms agree on every rule.

Run directory `data/generated/injected`. The v2.5.1 pass took 989 s.
