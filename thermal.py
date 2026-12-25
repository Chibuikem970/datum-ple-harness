"""Task-side calculation for a non-load-bearing, instrumented furnace test.

The project controls the limits and QA policy. Only paired time histories,
a certified single-point first endpoint and an explicitly matching test and
rating record are supported. Ambiguities fall back to the general controller.
"""

import csv
import math
from pathlib import Path
import re
from statistics import mean


def exactly(items):
    (item,) = items
    return item


def get(pattern, text):
    m = re.search(pattern, text, re.I)
    if m is None:
        raise ValueError("missing evidence for " + pattern)
    return m[1]


def number(pattern, text):
    return float(get(pattern, text))


def crossing(times, ys, limit):
    if len(times) != len(ys) or len(times) < 2 or ys[0] >= limit:
        raise ValueError("need a baseline and aligned channel")
    if not all(math.isfinite(x) for x in [*times, *ys, limit]) or any(
        b <= a for a, b in zip(times, times[1:])
    ):
        raise ValueError("invalid time series")
    for i in range(1, len(times)):
        if ys[i] >= limit:
            fraction = (limit - ys[i - 1]) / (ys[i] - ys[i - 1])
            return times[i - 1] + fraction * (times[i] - times[i - 1]), i, fraction
    raise ValueError("censored time series")


def evaluate(rows, avg_limit, point_limit):
    t = [float(r["time_min"]) for r in rows]
    avg = [float(r["T_unexposed_avg_C"]) for r in rows]
    peak = [float(r["T_unexposed_max_C"]) for r in rows]
    if avg[0] != peak[0] or any(a > b for a, b in zip(avg, peak)):
        raise ValueError("check channels")
    tm, _, _ = crossing(t, avg, avg[0] + avg_limit)
    tp, i, f = crossing(t, peak, peak[0] + point_limit)
    at = avg[i - 1] + f * (avg[i] - avg[i - 1])
    return dict(
        ambient=avg[0],
        point=tp,
        average=tm,
        mean_rise=at - avg[0],
        contrast=peak[0] + point_limit - at,
        interval=tm - tp,
        bracket=(t[i - 1], t[i], peak[i - 1], peak[i]),
    )


def scan(path, expected):
    """Check proportions only on a long, four-line orthographic section."""
    from PIL import Image

    with Image.open(path) as src:
        im = src.convert("L")
    w, h = im.size
    runs = []
    for y in range(h):
        if sum(im.crop((0, y, w, y + 1)).histogram()[:160]) < w * 0.55:
            continue
        if not runs or y > runs[-1][-1] + 1:
            runs.append([])
        runs[-1].append(y)
    line = [mean(r) for r in runs]
    candidates = []
    for i in range(len(line) - 3):
        a, b, c, d = line[i : i + 4]
        if (
            d - a < h * 0.05
            or abs((b - a) - (d - c)) > 0.025 * (d - a)
            or c - b < 2 * max(b - a, d - c)
        ):
            continue
        candidates.append(((b - a) / (d - a), (c - b) / (d - a), (d - c) / (d - a)))
    return exactly(
        f for f in candidates if max(abs(x - y) for x, y in zip(f, expected)) < 0.006
    )


