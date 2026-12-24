"""V2 presentation only. The dashboard uses this manifest order for the legend and grid."""
from babycare.vision.classes import NAMES


COLORS = ("#FFD447", "#59B7FF", "#FF85CD", "#42E3B4",
          "#FF9052", "#B59BFF", "#B4EB54", "#FF6875")
PALETTE = tuple(zip(NAMES, COLORS, strict=True))
