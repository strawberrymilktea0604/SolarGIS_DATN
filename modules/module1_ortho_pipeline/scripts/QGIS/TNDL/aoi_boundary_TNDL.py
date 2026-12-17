from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from qgis_common import create_padded_aoi

if __name__ == "__main__":
    create_padded_aoi("Thuận Nam Đức Long (TNDL)")