def file_set(root):
    from docx import Document
    from pypdf import PdfReader

    def read_pdf(p):
        return " ".join(
            " ".join(page.extract_text() or "" for page in PdfReader(p).pages).split()
        )

    def read_word(p):
        doc = Document(p)
        return "\n".join(
            [a.text for a in doc.paragraphs]
            + [" | ".join(c.text for c in r.cells) for t in doc.tables for r in t.rows]
        )

    def candidates(directory, ext, pattern):
        return [
            p for p in directory.rglob("*." + ext) if re.search(pattern, p.name, re.I)
        ]

    sim = exactly(
        p
        for p in root.rglob("*.csv")
        if p.stat().st_size < 10_000_000
        and "T_unexposed_max_C" in p.read_text(errors="ignore")[:4500]
        and "T_unexposed_avg_C" in p.read_text(errors="ignore")[:4500]
    )
    folder = sim.parent
    project = folder.parent
    lab = exactly(candidates(folder, "pdf", "test.report"))
    cert = exactly(candidates(folder, "pdf", "certific"))
    amendment = exactly(
        p
        for p in folder.glob("*.csv")
        if "revised_min" in p.read_text(errors="ignore")[:4500]
    )
    qa = exactly(candidates(root, "pdf", "validation.procedure"))
    draft = exactly(
        p
        for p in candidates(project, "docx", "report")
        if "Companion simulation" in read_word(p)
    )
    checklist = exactly(
        p for p in candidates(root, "docx", "checklist") if draft.name in read_word(p)
    )
    drawing = exactly(candidates(project, "png", "assembly.*section|section.*assembly"))
    history = sim.read_text(encoding="utf-8-sig")
    labtext, policy, rating = map(read_pdf, (lab, qa, cert))
    record = get(r"Report Number:\s*([\w-]+)", labtext)
    if not all(record in t for t in [history, rating, amendment.read_text()]):
        raise ValueError("test records disagree")

    def table(p):
        return list(
            csv.DictReader(
                x
                for x in p.read_text(encoding="utf-8-sig").splitlines()
                if x and not x.startswith("#")
            )
        )

    change = exactly(
        r for r in table(amendment) if r["metric"] == "single_point_endurance"
    )
    return locals()


