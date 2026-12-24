"""PDF report. Every number is read from the stored analysis."""
from __future__ import annotations

import io
from datetime import datetime
from pathlib import Path
from xml.sax.saxutils import escape

import geopandas as gpd
import matplotlib

matplotlib.use("Agg")
import numpy as np
from matplotlib.colors import BoundaryNorm, ListedColormap
from matplotlib.figure import Figure
from matplotlib.patches import Patch, Rectangle
from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import (
    CondPageBreak,
    Image,
    KeepTogether,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)
from shapely.geometry import shape

from ..engine.mcda import CLASSES
from .runner import folder, read_bands

GREEN, INK, MUTED = colors.HexColor("#14532D"), colors.HexColor("#10201A"), colors.HexColor("#55655C")
BASE = ParagraphStyle("base", fontName="Helvetica", fontSize=9.5, leading=14, textColor=INK, alignment=TA_LEFT, spaceAfter=6)
H1 = ParagraphStyle("h1", BASE, fontName="Helvetica-Bold", fontSize=15, leading=19, textColor=GREEN, spaceBefore=12, spaceAfter=6, keepWithNext=1)
CELL = ParagraphStyle("cell", BASE, fontSize=8, leading=10, spaceAfter=0)
SMALL = ParagraphStyle("small", BASE, fontSize=8, leading=11, textColor=MUTED)
WARN = ParagraphStyle("warn", BASE, fontName="Helvetica-Bold", textColor=colors.HexColor("#92400E"),
                      backColor=colors.HexColor("#FEF3C7"), borderPadding=6, spaceBefore=8, spaceAfter=12)
DISCLAIMER = ("This suitability assessment is a preliminary planning output. It is not regulatory approval or permission "
              "to construct a disposal facility. Candidate areas need field investigation, an environmental impact "
              "assessment and stakeholder consultation.")


def p(value, style=BASE) -> Paragraph:
    return Paragraph(escape(str(value)), style)


def table(rows: list[list], widths=None, header=True) -> Table:
    t = Table([[c if isinstance(c, Paragraph) else p(c, CELL) for c in r] for r in rows], colWidths=widths, repeatRows=int(header))
    style = [("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#DBE1D8")), ("VALIGN", (0, 0), (-1, -1), "TOP"),
             ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 4)]
    if header:
        style.append(("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#EAEFE7")))
    t.setStyle(TableStyle(style))
    return t


def suitability_map(analysis, candidates: list) -> io.BytesIO:
    """Classified map with legend, scale bar, north arrow and CRS."""
    bands, t, crs = read_bands(folder(analysis.id) / "classes.tif")
    data = np.ma.masked_equal(bands["classes"], 255)
    h, w = data.shape
    extent = (t.c, t.c + w * t.a, t.f + h * t.e, t.f)
    fig = Figure(figsize=(7.2, 6.6), dpi=170)
    ax = fig.add_axes((0.09, 0.07, 0.89, 0.91))
    codes = sorted(CLASSES)
    ax.imshow(data, extent=extent, cmap=ListedColormap([CLASSES[c][2] for c in codes]),
              norm=BoundaryNorm(np.arange(-0.5, 5), 5), interpolation="nearest")
    area = gpd.GeoSeries([shape(analysis.configuration["study_area"])], crs=4326).to_crs(crs.to_wkt())
    area.boundary.plot(ax=ax, color="#10201A", linewidth=1)
    if candidates:
        shapes = gpd.GeoSeries([shape(c.geom) for c in candidates], crs=4326).to_crs(crs.to_wkt())
        shapes.boundary.plot(ax=ax, color="black", linewidth=0.7)
        for c, g in list(zip(candidates, shapes))[:10]:
            pt = g.representative_point()
            ax.annotate(c.label, (pt.x, pt.y), fontsize=6, weight="bold", ha="center",
                        bbox={"boxstyle": "round,pad=0.15", "fc": "white", "ec": "none", "alpha": 0.8})
    x0, y0, x1, y1 = area.total_bounds
    span = max(x1 - x0, y1 - y0)
    ax.set_xlim(x0 - 0.05 * span, x1 + 0.05 * span)
    ax.set_ylim(y0 - 0.2 * span, y1 + 0.05 * span)
    # Scale bar: a round length near a quarter of the map width.
    length = next(v for m in (10000, 1000, 100, 10) for v in (5 * m, 2 * m, m) if v <= span / 4)
    bx, by = x0, y0 - 0.12 * span
    for k in range(2):
        ax.add_patch(Rectangle((bx + k * length / 2, by), length / 2, 0.012 * span, fc="black" if k == 0 else "white", ec="black", lw=0.7))
    unit = (lambda v: f"{v / 1000:g} km") if length >= 1000 else (lambda v: f"{v:g} m")
    for v in (0, length / 2, length):
        ax.text(bx + v, by - 0.012 * span, "0" if v == 0 else unit(v), ha="center", va="top", fontsize=7)
    ax.annotate("N", (0.95, 0.97), (0.95, 0.88), xycoords="axes fraction", ha="center", va="center", fontsize=12, weight="bold",
                arrowprops={"arrowstyle": "-|>", "color": "black", "lw": 1.6})
    handles = [Patch(fc=CLASSES[c][2], ec="#333", lw=0.4, label=CLASSES[c][1]) for c in reversed(codes)]
    handles.append(Patch(fc="none", ec="black", label="Candidate area"))
    ax.legend(handles=handles, loc="lower right", fontsize=7, frameon=True, ncol=2)
    ax.text(0.01, 0.99, f"CRS: {analysis.results['grid']['crs_name']} ({analysis.results['grid']['crs']})", transform=ax.transAxes, fontsize=6.5,
            va="top", bbox={"fc": "white", "ec": "none", "alpha": 0.8, "pad": 1.5})
    ax.tick_params(labelsize=6)
    ax.ticklabel_format(style="plain", useOffset=False)
    if analysis.uses_synthetic:
        ax.text(0.5, 0.55, "DEMONSTRATION DATA", transform=ax.transAxes, fontsize=30, color="black", alpha=0.16, rotation=30,
                ha="center", va="center", weight="bold")
    buf = io.BytesIO()
    fig.savefig(buf, format="png")
    buf.seek(0)
    return buf


