from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from qgis_common import draw_panel_grid

PANEL_WIDTH = 1.029
PANEL_HEIGHT = 1.982
NUM_ROWS = 4

if __name__ == "__main__":
    draw_panel_grid(PANEL_WIDTH, PANEL_HEIGHT, NUM_ROWS)