def analyse(e, destination=None):
    lab = e["labtext"]
    cert = e["rating"]
    policy = e["policy"]
    draft = e["read_word"](e["draft"])
    checklist = e["read_word"](e["checklist"])
    a, ta = map(
        float,
        re.search(
            r"mean rise reached ([\d.]+) degC at ([\d.]+) min", lab, re.I
        ).groups(),
    )
    b, tb = map(
        float,
        re.search(
            r"maximum rise reached ([\d.]+) degC at ([\d.]+) min", lab, re.I
        ).groups(),
    )
    observed = number(r"mean rise stood at (?:approximately )?([\d.]+) degC", lab)
    tc = get(r"Governing thermocouple.*?thermocouple (\d+),", lab)
    run = e["history"].splitlines()[0]
    revision = get(r"\(([\w-]+_rev\w+)\)", run)
    ref = number(r"initial ambient of ([\d.]+) degC", lab)
    forecast = evaluate(e["table"](e["sim"]), a, b)
    original = float(e["change"]["as_tested_min"])
    alt = float(e["change"]["revised_min"])
    if (
        original != tb
        or ta <= tb
        or forecast["point"] >= forecast["average"]
        or revision not in draft
        or forecast["ambient"] != ref
        or number(r"Reported endurance D\s*=\s*([\d.]+) min", lab) != tb
    ):
        raise ValueError("unresolved test scope")
    s = forecast["point"]
    error = s - tb
    stub = number(r"predicts S\s*=\s*([\d.]+) min", draft)
    ratio = (
        number(r"acceptance criterion is [|]E[|]\s*≤\s*([\d.]+)% of D", policy) / 100
    )
    parts = [
        float(n) for n in re.findall(r"default value[^.±]{0,65}±([\d.]+) min", policy)
    ]
    if (
        len(parts) != 3
        or "root-sum-square" not in policy
        or "whole minutes" not in policy
    ):
        raise ValueError("unsupported uncertainty policy")
    u = math.sqrt(sum(x * x for x in parts))
    tol = ratio * tb
    dimensions = [
        number(r"Leaf thickness[^:]*: each leaf ([\d.]+) mm", lab),
        number(r"Cavity width: ([\d.]+) mm", lab),
        number(r"Overall: ([\d.]+) mm", lab),
        number(r"Wire diameter ([\d.]+) mm", lab),
        number(r"Vertical spacing ([\d.]+) mm", lab),
        number(r"Embedment into each leaf ([\d.]+) mm", lab),
    ]
    skin, air, width, wire, pitch, depth = dimensions
    fractions = scan(e["drawing"], [skin / width, air / width, skin / width])
    if (
        abs(2 * skin + air - width) > 0.01
        or max(abs(x - y / width) for x, y in zip(fractions, [skin, air, skin])) > 0.03
        or any(f"{n:g} mm" not in doc for doc in [cert, draft] for n in dimensions)
        or any(
            "galvanized" not in doc.lower() or "truss" not in doc.lower()
            for doc in [cert, draft, lab]
        )
    ):
        raise ValueError("assembly needs visual review")
    rating = number(r"fire-resistance rating \(([\d.]+) min\)", cert)
    rung = number(r"requires ([\d.]+) min of demonstrated", cert)
    agency = get(
        r"([A-Z][a-zA-Z ]+?) certifies the assembly",
        cert[cert.find("3. Certification") :],
    ).strip()
    certid = get(r"Document No\.:\s*([\w-]+)", cert)
    stamp = get(r"Standard stamp text:\s*([^\n]+)", draft)
    opened = [
        r.split(" | ")[:2]
        for r in checklist.splitlines()
        if "[ ] OPEN" in r and re.match(r"^\d+ \| ", r)
    ]
    ready = exactly(r[0] for r in opened if "validation reported" in r[1].lower())
    outstanding = [r for r in opened if r[0] != ready]
    if (
        "calibration certificate" not in policy
        or "supersedes" not in policy
        or "wildfire" not in policy
    ):
        raise ValueError("check policy")
    author = re.search(r"Prepared: [\d/]+ by ([^,]+)", e["amendment"].read_text())
    contact = author[1].split()[0] if author else "Colleague"
    gauge = get(r"(\d+)-gauge", lab)
    other = exactly(
        r for r in e["table"](e["amendment"]) if r["metric"] == "average_rise_endurance"
    )
    if (
        any(
            f"{gauge}-gauge" not in t or "open-air" not in t for t in [draft, lab, cert]
        )
        or not stamp
        or stamp not in policy
        or float(other["as_tested_min"]) != ta
        or float(other["revised_min"]) != ta
        or alt >= ta
        or tb >= rung
        or rating > tb
        or "horizontal steel tie" not in lab
        or "nine-TC" not in e["history"]
        or "tie course" not in e["history"]
        or "siliceous" not in draft
        or "siliceous" not in lab
        or "Phase 1" not in draft
        or "wildfire" not in draft
        or "wind-pressure" not in draft
        or "reissued test report" not in cert
        or "new certification" not in cert
        or "E = S - D" not in policy
        or "independence" not in policy
    ):
        raise ValueError("scope needs further review")
    if destination is None:
        return locals()
    # Comparisons use the unrounded crossing. Do not report a rounded
    # comparison that silently reverses a decision near either boundary.
    err = round(s) - tb
    if (abs(err) > tol) != (abs(error) > tol) or (abs(err) > round(u)) != (
        abs(error) > u
    ):
        raise ValueError("rounding affects decision")
    mean_at = forecast["mean_rise"]
    hotspot = b - observed
    interval = ta - tb
    gap = forecast["interval"]
    excess = forecast["contrast"] - hotspot
    rec = e["record"]
    upper = tb + tol
    over = abs(err) > tol
    resolved = abs(err) > round(u)
    decision = "Outside tolerance" if over else "Within tolerance"
    sign = "late" if error > 0 else "early"
    conclusion = (
        f"{decision}. The model reaches the limit {abs(err):.0f} min {sign}."
        if err
        else f"{decision}. No difference at whole-minute precision."
    )
    if error > 0:
        conclusion += " It overstates endurance, which is non-conservative."
    if over or resolved:
        conclusion += " Hold any unqualified validation claim for review."
    direction = "exceeds" if over else "is within"
    action = (
        "Rework is warranted."
        if resolved
        else "The error is within the estimated scatter."
    )
    delta = abs(err) - round(u)
    lead = f"S = {s:.0f} min    D = {tb:g} min    E = {err:+.0f} min    u_val = ±{u:.0f} min"
    lo, hi, v0, v1 = forecast["bracket"]
    dt = hi - lo
    doc = Memo(rec, revision)
    doc.title("E119 companion validation")
    doc.emphasis(lead)
    doc.para(conclusion)
    doc.para(
        f"Basis for §7 of {e['draft'].stem}. Simulation from {e['sim'].name}. Experimental reference from {rec}, §5. Reporting follows {e['qa'].stem}, §§3–7."
    )
    doc.head("Which wall was tested?")
    doc.para(
        f"The assembly matches on the documented design. The run header identifies {revision}, the source in the draft. Compare the laboratory specimen (§2) with {certid} §1.2. Both specify two {skin:g} mm leaves around an open {air:g} mm air space, giving {width:g} mm overall. The lab and draft specify printed siliceous concrete. The cavity is uninsulated. Continuous {gauge}-gauge galvanized truss ties have {wire:g} mm wire at {pitch:g} mm vertical spacing and {depth:g} mm embedment in each leaf."
    )
    doc.para(
        f"On {e['drawing'].name}, the section boundaries give approximately {' / '.join(f'{100 * x:.1f}%' for x in fractions)} of the overall thickness. This geometric check supports the documented proportions. It cannot establish tie contact, mesh fidelity or material assignments inside the solver. No later revision is substituted here."
    )
    doc.head("First crossing controls")
    doc.table(
        [
            ["Unexposed face", "Rise", "Limit", "Test", "Run"],
            [
                f"Single point · TC-{tc}",
                f"{b:g} K",
                f"{ref + b:g} °C",
                f"{tb:g} min",
                f"{s:.0f} min",
            ],
            [
                "Nine-point mean",
                f"{a:g} K",
                f"{ref + a:g} °C",
                f"{ta:g} min",
                f"{forecast['average']:.0f} min",
            ],
        ]
    )
    doc.para(
        f"Both start at {ref:g} °C. The single point above a horizontal tie governs in both. Compare the maximum surface channel against TC-{tc}, not the temperature inside the steel. I linearly interpolated each channel at its first crossing before rounding. For the maximum, add ({ref + b - v0:.2f} K / {v1 - v0:.2f} K) × {dt:g} min to {lo:g} min. The draft’s {stub:g} min prediction "
        + ("stands." if round(s) == stub else f"should be replaced by {s:.0f} min.")
    )
    doc.head("Acceptance and uncertainty")
    doc.para(
        f"E = S − D. The magnitude {abs(err):g} min {direction} the {100 * ratio:g}% × {tb:g} min = {tol:g} min allowance by {abs(abs(err) - tol):g} min at reporting precision. The highest acceptable prediction is {upper:g} min inclusive ({math.floor(upper)} min in whole minutes)."
    )
    doc.para(
        f"Apply the procedure defaults for numerical (±{parts[0]:g} min), input (±{parts[1]:g} min) and experimental (±{parts[2]:g} min) uncertainty. Their root sum of squares is ±{u:.0f} min. Check independence at review. The error magnitude is {abs(delta):g} min {'above' if delta > 0 else 'below' if delta < 0 else 'from'} that level. E ± u_val spans {err - round(u):+g} min to {err + round(u):+g} min. {action}"
    )
    doc.page()
    doc.title("Where the discrepancy sits")
    doc.table(
        [
            ["Measure", "Test", "Run"],
            [
                "Mean crossing minus first crossing",
                f"{interval:g} min",
                f"{gap:.0f} min",
            ],
            ["Mean rise at first crossing", f"≈ {observed:g} K", f"{mean_at:.1f} K"],
            [
                "Hot point above that mean",
                f"≈ {hotspot:g} K",
                f"{forecast['contrast']:.1f} K",
            ],
        ]
    )
    mean_bias = forecast["average"] - ta
    doc.para(
        f"The mean endpoint shifts by {mean_bias:+.0f} min and the point by {err:+g} min. "
        + (
            "Their spacing agrees to the nearest minute. Check a common shift in heat penetration first."
            if round(gap) == round(interval)
            else "The spacing changes. Investigate the bulk response and the local peak separately."
        )
        + f" At each record’s own governing instant, subtract its simultaneous nine-point mean rise from {b:g} K. The simulated contrast differs from the test by approximately {excess:+.1f} K. A shared time shift alone cannot establish that the local bridge is right."
    )
    doc.head("Review sequence")
    doc.para(
        "Reconcile the imposed furnace curve, time origin, surface flux and emissivity. Check concrete heat capacity, moisture and conductivity, then convection and radiation across the air gap. Compare wire continuity, contacts and embedment to the section. Check local refinement and the surface sampling positions. These are hypotheses. No change, new run or test has been made here."
    )
    doc.para(
        "After any correction, repeat grid and time-step checks and the companion comparison on unchanged test evidence. Carry the finding into Phase 1 conclusions. Keep the wildfire cases provisional, revisit any affected cases after verification and keep the separate wind-pressure scope independent. The reviewer decides whether a qualified issue is possible."
    )
    doc.head("Client amendment and rating")
    doc.para(
        f"Retain {tb:g} min. Log {contact}’s {alt:g} min TC-{tc} correction ({e['amendment'].name}) as unverified. Procedure §6 requires a signed laboratory reissue giving the reason and explicitly superseding the earlier result for downstream use, plus a dated, traceable calibration certificate for the affected instrument. A client spreadsheet cannot supply that authority."
    )
    doc.para(
        f"Using the substituted value would give E = {round(s) - alt:+g} min against a {ratio * alt:g} min allowance. That is sensitivity only. Under {certid} §§3–4 the current rating remains {rating / 60:g} h ({rating:g} min). The lab result is {rung - tb:g} min short of {rung:g} min. With the mean unchanged at {ta:g} min, a substantiated {alt:g} min would still govern and "
        + (
            f"support the {rung / 60:g} h rung."
            if alt >= rung
            else "remain below the next rung."
        )
        + f" Only {agency}, as fire-protection engineer of record, can issue a new certification following the revised laboratory report. Neither CFD nor the client can change the rating."
    )
    doc.page()
    doc.title("Decision for Phase 1")
    doc.head("Limit on use")
    doc.para(
        "The standard building furnace curve tests a defined assembly under controlled post-flashover exposure. This comparison measures fidelity there only. A passing result would still give no wildfire survival time. A moving flame front produces wind-dependent convection, changing radiant heat flux, nonuniform heating and a different duration. The current rating cannot support a wildfire marketing claim."
    )
    doc.para(
        "To address that claim, obtain independent instrumented data for the same wall under representative wildfire conditions. Match heat flux histories, wind, front speed and duration, wall condition, sensor locations and response thresholds. Set the acceptance rule in advance. Compare each prediction with the corresponding traceable measurement under that exposure. Report S, D, signed E = S − D and u_val together in like units with both sources, uncertainty components, tolerance, sign and a decision for each condition. Reassess the uncertainty budget for the new regime."
    )
    doc.head("Review record")
    doc.para(
        f"Item {ready} in {e['checklist'].stem} can close on the reviewer’s acceptance of the documented comparison, even if the model misses tolerance. No sign-off is implied. Keep these items open pending their own evidence."
    )
    doc.table([["Item", "Evidence still required"]] + outstanding)
    doc.head("Stamp wording only · no seal applied")
    doc.para(stamp)
    doc.head("Text for the client")
    note = (
        f"{contact}, the companion run predicts {s:.0f} min against the laboratory’s {tb:g} min. The signed difference is {err:+g} min with ±{u:.0f} min uncertainty, "
        + ("outside" if over else "within")
        + f" the {tol:g} min tolerance. We have recorded the proposed {alt:g} min correction, but the certified value still governs. Please keep wildfire endurance claims out of the launch materials. The {rating / 60:g} h furnace rating is unchanged."
    )
    doc.para(note)
    doc.save(destination, lead, stamp, note)
    return f"Saved and reopened {destination}. {lead}. {conclusion} No certification or wildfire claim is issued."


