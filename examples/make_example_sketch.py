"""Draws a hand-sketch-style example drawing of a mounting plate (examples/plate_sketch.png)."""

import logging
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Circle, FancyBboxPatch

logging.getLogger("matplotlib.font_manager").setLevel(logging.ERROR)  # xkcd font is optional
plt.xkcd(scale=0.6, length=120, randomness=2)
fig, ax = plt.subplots(figsize=(7, 5), dpi=120)

# Plate outline with rounded corners, 100 x 60
ax.add_patch(FancyBboxPatch((0, 0), 100, 60, boxstyle="round,pad=0,rounding_size=6", fill=False, lw=2))
# Four corner holes, 10 mm from the edges
for x, y in [(10, 10), (90, 10), (10, 50), (90, 50)]:
    ax.add_patch(Circle((x, y), 3, fill=False, lw=1.5))
# Central bore
ax.add_patch(Circle((50, 30), 12, fill=False, lw=2))

# Dimensions
ax.annotate("", xy=(0, -8), xytext=(100, -8), arrowprops=dict(arrowstyle="<->", lw=1))
ax.text(50, -14, "100", ha="center")
ax.annotate("", xy=(-8, 0), xytext=(-8, 60), arrowprops=dict(arrowstyle="<->", lw=1))
ax.text(-16, 30, "60", va="center", rotation=90)
ax.text(64, 40, "Ø24 thru", fontsize=10)
ax.text(14, 15, "4x Ø6", fontsize=9)
ax.text(70, 66, "t = 8 mm, R6 corners", fontsize=10)

ax.set_xlim(-25, 115)
ax.set_ylim(-22, 75)
ax.set_aspect("equal")
ax.axis("off")
ax.set_title("Motor mount plate (top view)")

out = Path(__file__).with_name("plate_sketch.png")
fig.savefig(out, bbox_inches="tight")
print(f"Wrote {out}")