def rule_text(c: dict) -> str:
    unit = c["unit"]
    ex, std = c["exclusion"], c["standardisation"]
    parts = []
    if std and std["method"] == "classes":
        for r in std["classes"]:
            lo, hi = r["min"], r["max"]
            span = f"below {hi:g}" if lo is None else f"{lo:g} and above" if hi is None else f"{lo:g} to {hi:g}"
            parts.append(f"{span}: {r['score']:g}")
    elif std and std["method"] == "linear":
        parts.append(f"linear from {std['min']:g} to {std['max']:g} {unit}, {c['direction'].replace('_', ' ')}")
    elif std:
        parts += [f"{k}: {v:g}" for k, v in std["scores"].items()]
    if ex:
        words = {"lt": "below", "lte": "at or below", "gt": "above", "gte": "at or above"}
        parts.append("EXCLUDED " + ("inside the mapped area" if ex["op"] == "inside" else "classes " + ", ".join(ex["value"])
                                    if ex["op"] == "in" else f"{words[ex['op']]} {ex['value']:g} {unit}"))
    return "; ".join(parts)


def fraction(v: float) -> str:
    return f"{v:.0f}" if v >= 1 else f"1/{1 / v:.0f}"


def recommendations(analysis, candidates: list) -> list[str]:
    out = []
    if candidates:
        names = ", ".join(c.label for c in candidates[:3])
        out.append(f"Begin field verification with {names}, the highest-ranked candidate areas by mean score.")
    else:
        out.append("No area met the candidate criteria. Review whether the constraints and minimum area are justified before relaxing any of them.")
    weak = [c["name"] for c in analysis.configuration["criteria"] if c["justification_status"] == "illustrative"]
    if weak:
        out.append(f"Replace the illustrative thresholds used for: {', '.join(weak)}.")
    if not analysis.configuration["ahp"]["results"]["is_consistent"]:
        out.append("Revise the pairwise judgments, because the consistency ratio is 0.10 or greater.")
    if analysis.uses_synthetic:
        out.append("Replace the synthetic datasets with genuine data before drawing any conclusion.")
    out.append("Commission geotechnical, hydrogeological and environmental impact studies before selecting a site.")
    return out


