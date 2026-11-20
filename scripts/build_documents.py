
"""Build the LoRaWAN design dossier and French execution guide."""

from pathlib import Path
import html

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import (
    SimpleDocTemplate,
    Paragraph,
    Spacer,
    PageBreak,
    Table,
    TableStyle,
    Image,
    Preformatted,
    KeepTogether,
)


# ============================================================
# 1. PROJECT CONFIGURATION
# ============================================================

ROOT = Path(__file__).resolve().parents[1]

DESIGN_DIR = ROOT / "Dossier_Conception"
DOCS_DIR = ROOT / "docs"
ARTICLE_DIR = ROOT / "article"

FIGURES_DIR = ARTICLE_DIR / "figures"

for folder in (DESIGN_DIR, DOCS_DIR, ARTICLE_DIR, FIGURES_DIR):
    folder.mkdir(parents=True, exist_ok=True)


PROJECT_TITLE = (
    "Spectrum and Duty-Cycle Sharing in Dense LoRaWAN Networks: "
    "Utility-Based End Devices and Congestion Games"
)

AUTHORS = [
    "Manal TIREKT",
    "Yasmine RIDOUANE",
    "Imad MRABET",
]

EMAILS = [
    "tirektbsnmanal@gmail.com",
    "ridouane.yasmine83@gmail.com",
    "imad.mrabet94@gmail.com",
]

INSTITUTION = "Faculté des Sciences de Rabat"
SUPERVISOR = "Dr. BADR EL KHALYLY"


# ============================================================
# 2. STYLES
# ============================================================

styles = getSampleStyleSheet()

GREEN = colors.HexColor("#315f49")
LIGHT_GREEN = colors.HexColor("#edf3e7")
BORDER = colors.HexColor("#d9e3d3")
DARK = colors.HexColor("#26332b")
GREY = colors.HexColor("#65736a")

styles.add(ParagraphStyle(
    name="TitleCustom",
    parent=styles["Title"],
    fontName="Helvetica-Bold",
    fontSize=21,
    leading=27,
    textColor=GREEN,
    alignment=TA_CENTER,
    spaceAfter=18,
))

styles.add(ParagraphStyle(
    name="SectionCustom",
    parent=styles["Heading1"],
    fontName="Helvetica-Bold",
    fontSize=15,
    leading=19,
    textColor=GREEN,
    spaceBefore=12,
    spaceAfter=8,
))

styles.add(ParagraphStyle(
    name="SubsectionCustom",
    parent=styles["Heading2"],
    fontName="Helvetica-Bold",
    fontSize=11,
    leading=15,
    textColor=DARK,
    spaceBefore=9,
    spaceAfter=5,
))

styles.add(ParagraphStyle(
    name="BodyCustom",
    parent=styles["BodyText"],
    fontName="Helvetica",
    fontSize=9.5,
    leading=14,
    textColor=DARK,
    spaceAfter=7,
))

styles.add(ParagraphStyle(
    name="SmallCustom",
    parent=styles["BodyText"],
    fontName="Helvetica",
    fontSize=8,
    leading=11,
    textColor=GREY,
    spaceAfter=5,
))

styles.add(ParagraphStyle(
    name="CodeCustom",
    fontName="Courier",
    fontSize=7.5,
    leading=10,
    textColor=DARK,
    backColor=LIGHT_GREEN,
    borderColor=BORDER,
    borderWidth=0.5,
    borderPadding=7,
    spaceBefore=5,
    spaceAfter=9,
))

styles.add(ParagraphStyle(
    name="TableHeaderCustom",
    fontName="Helvetica-Bold",
    fontSize=8,
    leading=10,
    textColor=colors.white,
))

styles.add(ParagraphStyle(
    name="TableCellCustom",
    fontName="Helvetica",
    fontSize=7.8,
    leading=10,
    textColor=DARK,
))


# ============================================================
# 3. GENERAL HELPERS
# ============================================================

