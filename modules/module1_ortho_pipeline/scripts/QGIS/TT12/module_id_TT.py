"""QGIS Sweep-line module ID assignment for TT12 (2 rows = 1 String)."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from module_id_common import assign_module_id_sweep_line  # noqa: E402

if __name__ == "__main__":
    assign_module_id_sweep_line(rows_per_string=2)
