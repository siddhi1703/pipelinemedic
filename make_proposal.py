"""Render the two-page PipelineMedic project proposal PDF.

Usage: <python with reportlab> make_proposal.py  ->  PipelineMedic_Proposal.pdf
"""
from __future__ import annotations
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_JUSTIFY
from reportlab.lib.pagesizes import LETTER
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import inch
from reportlab.pdfbase.pdfmetrics import registerFontFamily
from reportlab.platypus import Flowable, Paragraph, SimpleDocTemplate, Spacer

registerFontFamily("Times-Roman", normal="Times-Roman", bold="Times-Bold", italic="Times-Italic", boldItalic="Times-BoldItalic")
registerFontFamily("Helvetica", normal="Helvetica", bold="Helvetica-Bold", italic="Helvetica-Oblique", boldItalic="Helvetica-BoldOblique")

INK = colors.HexColor("#1a2433")
MUTED = colors.HexColor("#5b6675")
ACCENT = colors.HexColor("#1f5fa8")
LINE = colors.HexColor("#c9d1dc")
FILLS = {
    "ingest": colors.HexColor("#eaf1fb"),
    "serve": colors.HexColor("#fdf3e3"),
    "store": colors.HexColor("#e8f4ee"),
    "eval": colors.HexColor("#f1ecf8"),
}
EDGES = {
    "ingest": colors.HexColor("#1f5fa8"),
    "serve": colors.HexColor("#b07410"),
    "store": colors.HexColor("#1f7a4d"),
    "eval": colors.HexColor("#6a4c9c"),
}

TITLE = ParagraphStyle("t", fontName="Helvetica-Bold", fontSize=15.5, leading=19, textColor=INK, alignment=TA_CENTER)
AUTH = ParagraphStyle("a", fontName="Helvetica", fontSize=10, leading=13, textColor=MUTED, alignment=TA_CENTER)
H = ParagraphStyle("h", fontName="Helvetica-Bold", fontSize=11, leading=14, textColor=ACCENT, spaceBefore=7, spaceAfter=3)
BODY = ParagraphStyle("b", fontName="Times-Roman", fontSize=10.5, leading=13.4, textColor=INK, alignment=TA_JUSTIFY, spaceAfter=5)
CAP = ParagraphStyle("c", fontName="Helvetica-Oblique", fontSize=8, leading=10, textColor=MUTED, alignment=TA_JUSTIFY, spaceBefore=3)


