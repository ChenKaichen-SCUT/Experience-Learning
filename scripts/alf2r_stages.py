"""Run only registered diagnosis and one proposal per slot. Manually audited freezing is a separate command."""

import sys
from alf0_model import hermetic
from alf2r_common import exclusive
from alf2r_diag import diagnose
from alf2r_learn import freeze_assets, generate_arm

if __name__ == "__main__":
    hermetic()
    with exclusive():
        if sys.argv[1] == "learn":
            diagnose()
            generate_arm("G")
            generate_arm("L")
        elif sys.argv[1] == "freeze-assets":
            freeze_assets()
        else:
            raise ValueError(sys.argv[1])