def P(text, style="BodyCustom"):
    """Create a paragraph."""
    return Paragraph(text, styles[style])


def section(text):
    return P(text, "SectionCustom")


def subsection(text):
    return P(text, "SubsectionCustom")


def code(text):
    return Preformatted(text, styles["CodeCustom"])


def make_table(rows, widths):
    """Create a styled table."""

    converted = []

    for index, row in enumerate(rows):
        style = (
            "TableHeaderCustom"
            if index == 0
            else "TableCellCustom"
        )

        converted.append([
            Paragraph(
                html.escape(str(value)),
                styles[style],
            )
            for value in row
        ])

    table = Table(
        converted,
        colWidths=widths,
        repeatRows=1,
        hAlign="LEFT",
    )

    table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), GREEN),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1),
         [colors.white, LIGHT_GREEN]),
        ("GRID", (0, 0), (-1, -1), 0.35, BORDER),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 6),
        ("RIGHTPADDING", (0, 0), (-1, -1), 6),
        ("TOPPADDING", (0, 0), (-1, -1), 6),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
    ]))

    return table


def page_header(canvas, doc):
    canvas.saveState()

    width, height = A4

    canvas.setStrokeColor(BORDER)
    canvas.line(
        18 * mm,
        height - 15 * mm,
        width - 18 * mm,
        height - 15 * mm,
    )

    canvas.setFont("Helvetica", 7.5)
    canvas.setFillColor(GREEN)

    canvas.drawString(
        18 * mm,
        height - 11 * mm,
        "LoRaWAN SMA - Research Project",
    )

    canvas.setFillColor(GREY)

    canvas.drawString(
        18 * mm,
        10 * mm,
        "Analytical simulation - Not field measurements",
    )

    canvas.drawRightString(
        width - 18 * mm,
        10 * mm,
        str(doc.page),
    )

    canvas.restoreState()


def create_pdf(path, story):
    """Generate a PDF document."""

    document = SimpleDocTemplate(
        str(path),
        pagesize=A4,
        rightMargin=18 * mm,
        leftMargin=18 * mm,
        topMargin=21 * mm,
        bottomMargin=18 * mm,
        title=path.stem,
        author=", ".join(AUTHORS),
    )

    document.build(
        story,
        onFirstPage=page_header,
        onLaterPages=page_header,
    )


def add_architecture_image(story):
    """Add the architecture image if it exists."""

    candidates = [
        DESIGN_DIR / "Images" / "architecture.png",
        FIGURES_DIR / "architecture.png",
    ]

    image_path = next(
        (path for path in candidates if path.exists()),
        None,
    )

    if image_path is None:
        story.append(P(
            "Architecture image not generated yet. "
            "Run scripts/build_architecture.py before rebuilding "
            "this document.",
            "SmallCustom",
        ))
        return

    from PIL import Image as PILImage

    width, height = PILImage.open(image_path).size

    max_width = 170 * mm
    max_height = 90 * mm

    scale = min(
        max_width / width,
        max_height / height,
    )

    story.append(Image(
        str(image_path),
        width=width * scale,
        height=height * scale,
        hAlign="CENTER",
    ))


def add_authors(story):
    story.extend([
        P("<b>Authors:</b> " + html.escape(" | ".join(AUTHORS))),
        P("<b>Institution:</b> " + html.escape(INSTITUTION)),
        P("<b>Supervisor:</b> " + html.escape(SUPERVISOR)),
        P("<b>Emails:</b> " + html.escape(" | ".join(EMAILS)),
          "SmallCustom"),
    ])


# ============================================================
# 4. DESIGN DOSSIER
# ============================================================

