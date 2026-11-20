
"""Generate the LoRaWAN multi-agent system architecture diagram."""

from pathlib import Path

import matplotlib
matplotlib.use("Agg")

import matplotlib.pyplot as plt
from matplotlib.patches import Rectangle, FancyArrowPatch


# ============================================================
# 1. PROJECT PATHS
# ============================================================

ROOT = Path(__file__).resolve().parents[1]

ARTICLE_FIGURES = ROOT / "article" / "figures"
DESIGN_DIR = ROOT / "Dossier_Conception" / "Images"

ARTICLE_FIGURES.mkdir(parents=True, exist_ok=True)
DESIGN_DIR.mkdir(parents=True, exist_ok=True)


# ============================================================
# 2. DRAWING HELPERS
# ============================================================

def draw_box(ax, x, y, width, height, label, fill="#edf3e9"):
    """Draw one labeled architecture component."""

    rectangle = Rectangle(
        (x, y),
        width,
        height,
        facecolor=fill,
        edgecolor="#325c4a",
        linewidth=1.0,
    )

    ax.add_patch(rectangle)

    ax.text(
        x + width / 2,
        y + height / 2,
        label,
        ha="center",
        va="center",
        fontsize=8.5,
        color="#203c30",
    )


def draw_arrow(ax, start, end, bidirectional=False):
    """Draw a communication arrow."""

    arrow_style = "<->" if bidirectional else "->"

    arrow = FancyArrowPatch(
        start,
        end,
        arrowstyle=arrow_style,
        mutation_scale=10,
        color="#325c4a",
        linewidth=0.9,
    )

    ax.add_patch(arrow)


# ============================================================
# 3. CREATE FIGURE
# ============================================================

fig, ax = plt.subplots(figsize=(10, 4.5))

ax.set_xlim(0, 10)
ax.set_ylim(0, 5)
ax.axis("off")


# ============================================================
# 4. AGENT LAYER
# ============================================================

agents = [
    (0.1, "End-device agent\nUtility decision"),
    (2.6, "Gateway agents\nLoad estimates"),
    (5.1, "Network-server agent\nSerial admission"),
    (7.6, "Application agents\nCriticality policy"),
]

for x, label in agents:
    draw_box(
        ax,
        x,
        3.45,
        2.2,
        0.9,
        label,
    )

    draw_arrow(
        ax,
        (x + 1.1, 3.35),
        (x + 1.1, 2.85),
        bidirectional=True,
    )


# ============================================================
# 5. MQTT COMMUNICATION LAYER
# ============================================================

draw_box(
    ax,
    0.1,
    2.05,
    9.7,
    0.75,
    "REAL MQTT BROKER: observations, estimates, proposals, commands and acknowledgements",
    fill="#d8e6d1",
)


# ============================================================
# 6. DEVICE AND KNOWLEDGE LAYER
# ============================================================

bottom_components = [
    (
        0.1,
        2.7,
        "Sensor objects\nSynthetic observations",
    ),
    (
        3.65,
        2.7,
        "Actuator objects\nApplied software state",
    ),
    (
        7.2,
        2.6,
        "OWL knowledge base\nLocal rule queries",
    ),
]

for x, width, label in bottom_components:
    draw_box(
        ax,
        x,
        0.55,
        width,
        0.85,
        label,
    )


# Sensor and actuator communication with MQTT

draw_arrow(
    ax,
    (1.45, 1.45),
    (1.45, 2.0),
    bidirectional=True,
)

draw_arrow(
    ax,
    (5.0, 1.45),
    (5.0, 2.0),
    bidirectional=True,
)


# Knowledge base provides local parameters

ax.text(
    8.5,
    1.75,
    "Local utility and constraint parameters",
    ha="center",
    va="center",
    fontsize=7.5,
    color="#5b725b",
)


# ============================================================
# 7. SAVE OUTPUTS
# ============================================================

fig.tight_layout(pad=0.5)

outputs = {
    ARTICLE_FIGURES / "architecture.pdf": None,
    DESIGN_DIR / "architecture.png": 220,
    DESIGN_DIR / "architecture.svg": None,
}

for output_path, dpi in outputs.items():

    save_options = {
        "bbox_inches": "tight",
    }

    if dpi is not None:
        save_options["dpi"] = dpi

    fig.savefig(
        output_path,
        **save_options,
    )

    print(f"Architecture diagram generated: {output_path}")

plt.close(fig)

print("Architecture generation completed successfully.")