def build(analysis, workspace, candidates: list, sensitivity: list, title: str, target: Path) -> None:
    cfg, res = analysis.configuration, analysis.results
    ahp, stats, names = cfg["ahp"], res["statistics"], {c["code"]: c["name"] for c in cfg["criteria"]}
    units = {c["code"]: f" ({c['unit']})" if c["unit"] else "" for c in cfg["criteria"]}
    s: list = [
        Paragraph("ECOSITE", ParagraphStyle("brand", BASE, fontName="Helvetica-Bold", fontSize=12, textColor=colors.HexColor("#14532D"))),
        p(title, ParagraphStyle("title", H1, fontSize=22, leading=27, spaceBefore=2)),
        p(", ".join(v for v in (workspace.municipality or workspace.name, workspace.region, workspace.country) if v) + ". "
          f"Analysis completed {analysis.completed_at:%d %B %Y}. Report generated {datetime.now():%d %B %Y}.", SMALL)]
    if analysis.uses_synthetic:
        s.append(p("DEMONSTRATION DATA. This analysis uses synthetic datasets. Its results are not research findings.", WARN))
    s += [p(DISCLAIMER, SMALL), p("Objective", H1),
          p(analysis.objective or "Identify and evaluate potentially suitable areas for a municipal solid-waste disposal facility."),
          p("Study area", H1),
          p(f"{workspace.name}. Boundary: {workspace.study_area_source or 'user-defined'}. "
            f"Area: {stats['study_area_polygon_km2']:.2f} km2 from the polygon, {stats['total']['km2']:.2f} km2 as analysed cells.")]
    s += [KeepTogether([p("Suitability map", H1), Image(suitability_map(analysis, candidates), 172 * mm, 157.7 * mm)])]
    s += [p("Area statistics", H1), table(
        [["Class", "km2", "Hectares", "% of study area"]]
        + [[c["label"], f"{c['km2']:.2f}", f"{c['hectares']:.0f}", f"{c['percent']:.1f}"] for c in stats["classes"]]
        + [["No data", f"{stats['nodata']['km2']:.2f}", f"{stats['nodata']['hectares']:.0f}", f"{stats['nodata']['percent']:.1f}"],
           ["Total", f"{stats['total']['km2']:.2f}", f"{stats['total']['hectares']:.0f}", "100.0"]])]
    b = cfg["processing"]["breaks"]
    s += [Spacer(1, 6), p(f"Class breaks on the 1-5 score: unsuitable below {b[0]:g}, marginal from {b[0]:g}, moderate from {b[1]:g}, "
                          f"high from {b[2]:g}. Exclusions override the score.", SMALL)]
    s += [p(f"Processing note: {w}", SMALL) for w in res["warnings"]]
    s += [p("Data sources", H1), table([["Criterion", "Dataset", "Source", "Acquired", "CRS"]] + [
        [c["name"], c["dataset"]["name"], c["dataset"]["data_source"] or "Not stated",
         c["dataset"]["acquisition_date"] or "Not stated", c["dataset"]["crs"]] for c in cfg["criteria"]],
        [32 * mm, 45 * mm, 47 * mm, 22 * mm, 26 * mm])]
    s += [p("Criteria", H1), table([["Criterion", "Type", "Scoring rule (score out of 5)", "Basis"]] + [
        [c["name"], c["criterion_type"], rule_text(c), c["justification"] if c["justification_status"] == "illustrative" else f"{c['justification_status'].capitalize()}: {c['justification']}"]
        for c in cfg["criteria"]], [32 * mm, 19 * mm, 65 * mm, 56 * mm])]
    r, codes = ahp["results"], ahp["criteria_codes"]
    s += [CondPageBreak(75 * mm), p("AHP weighting", H1),
          p(f"Criteria were compared in pairs on the Saaty 1-9 scale. Weights use the {r['method'].replace('_', ' ')} method. "
            f"Source of judgments: {ahp['expert_source'] or 'not recorded'}."),
          table([[""] + [str(i + 1) for i in range(len(codes))]] + [
              [f"{i + 1}. {names.get(c, c)}"] + [fraction(v) for v in r["matrix"][i]] for i, c in enumerate(codes)],
              [42 * mm] + [130 * mm / len(codes)] * len(codes)),
          Spacer(1, 8), table([["Criterion", "Weight"]] + [[names.get(c, c), f"{100 * w:.1f}%"] for c, w in
                                                           sorted(zip(codes, r["weights"]), key=lambda x: -x[1])], [80 * mm, 30 * mm]),
          Spacer(1, 6), p(f"lambda max = {r['lambda_max']:.4f}; CI = {r['consistency_index']:.4f}; RI = {r['random_index']:.2f}; "
                          f"CR = {r['consistency_ratio']:.4f}. "
                          + ("Judgments are acceptably consistent (CR below 0.10)." if r["is_consistent"] else
                             "WARNING: CR is 0.10 or greater, so the judgments should be revised."))]
    g = res["grid"]
    s += [p("GIS method", H1),
          p(f"All layers were reprojected to {g['crs_name']} ({g['crs']}) and aligned to a {g['resolution_m']:g} m grid of "
            f"{g['width']} x {g['height']} cells. Features up to {cfg['processing']['buffer_m']:g} m outside the boundary were included, "
            "and further for distances whose thresholds need it. Distances are Euclidean. Slope uses Horn's method. Each criterion was converted to a 1-5 score and combined by "
            "weighted linear combination, S = sum(w x), where w is the AHP weight and x the score. Any exclusion rule overrides "
            "the score. Cells with a missing value are reported as No data."),
          p("Environmental constraints", H1)]
    s.append(table([["Constraint", "km2", "% of study area"]] + [[e["name"], f"{e['km2']:.2f}", f"{e['percent']:.1f}"] for e in stats["exclusions"]])
             if stats["exclusions"] else p("No exclusion rules were applied."))
    s += [Spacer(1, 4), p("Constraints overlap, so these areas do not add up to the excluded total.", SMALL), p("Candidate areas", H1)]
    if candidates:
        s += [p(f"Connected areas of at least {cfg['processing']['candidate_min_area_ha']:g} ha, ranked by mean score. "
                "These are preliminary locations for further assessment."),
              table([["ID", "Area (ha)", "Mean score", "Class", "Centre (lat, lon)"]] + [
                  [c.label, f"{c.area_ha:.1f}", f"{c.mean_score:.2f}", c.suitability_class,
                   f"{c.properties['location'][1]:.5f}, {c.properties['location'][0]:.5f}"] for c in candidates[:25]])]
        top = candidates[0]
        rows = [[names[k] + units[k], f"{v['mean']:.1f}", f"{v['min']:.1f} to {v['max']:.1f}"] for k, v in top.properties["criterion_values"].items()
                if k in names and k not in res["labels"] and next(c for c in cfg["criteria"] if c["code"] == k)["derivation"] not in ("categorical", "presence")]
        s += [Spacer(1, 8), KeepTogether([p(f"Criterion values in {top.label}"), table([["Criterion", "Mean", "Range"]] + rows)])]
    else:
        s.append(p("No connected area met the class and minimum-area requirements."))
    s.append(p("Sensitivity analysis", H1))
    if not sensitivity:
        s.append(p("No sensitivity analysis has been run for this analysis."))
    for run in sensitivity:
        q = run.results
        if run.kind == "scenario":
            s.append(p(f"{run.name}: {q['changed_percent']:.1f}% of the scored area changes class under the alternative weights."))
        else:
            s.append(p(f"{run.name}: with each weight varied by {100 * run.parameters['change']:g}% in turn, {q['stable_percent']:.1f}% of the scored "
                       "area never changes class."))
            s.append(table([["Criterion", "Change in weight", "Area changing class"]] + [
                [names[x["code"]], f"{100 * x['change']:+.0f}%", f"{x['changed_percent']:.1f}%"] for x in q["runs"]]))
    s.append(p("Limitations", H1))
    for line in ["Results depend on the accuracy, age and resolution of the source datasets.",
                 "AHP weights are expert judgments and other experts may weigh the criteria differently.",
                 "Weighted linear combination lets a good score on one criterion offset a poor score on another, except where an exclusion applies.",
                 "Straight-line distances ignore terrain and travel routes.",
                 "Land ownership, cost, geology and community acceptance are not assessed unless included as criteria."]:
        s.append(Paragraph(f"&bull; {escape(line)}", BASE))
    s.append(p("Recommendations", H1))
    s += [Paragraph(f"{k}. {escape(line)}", BASE) for k, line in enumerate(recommendations(analysis, candidates), 1)]
    s += [Spacer(1, 8), p(f"Reproducibility: analysis {analysis.id}; classified raster SHA-256 {res['checksums']['classes']}.", SMALL)]

    def frame(canvas, doc):
        canvas.saveState()
        canvas.setFont("Helvetica", 7.5)
        canvas.setFillColor(MUTED)
        canvas.drawString(19 * mm, 11 * mm, "Ecosite. Preliminary planning output, not regulatory approval."
                          + ("  DEMONSTRATION DATA" if analysis.uses_synthetic else ""))
        canvas.drawRightString(A4[0] - 19 * mm, 11 * mm, f"Page {doc.page}")
        canvas.restoreState()

    target.parent.mkdir(parents=True, exist_ok=True)
    SimpleDocTemplate(str(target), pagesize=A4, leftMargin=19 * mm, rightMargin=19 * mm, topMargin=17 * mm, bottomMargin=19 * mm,
                      title=title, author="Ecosite").build(s, onFirstPage=frame, onLaterPages=frame)
