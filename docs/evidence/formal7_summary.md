## Experiment 7 FULL PASS | 118 assertions proved + FIFO history | 23 covers reached | 8/8 mutations detected

| Scope | Inductive assertions | Reached covers |
| --- | ---: | ---: |
| core | 57 | 11 |
| host | 17 | 4 |
| fifo | 7 | 4 |
| top | 10 | 3 |
| responder | 27 | 1 |

The original FIFO history property set passed separate SAT induction.

The 16-word responder was proved for a single sampled pulse of 1 to 65,536 clocks. First high at F+5, high for four clocks, then rearmed.

Mutation logs intentionally include FAILED. Each expected assertion and its counterexample trace were checked.

| Temporary mutation | Detected by | BMC step |
| --- | --- | ---: |
| bad_imem | word_intact | 2 |
| clobber_mask | mask_data | 6 |
| extra_tick | duration | 6 |
| late_timeout | timeout_exact | 7 |
| open_drain | od_release | 7 |
| partial_start | start_complete | 4 |
| pc_limit | no_falloff | 3 |
| reject_exchange | full_exchange | 9 |