def build_design_dossier():

    story = []

    story.extend([
        Spacer(1, 15 * mm),
        P("SYSTEM DESIGN DOSSIER", "TitleCustom"),
        P(PROJECT_TITLE, "SectionCustom"),
        P(
            "Master MSID S3 - Multi-Agent Systems Applied to IoT",
            "BodyCustom",
        ),
    ])

    add_authors(story)

    story.extend([
        Spacer(1, 8 * mm),
        section("1. Project scope"),
        P(
            "This project studies spectrum and duty-cycle sharing "
            "in dense LoRaWAN networks. End devices select a "
            "channel/Spreading Factor resource or defer transmission. "
            "The decision process is modelled as a congestion game "
            "with utility-based agents."
        ),
        P(
            "The software combines Python agents, a radio model, "
            "an OWL knowledge base, MQTT communication, gateway "
            "coordination and centralized optimization."
        ),
        section("2. System architecture"),
    ])

    add_architecture_image(story)

    story.extend([
        Spacer(1, 4 * mm),
        make_table([
            ["Component", "Responsibility"],
            [
                "EndDeviceAgent",
                "Select a resource according to utility and feasibility.",
            ],
            [
                "GatewayAgent",
                "Maintain observations and exchange load estimates.",
            ],
            [
                "NetworkServerAgent",
                "Check resource capacity and serialize commitments.",
            ],
            [
                "ApplicationAgent",
                "Provide application criticality and policy constraints.",
            ],
            [
                "Sensor / Actuator",
                "Generate synthetic observations and apply software settings.",
            ],
            [
                "KnowledgeBase",
                "Provide OWL rules for criticality, coverage and duty cycle.",
            ],
        ], [48 * mm, 120 * mm]),
        section("3. Main software modules"),
        make_table([
            ["Module", "Purpose"],
            [
                "agents.py",
                "Defines device, gateway, server and application agents.",
            ],
            [
                "radio.py",
                "Defines configuration, airtime, resources and game utilities.",
            ],
            [
                "knowledge.py",
                "Loads and queries the OWL knowledge base.",
            ],
            [
                "messaging.py",
                "Implements MQTT transport and message handling.",
            ],
            [
                "strategies.py",
                "Implements selfish, Nash, consensus and centralized policies.",
            ],
            [
                "runtime.py",
                "Coordinates agents, strategies, execution and result storage.",
            ],
        ], [48 * mm, 120 * mm]),
        PageBreak(),
        section("4. MQTT communication"),
        P(
            "MQTT is used as the communication layer between software "
            "agents. Messages carry a schema version, identifier, "
            "timestamp, source, value, unit, cycle and message kind."
        ),
        make_table([
            ["Topic", "Purpose"],
            [
                "application/{app}/device/{i}/event/up",
                "Sensor observation.",
            ],
            [
                "device/{i}/decide",
                "Decision request.",
            ],
            [
                "rpc/reply",
                "Correlated response.",
            ],
            [
                "device/{i}/command/down",
                "Resource configuration command.",
            ],
            [
                "device/{i}/state",
                "Applied software actuator state.",
            ],
            [
                "application/{app}/policy",
                "Application policy.",
            ],
            [
                "lora/consensus/estimate/{g}",
                "Gateway load estimate.",
            ],
            [
                "sma/agent/{id}/statut",
                "Agent online/offline status.",
            ],
        ], [80 * mm, 88 * mm]),
        P(
            "QoS 1 provides at-least-once delivery. Absolute actuator "
            "settings are designed to be idempotent. A broker PUBACK "
            "does not by itself prove that the actuator applied a command."
        ),
        section("5. Knowledge base"),
        make_table([
            ["OWL concept", "Role"],
            ["CriticalApplication", "Represents high-priority alarm traffic."],
            ["Application", "Represents ordinary telemetry traffic."],
            ["Regulation", "Provides the project duty-cycle constraint."],
            ["CoverageRule", "Provides the minimum eligible Spreading Factor."],
        ], [55 * mm, 113 * mm]),
        P(
            "The OWL knowledge base supplies application weights, "
            "duty-cycle configuration and minimum eligible SF. "
            "The runtime uses these values when configuring the game."
        ),
        section("6. Utility and constraints"),
        P(
            "For an admitted transmission, the utility is modelled as "
            "a weighted reception benefit minus an energy cost. "
            "Deferral has zero utility."
        ),
        code(
            "U_i = w_i * PDR_i - c * E_i\n"
            "U_i(deferral) = 0"
        ),
        P(
            "A resource corresponds to a channel/Spreading Factor pair. "
            "Feasible allocations must respect coverage, duty-cycle "
            "and shared resource capacity constraints."
        ),
        section("7. Compared strategies"),
        make_table([
            ["Strategy", "Description"],
            [
                "Selfish",
                "Devices select resources without global load coordination.",
            ],
            [
                "Nash",
                "Devices improve individual decisions through feasible best responses.",
            ],
            [
                "Consensus",
                "Gateways exchange load estimates and coordinate distributed decisions.",
            ],
            [
                "Centralized",
                "A central optimizer maximizes total utility.",
            ],
        ], [40 * mm, 128 * mm]),
        section("8. Evaluation metrics"),
        make_table([
            ["Metric", "Meaning"],
            ["Global PDR", "Expected packet delivery ratio over all offered traffic."],
            ["Critical PDR", "Expected packet delivery ratio for alarm traffic."],
            ["Energy per received packet", "Expected transmission energy divided by expected receptions."],
            ["Total utility", "Sum of device utilities."],
            ["Jain fairness", "Fairness of expected reception shares."],
            ["Rounds", "Number of decision rounds until termination."],
            ["Consensus iterations", "Number of distributed averaging iterations."],
        ], [55 * mm, 113 * mm]),
        PageBreak(),
        section("9. Experimental design"),
        P(
            "The main campaign contains three device densities, five "
            "random seeds and four strategies."
        ),
        code(
            "3 densities x 5 seeds x 4 strategies = 60 main runs"
        ),
        P(
            "A further five runs study a gateway failure under the "
            "consensus strategy, using 500 devices and the same five seeds."
        ),
        section("10. Limitations"),
        P(
            "The radio reception model is analytical and uses synthetic "
            "observations. It is not a field measurement. The model "
            "assumptions, resource capacity and coverage constraints "
            "must be reported when interpreting results."
        ),
        P(
            "The MQTT deployment profile used for experiments is a "
            "laboratory configuration. Production security, physical "
            "radio measurements and large-scale field validation remain "
            "future work."
        ),
        section("11. Reproducibility"),
        P(
            "Each completed experiment should store its configuration, "
            "seed, allocation, metrics and MQTT trace. Figures and "
            "tables must be generated from saved run.json files rather "
            "than manually entered values."
        ),
    ])

    output = DESIGN_DIR / "Dossier_Conception_LoRaWAN.pdf"
    create_pdf(output, story)

    print(f"Generated: {output}")