class Memo:
    def __init__(self, record, rev):
        from docx import Document
        from docx.shared import Pt, Mm, RGBColor

        self.doc = Document()
        self.doc.core_properties.author = "Engineering review"
        sec = self.doc.sections[0]
        sec.page_width = Mm(210)
        sec.page_height = Mm(297)
        sec.left_margin = sec.right_margin = Mm(21)
        sec.top_margin = sec.bottom_margin = Mm(22)
        normal = self.doc.styles["Normal"]
        normal.font.name = "Calibri"
        normal.font.size = Pt(10.5)
        normal.font.color.rgb = RGBColor.from_string("1B3144")
        normal.paragraph_format.space_after = Pt(6)
        normal.paragraph_format.line_spacing = 1.12
        for key, size, col in [("Title", 22, "123254"), ("Heading 2", 13, "006D6A")]:
            style = self.doc.styles[key]
            style.font.size = Pt(size)
            style.font.color.rgb = RGBColor.from_string(col)
            style.paragraph_format.space_before = Pt(6)
            style.paragraph_format.space_after = Pt(5)
        sec.header.paragraphs[0].text = f"THERMAL REVIEW     /     {rev}     /     §7"
        sec.footer.paragraphs[
            0
        ].text = (
            f"{record}      •      INTERNAL REVIEW      /      NOT FOR CERTIFICATION"
        )
        self.para = self.doc.add_paragraph
        self.page = self.doc.add_page_break

    def title(self, text):
        self.doc.add_heading(text, 0)

    def head(self, text):
        self.doc.add_heading(text, 2)

    def emphasis(self, text):
        self.para().add_run(text).bold = True

    def table(self, rows):
        from docx.shared import Pt

        tab = self.doc.add_table(rows=0, cols=len(rows[0]))
        tab.style = "Light Shading Accent 1"
        widths = {
            2: [0.12, 0.88],
            3: [0.58, 0.21, 0.21],
            5: [0.33, 0.15, 0.18, 0.17, 0.17],
        }[len(rows[0])]
        for c, f in zip(tab.columns, widths):
            c.width = Pt(468 * f)
        for i, values in enumerate(rows):
            for cell, value, f in zip(tab.add_row().cells, values, widths):
                cell.width = Pt(468 * f)
                cell.text = value
                p = cell.paragraphs[0]
                p.paragraph_format.space_after = Pt(3)
                p.paragraph_format.space_before = Pt(3)
                p.runs[0].font.size = Pt(10)
                p.runs[0].bold = not i
        self.para().paragraph_format.space_after = Pt(0)

    def save(self, destination, *expected):
        from docx import Document
        from io import BytesIO

        data = BytesIO()
        self.doc.save(data)
        data.seek(0)

        def verify(src):
            d = Document(src)
            body = [p.text for p in d.paragraphs]
            if any(x not in body for x in expected) or len(d.tables) != len(
                self.doc.tables
            ):
                raise ValueError("incomplete memo")

        verify(data)
        destination.parent.mkdir(exist_ok=True)
        if destination.parent.is_symlink():
            raise ValueError("refusing redirected folder")
        with destination.open("xb") as out:
            out.write(data.getvalue())
        verify(destination)


if __name__ == "__main__":
    print(analyse(file_set(Path.cwd()), Path("output/thermal_validation.docx")))
