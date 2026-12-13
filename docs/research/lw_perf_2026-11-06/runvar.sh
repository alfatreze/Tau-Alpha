#!/bin/sh
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 alfatreze
# usage: runvar.sh VARIANT P FS NF
python3 /private/tmp/claude-501/-Users-abel-santos-Downloads-DEV-PROJECTS-Tau-Alpha-tau-alpha/036ebf59-daf1-46c1-b184-88211aebc63a/scratchpad/profsim2.py /private/tmp/claude-501/-Users-abel-santos-Downloads-DEV-PROJECTS-Tau-Alpha-tau-alpha/036ebf59-daf1-46c1-b184-88211aebc63a/scratchpad/lw/pk_$2_$3_$4.elf /private/tmp/claude-501/-Users-abel-santos-Downloads-DEV-PROJECTS-Tau-Alpha-tau-alpha/036ebf59-daf1-46c1-b184-88211aebc63a/scratchpad/lwv_$1.tmpk /private/tmp/claude-501/-Users-abel-santos-Downloads-DEV-PROJECTS-Tau-Alpha-tau-alpha/036ebf59-daf1-46c1-b184-88211aebc63a/scratchpad/lwv_$1.elf 2>/dev/null | grep -E "^(TOTAL|MISSES)" | tr '\n' ' ' > /private/tmp/claude-501/-Users-abel-santos-Downloads-DEV-PROJECTS-Tau-Alpha-tau-alpha/036ebf59-daf1-46c1-b184-88211aebc63a/scratchpad/lw/pkv_$1_$2_$3_$4.txt