# ============================================================
# 5. FRENCH EXECUTION GUIDE
# ============================================================

def build_execution_guide():

    story = []

    story.extend([
        Spacer(1, 15 * mm),
        P("GUIDE DE PRISE EN MAIN", "TitleCustom"),
        P(
            "Projet SMA LoRaWAN - exécution et reproductibilité",
            "SectionCustom",
        ),
        P(
            "Ce guide présente l'organisation du projet, "
            "l'installation et les commandes principales.",
        ),
    ])

    add_authors(story)

    story.extend([
        section("1. Organisation du projet"),
        make_table([
            ["Dossier", "Contenu"],
            ["src/lorawan_sma/", "Agents, modèle radio, stratégies et runtime."],
            ["scripts/", "Expériences, validation, figures et documents."],
            ["knowledge/", "Ontologie OWL."],
            ["design/", "Dossier de conception, UML et schémas MQTT."],
            ["article/", "Article IEEE, figures et références."],
            ["results/", "Résultats bruts, métriques et traces."],
            ["tests/", "Tests unitaires."],
        ], [48 * mm, 120 * mm]),
        section("2. Préparer l'environnement"),
        P(
            "Depuis le dossier racine du projet, créer un environnement "
            "virtuel Python puis installer les dépendances."
        ),
        code(
            "py -3.12 -m venv .venv\n"
            ".venv\\Scripts\\Activate.ps1\n"
            "python -m pip install --upgrade pip\n"
            "python -m pip install -r requirements.txt"
        ),
        P(
            "Si PowerShell bloque l'activation, utiliser directement "
            ".venv\\Scripts\\python.exe pour exécuter les commandes."
        ),
        section("3. Générer l'architecture"),
        code(
            "python scripts/build_architecture.py"
        ),
        P(
            "Cette commande génère le schéma d'architecture dans "
            "le dossier design et/ou article/figures selon le script."
        ),
        section("4. Exécuter une démonstration"),
        code(
            "python scripts/execute_suite.py "
            "--sizes 100 --seeds 11 "
            "--scenarios nash --output results/demo"
        ),
        P(
            "Cette commande permet de vérifier une petite exécution "
            "avant de lancer toute la campagne."
        ),
        section("5. Campagne principale"),
        code(
            "python scripts/execute_suite.py "
            "--sizes 100 500 1000 "
            "--seeds 11 22 33 44 55"
        ),
        P(
            "La campagne principale comporte 60 exécutions : "
            "trois densités, cinq graines et quatre stratégies."
        ),
        section("6. Scénario de panne"),
        code(
            "python scripts/execute_suite.py "
            "--sizes 500 "
            "--seeds 11 22 33 44 55 "
            "--scenarios consensus "
            "--failure --output results/failure"
        ),
        P(
            "Ce scénario étudie une panne de passerelle pendant "
            "l'exécution de la stratégie consensus."
        ),
        PageBreak(),
        section("7. Générer les figures et tableaux"),
        code(
            "python scripts/generate_figures.py"
        ),
        P(
            "Le script calcule les statistiques à partir des "
            "fichiers run.json et génère les figures, les tableaux "
            "CSV/JSON ainsi que les macros LaTeX."
        ),
        section("8. Vérifier les résultats"),
        code(
            "python scripts/check_results.py"
        ),
        P(
            "Le script de validation contrôle les résultats, "
            "les contraintes, les métriques et les traces MQTT."
        ),
        section("9. Générer les documents PDF"),
        code(
            "python scripts/build_documents.py"
        ),
        P(
            "Cette commande produit le dossier de conception "
            "et le guide d'exécution en PDF."
        ),
        section("10. Lancer les tests"),
        code(
            '$env:PYTHONPATH="src"\n'
            "python -m unittest discover -s tests -v"
        ),
        P(
            "Les tests doivent être exécutés avant de présenter "
            "les résultats comme validés."
        ),
        section("11. Comprendre les résultats"),
        make_table([
            ["Stratégie", "Interprétation"],
            ["selfish", "Décisions individuelles sans coordination globale."],
            ["nash", "Améliorations individuelles sous contraintes."],
            ["consensus", "Coordination distribuée entre passerelles."],
            ["centralized", "Optimisation centralisée de l'utilité totale."],
        ], [40 * mm, 128 * mm]),
        section("12. Précautions"),
        P(
            "Ne pas présenter une campagne interrompue comme complète. "
            "Ne pas inventer ou compléter manuellement les métriques. "
            "Les valeurs de l'article doivent provenir des résultats "
            "effectivement exécutés et validés."
        ),
        P(
            "Les simulations sont analytiques et ne constituent pas "
            "des mesures radio réalisées sur un réseau LoRaWAN physique."
        ),
    ])

    output = DOCS_DIR / "Guide_Execution_FR.pdf"
    create_pdf(output, story)

    print(f"Generated: {output}")


# ============================================================
# 6. MAIN
# ============================================================

def main():

    build_design_dossier()
    build_execution_guide()

    print("\nPDF documents successfully generated.")
    print(
        DESIGN_DIR / "Dossier_Conception_LoRaWAN.pdf"
    )
    print(
        DOCS_DIR / "Guide_Execution_FR.pdf"
    )


if __name__ == "__main__":
    main()
