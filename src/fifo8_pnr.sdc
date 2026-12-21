# SPDX-License-Identifier: Apache-2.0
# Reserve one load for late antenna repair on nets with a library limit of 8.
# Keep the clock, I/O and all other constraints from the flow.
source $::env(FALLBACK_SDC)
set_max_fanout 7 [current_design]