class Architecture(Flowable):
    """End-to-end data-flow diagram drawn as a three-lane snake."""

    def __init__(self, width, height=3.95 * inch):
        super().__init__()
        self.width, self.height = width, height

    def box(self, x, y, w, h, kind, title, lines):
        c = self.canv
        c.setFillColor(FILLS[kind]); c.setStrokeColor(EDGES[kind]); c.setLineWidth(0.9)
        c.roundRect(x, y, w, h, 4, stroke=1, fill=1)
        c.setFillColor(INK); c.setFont("Helvetica-Bold", 8)
        ty = y + h - 10
        for t in title.split("\n"):
            c.drawCentredString(x + w / 2, ty, t); ty -= 9.4
        c.setFont("Helvetica", 6.9); c.setFillColor(MUTED)
        ty -= 1
        for t in lines:
            c.drawCentredString(x + w / 2, ty, t); ty -= 8.3

    def arrow(self, pts, label=None, dashed=False, lpos=None):
        c = self.canv
        c.setStrokeColor(INK); c.setFillColor(INK); c.setLineWidth(0.8)
        c.setDash(2, 2) if dashed else c.setDash()
        p = c.beginPath(); p.moveTo(*pts[0])
        for q in pts[1:]:
            p.lineTo(*q)
        c.drawPath(p, stroke=1, fill=0); c.setDash()
        (x1, y1), (x2, y2) = pts[-2], pts[-1]
        s = 3.6
        if x2 > x1: tri = [(x2, y2), (x2 - s, y2 + s * .6), (x2 - s, y2 - s * .6)]
        elif x2 < x1: tri = [(x2, y2), (x2 + s, y2 + s * .6), (x2 + s, y2 - s * .6)]
        elif y2 < y1: tri = [(x2, y2), (x2 - s * .6, y2 + s), (x2 + s * .6, y2 + s)]
        else: tri = [(x2, y2), (x2 - s * .6, y2 - s), (x2 + s * .6, y2 - s)]
        p = c.beginPath(); p.moveTo(*tri[0]); p.lineTo(*tri[1]); p.lineTo(*tri[2]); p.close()
        c.drawPath(p, stroke=0, fill=1)
        if label:
            lx, ly = lpos or ((x1 + x2) / 2, (y1 + y2) / 2 + 3)
            c.setFont("Helvetica-Oblique", 6.2); c.setFillColor(MUTED)
            c.drawCentredString(lx, ly, label)

    def draw(self):
        c = self.canv
        W, Hh = self.width, self.height
        lane_w = 0.36 * inch
        x0 = lane_w + 4
        usable = W - x0
        bh = 0.8 * inch
        rows = [Hh - bh - 6, Hh / 2 - bh / 2 - 2, 10]
        # Lane labels
        for (name, kind), y in zip([("INGESTION", "ingest"), ("MODEL SERVING", "serve"), ("STORAGE + EVAL", "store")], rows):
            c.saveState(); c.setFillColor(EDGES[kind]); c.setFont("Helvetica-Bold", 6.4)
            c.translate(lane_w / 2 + 2, y + bh / 2); c.rotate(90); c.drawCentredString(0, 0, name); c.restoreState()
            c.setStrokeColor(LINE); c.setLineWidth(0.5); c.line(lane_w, y - 3, lane_w, y + bh + 3)

        # Row 1: ingestion, left -> right (4 boxes)
        n, gap = 4, 0.2 * inch
        w4 = (usable - gap * (n - 1)) / n
        xs4 = [x0 + i * (w4 + gap) for i in range(n)]
        y = rows[0]
        self.box(xs4[0], y, w4, bh, "ingest", "Raw Olist CSVs", ["orders, order items,", "payments (~100k orders)", "read-only input"])
        self.box(xs4[1], y, w4, bh, "ingest", "Data ingestion", ["seeded 5,000-order sample", "source contracts + aliases", "SHA-256 batch fingerprints"])
        self.box(xs4[2], y, w4, bh, "ingest", "Fault injection", ["renamed columns, date", "formats, replayed batches,", "combos, ambiguous dates"])
        self.box(xs4[3], y, w4, bh, "ingest", "Batch bundle", ["contracts + ingestion", "batches (with faults)", "→ repair request"])
        for i in range(3):
            self.arrow([(xs4[i] + w4, y + bh / 2), (xs4[i + 1], y + bh / 2)])

        # Row 2: model serving, right -> left (4 boxes)
        y2 = rows[1]
        self.box(xs4[3], y2, w4, bh, "serve", "Evidence filter", ["headers, contracts, batch", "IDs + hashes, ≤3 date", "samples (no customer rows)"])
        self.box(xs4[2], y2, w4, bh, "serve", "Planner", ["LLM agent (Claude, strict", "JSON schema, tools off)", "or fixed-rule baseline; N draws"])
        self.box(xs4[1], y2, w4, bh, "serve", "Plan validator", ["3 approved ops, ≤20 ops,", "known tables/date fields", "or escalate to human"])
        self.box(xs4[0], y2, w4, bh, "serve", "Sandboxed executor", ["applies plan to deep copy;", "raw inputs never mutated;", "DuckDB builds reports"])
        self.arrow([(xs4[3] + w4 / 2, rows[0]), (xs4[3] + w4 / 2, y2 + bh)])
        for i in (3, 2, 1):
            lbl = {3: "evidence JSON", 2: "repair plan(s)", 1: "valid plan"}[i]
            self.arrow([(xs4[i], y2 + bh / 2), (xs4[i - 1] + w4, y2 + bh / 2)])
            c.setFont("Helvetica-Oblique", 6.2); c.setFillColor(MUTED)
            c.drawCentredString(xs4[i] - gap / 2, y2 - 9, lbl)

        # Row 3: storage + evaluation, left -> right (5 boxes)
        n5, gap5 = 5, 0.22 * inch
        w5 = (usable - gap5 * (n5 - 1)) / n5
        xs5 = [x0 + i * (w5 + gap5) for i in range(n5)]
        y3 = rows[2]
        self.box(xs5[0], y3, w5, bh, "store", "Independent verifier", ["schema, keys, foreign", "keys, record coverage,", "replay, report invariants"])
        self.box(xs5[1], y3, w5, bh, "store", "Decision gate", ["accept → promote", "human review → queue", "reject → discard"])
        self.box(xs5[2], y3, w5, bh, "store", "Storage", ["verified DuckDB reports", "ingestion ledger", "review queue + traces"])
        self.box(xs5[3], y3, w5, bh, "eval", "Evaluation", ["gold from clean base", "(isolated from runtime);", "pilot + held-out scoring"])
        self.box(xs5[4], y3, w5, bh, "eval", "Outputs", ["results JSON, cost and", "latency, monitoring", "dashboard, report"])
        self.arrow([(xs4[0] + w4 / 2, y2), (xs5[0] + w5 / 2, y3 + bh)], "candidate tables + metrics",
                   lpos=(xs4[0] + w4 / 2 + 0.62 * inch, (y2 + y3 + bh) / 2 - 2))
        for i in range(4):
            self.arrow([(xs5[i] + w5, y3 + bh / 2), (xs5[i + 1], y3 + bh / 2)])
        # Verifier reads source evidence directly, never the plan or gold.
        vx = xs5[0] + 9
        self.arrow([(xs4[1] + 10, rows[0]), (xs4[1] + 10, rows[0] - 0.13 * inch), (x0 - 0.0 + 2, rows[0] - 0.13 * inch),
                    (x0 + 2, y3 + bh + 0.16 * inch), (vx, y3 + bh + 0.16 * inch), (vx, y3 + bh)], dashed=True)
        c.setFont("Helvetica-Oblique", 6.2); c.setFillColor(MUTED)
        c.drawString(x0 + 5, rows[0] - 0.13 * inch - 7, "source evidence only (no plan, no gold)")


def build(path="PipelineMedic_Proposal.pdf"):
    margin = 0.72 * inch
    doc = SimpleDocTemplate(path, pagesize=LETTER, leftMargin=margin, rightMargin=margin, topMargin=0.62 * inch,
                            bottomMargin=0.6 * inch, title="PipelineMedic Project Proposal",
                            author="Siddhi Sandip Kakani; Bernice Mercy Sharon Malaiarasu")
    width = LETTER[0] - 2 * margin
    s = []
    s.append(Paragraph("PipelineMedic: Bounded, Independently Verified Repair of<br/>E-Commerce Data Pipelines with an LLM Agent", TITLE))
    s.append(Spacer(1, 5))
    s.append(Paragraph("Siddhi Sandip Kakani &nbsp;·&nbsp; Bernice Mercy Sharon Malaiarasu", AUTH))
    s.append(Spacer(1, 4))

    s.append(Paragraph("Summary", H))
    s.append(Paragraph(
        "Analytics pipelines break quietly. An upstream team renames a column, a vendor changes its date format, or an "
        "ingestion job replays a batch, and downstream revenue and delivery reports become wrong without any error being "
        "raised. Engineers then spend hours tracing the fault and hand-patching data. Large language models are an "
        "attractive way to diagnose such failures, but letting a model rewrite production data is risky: a plausible-looking "
        "fix can drop legitimate records, double-count payments, or swap day and month in a date, and nothing downstream "
        "would notice.", BODY))
    s.append(Paragraph(
        "<b>PipelineMedic</b> is a Python package that diagnoses and repairs these failures for an e-commerce pipeline "
        "while making silent corruption structurally impossible. An LLM agent sees only metadata (headers, documented "
        "source contracts, batch identities and a few date samples) and proposes a <i>bounded</i> repair plan drawn from "
        "three auditable operations. Python, not the model, validates the plan and executes it on a sandboxed copy, and "
        "a separate verifier that never sees the plan or the evaluation answers must confirm that every valid source "
        "record and report total is preserved before anything is promoted. Cases the evidence cannot resolve are "
        "escalated to a human instead of guessed. We will measure whether the agent, with and without the verifier, "
        "matches or beats a strong deterministic baseline on faults it has seen and on held-out fault families.", BODY))

    s.append(Paragraph("System Architecture", H))
    s.append(Architecture(width))
    s.append(Paragraph(
        "Figure 1. End-to-end data flow. Raw CSVs are sampled into contracted batches, faults are injected, and only "
        "filtered evidence reaches the model-serving layer, which returns a JSON plan. The plan is validated and executed "
        "on a copy; the verifier recomputes expectations directly from source evidence (dashed) and gates promotion to "
        "storage. Evaluation reads gold answers kept outside the runtime path and feeds the results and dashboard.", CAP))

    s.append(Paragraph("Proposed Method", H))
    s.append(Paragraph(
        "<b>Dataset.</b> We use the public <i>Brazilian E-Commerce Public Dataset by Olist</i> (Kaggle), about 100k "
        "real orders from 2016–2018. We take the orders, order-items and payments tables and draw a reproducible "
        "5,000-order sample with a fixed seed, recording SHA-256 hashes of each source file for provenance. Each table "
        "gets a source contract (required columns, natural keys, documented column aliases and source date formats). "
        "The clean sample defines the reference reports: order count, total payment value and the late-delivery rate. "
        "Because real pipeline incidents are rarely labelled, we inject controlled faults: renamed columns, re-formatted "
        "dates, exact replays of an ingestion batch, combinations of these, and ambiguous dates whose day/month order is "
        "undocumented. A 30-scenario development suite is used while building the system, and a separate 24-scenario "
        "held-out suite uses different tables, aliases, formats and compositions to test generalization.", BODY))
    s.append(Paragraph(
        "<b>Method.</b> The planner is either a fixed-rule baseline or an LLM agent called through the Claude CLI with "
        "tools, hooks and external servers disabled, a strict JSON output schema, and a per-call budget. Plans may only "
        "use <font face='Courier' size='9.5'>rename_column</font>, <font face='Courier' size='9.5'>parse_date</font> "
        "(to canonical ISO) and <font face='Courier' size='9.5'>skip_replayed_batches</font> (only when batch ID and "
        "content hash both match), or request human review. The executor applies the plan to a deep copy and builds "
        "reports in DuckDB. The verifier independently projects the expected rows from source evidence and runs six "
        "checks: schema, natural-key uniqueness, foreign keys, source-record coverage and values, replay exclusion, and "
        "report invariants recomputed without DuckDB. We also draw <i>N</i> candidate plans per fault and let the "
        "verifier select among them. We compare unrepaired, baseline, agent-alone and agent-plus-verifier runs on correct "
        "recoveries, appropriate escalations, incorrect acceptances, payment-total error, latency and API cost, and "
        "validate the verifier with hand-built corrupt candidates that a weakened schema-only checker would accept.", BODY))
    s.append(Paragraph(
        "<b>Challenges.</b> (1) <i>Ambiguity:</i> a date like 05/06/2017 cannot be resolved from the data alone, so the "
        "system must recognize missing evidence and escalate rather than guess. (2) <i>Systematic model errors:</i> an "
        "LLM may misread the task the same way on every sample (e.g. treating a documented source format as the target), "
        "so more samples will not help and prompt and evidence design matter. (3) <i>Verifier completeness:</i> the "
        "verifier only catches violations it encodes, so it must be tested adversarially. (4) <i>Leakage:</i> gold "
        "answers must stay out of the agent and verifier paths. (5) <i>A strong baseline:</i> documented faults may be "
        "fully solvable by rules, so showing value for the agent needs harder, less-documented faults. (6) <i>Validity:</i> "
        "synthetic faults on one dataset may not reflect real-world drift, and live LLM calls add cost and nondeterminism.", BODY))
    doc.build(s)
    return path


if __name__ == "__main__":
    print(build())
