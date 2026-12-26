"""Schedule repeated concrete lifts from issued CSV schedules and a temporary works procedure.

All design quantities come from the task workspace. The constructor tries multiple
resource-feasible list schedules and checks them before issuing the six-file archive.
This is a benchmark calculation, never a sign-off for construction.
"""

import csv, io, json, math, random, zipfile
from pathlib import Path
from collections import defaultdict


def require(ok, why):
    if not ok:
        raise ValueError(why)


def only(items):
    (v,) = items
    return v


def deck_count(base_ft, plank, intended_lb, factor, min_width):
    """Fill the run with whole units. Distribute clearance at both edges and joints."""
    width = float(plank["width_in"])
    strength = float(plank["ultimate_capacity_lb"]) - float(plank["weight_lb"])
    require(width > 0 and strength > 0, "invalid plank dimensions or strength")
    count = math.floor(base_ft * 12 / width)
    gap = (base_ft * 12 - count * width) / (count + 1)
    if count * width < min_width or count * strength < factor * intended_lb or gap > 1:
        return 0
    return count


def tie_heights(height, width, rise, p):
    """Attach at the closest first rail, then at the largest allowed whole frame interval."""
    lever = p["height_to_base_ratio_limit"] * width
    if height <= lever:
        return []
    limit = p["tie_interval_narrow_ft" if width <= 3 else "tie_interval_wide_ft"]
    step = math.floor(limit / rise) * rise
    first = math.floor(lever / rise + 0.5) * rise
    require(0 < first <= height and step > 0, "no practical restraint grid")
    levels = [first]
    # The repeat interval applies between ties. Above the last tie,
    # the maximum projection is the permitted ratio times base width.
    while height - levels[-1] > lever:
        extra = min(step, math.floor((height - levels[-1]) / rise) * rise)
        require(extra > 0, "no attachment within top restraint limit")
        levels.append(levels[-1] + extra)
    return levels


def read_project(folder):
    def table(stem):
        file = only(folder.rglob(stem + ".csv"))
        with file.open(encoding="utf-8-sig", newline="") as f:
            return list(csv.DictReader(f))

    def mapped(stem, key):
        rows = table(stem)
        result = {r[key]: r for r in rows}
        require(len(rows) == len(result), "key collision")
        return result

    params = table("*parameters")
    proc = only(folder.rglob("*temporary_works_procedure.md")).read_text()
    require(
        all(
            term in proc.lower()
            for term in (
                "full-strength",
                "option (3)",
                "reshor",
                "early-strike",
                "temporary cross-bracing",
            )
        ),
        "procedure not supported",
    )
    p = {r["parameter"]: float(r["value"]) for r in params}
    zones = mapped("zone_schedule", "zone_id")
    work = mapped("zone_work_schedule", "zone_lift")
    slabs = {(r["level"], r["zone"]): r for r in table("slab_schedule")}
    levels = mapped("storey_schedule", "level_id")
    mix = mapped("concrete_mix_schedule", "mix_id")
    protected = {
        r["zone_lift"]
        for r in table("existing_occupation")
        if r["space_below_in_use"].lower() == "yes"
    }
    acts = mapped("activity_list", "activity_id")
    groups = defaultdict(dict)
    for row in acts.values():
        groups[row["zone_lift"]][row["activity_type"]] = row
    require(groups.keys() == work.keys(), "scope mismatch")
    parts = mapped("scaffold_components", "component")
    duty = mapped("scaffold_duty_classes", "duty_class")
    chart = sorted(
        (float(x["radius_ft"]), float(x["rated_capacity_lb"]))
        for x in table("crane_chart")
    )
    stands = table("crane_standing_positions")

    def rate(rad):
        if rad <= chart[0][0]:
            return chart[0][1]
        for (a, ca), (b, cb) in zip(chart, chart[1:]):
            if rad <= b:
                return ca + (cb - ca) * (rad - a) / (b - a)
        return 0

    plank = parts["PL-95"]
    xb = parts["XB-1"]
    grid = [float(x["spacing_ft"]) for x in table("shoring_grid_options")]
    shores = table("shoring_catalogue")
    systems = table("scaffold_catalogue")
    plans = {}
    profiles = {}
    for k, r in work.items():
        z = zones[r["zone"]]
        m = mix[r["mix_id"]]
        level = levels[r["level"]]
        slab = slabs[r["level"], r["zone"]]
        bucket = m["placement"] == "crane_bucket"
        area = float(r["area_sf"])
        face = float(r["face_length_ft"])
        height = float(r["scaffold_height_ft"])
        extension = (
            float(level["soffit_ft"])
            - float(level["lift_base_ft"])
            - p["form_assembly_depth_ft"]
        )
        load = (
            float(slab["self_weight_psf"])
            + p["formwork_psf"]
            + p["live_load_bucket_psf" if bucket else "live_load_pump_psf"]
            + (p["protective_deck_psf"] if k in protected else 0)
        )
        width = float(z["x1_ft"]) - float(z["x0_ft"])
        depth = float(z["y1_ft"]) - float(z["y0_ft"])

        def count(g):
            return math.ceil(width / g) * math.ceil(depth / g)

        choices = [
            (count(g) * float(post["cost_units"]), -g, post["post_type"], post)
            for post in shores
            for g in grid
            if not post["post_type"].startswith("RS")
            and float(post["max_extension_ft"]) >= extension
            and float(post["rated_capacity_lb"]) >= load * g * g
        ]
        _, neg, code, post = min(choices)
        g = -neg
        shoring = dict(
            post_type=code,
            spacing_ft=g,
            posts=count(g),
            design_load_per_post_lb=round(load * g * g, 3),
        )
        reshore = dict(required="yes", posts=count(p["reshore_spacing_ft"]))
        lateral = max(
            p["construction_wind_psf"] * float(r["wind_exposed_sf"]),
            p["notional_lateral_fraction"] * area * load,
        )
        brace = float(xb["ultimate_capacity_lb"])
        bays = math.ceil(lateral / brace)
        bracing = dict(
            lateral_system="temporary_bracing",
            braced_bays=bays,
            capacity_lb=bays * brace,
        )
        cx = float(z["x0_ft"]) + width / 2
        cy = float(z["y0_ft"]) + depth / 2
        approaches = []
        for pos in stands:
            rad = math.hypot(cx - float(pos["x_ft"]), cy - float(pos["y_ft"]))
            available = min(
                float(pos["max_radius_ft"]),
                float(pos["distance_to_power_line_ft"]) - p["table_a_min_approach_ft"],
            )
            if rad <= available and rate(rad) >= float(r["heaviest_pick_lb"]):
                approaches.append((rad, pos["position_id"], available))
        rad, stand, available = min(approaches)
        crane = dict(
            position=stand,
            radius_ft=round(rad, 5),
            rated_capacity_lb=round(rate(rad), 2),
            encroachment_option="option3",
            min_approach_ft=p["table_a_min_approach_ft"],
            demarcated_radius_ft=min(available, math.ceil(rad)),
        )
        category = "heavy" if bucket else "medium" if k in protected else "light"
        intended = float(duty[category]["maximum_intended_load_lb_per_bay"])
        pw = float(plank["width_in"])
        pc = float(plank["ultimate_capacity_lb"])
        systems_ok = []
        for system in systems:
            b = float(system["base_width_ft"])
            run = float(system["bay_length_ft"])
            rise = float(system["frame_height_ft"])
            n = deck_count(
                b,
                plank,
                intended,
                p["scaffold_capacity_factor"],
                p["platform_min_width_in"],
            )
            if not n or run > float(plank["length_ft"]):
                continue
            nb = math.ceil(face / run)
            nl = math.ceil(height / rise)
            nf = (nb + 1) * nl
            levels_on = max(1, math.ceil(height / p["rest_platform_interval_ft"]))
            tie = tie_heights(height, b, rise, p)
            cols = (
                math.ceil(nb / max(1, int(p["tie_horizontal_interval_max_ft"] / run)))
                + 1
                if tie
                else 0
            )
            ties = cols * len(tie)
            np = n * nb * levels_on
            rail = (nb + 2) * levels_on
            leg = (
                nl * float(system["frame_weight_lb"])
                + levels_on * (intended + n * float(plank["weight_lb"]))
            ) / 2
            ultimate = (
                nl * float(system["frame_weight_lb"])
                + levels_on
                * (
                    p["scaffold_capacity_factor"] * intended
                    + n * float(plank["weight_lb"])
                )
            ) / 2
            if ultimate > float(system["leg_ultimate_lb"]):
                continue
            foot = max(1, math.ceil(leg / p["allowable_bearing_psf"]))
            score = (
                nf * float(system["frame_cost_units"])
                + np * float(plank["cost_units"])
                + ties * float(parts["TIE-1"]["cost_units"])
                + rail
            )
            sc = dict(
                system=system["system"],
                base_width_ft=b,
                bays=nb,
                frame_lifts=nl,
                frames=nf,
                planks_per_bay=n,
                platform_width_in=pw * n,
                platform_capacity_lb=n * pc,
                platform_levels=levels_on,
                planks=np,
                guardrail_height_in=round(
                    (p["guardrail_min_height_in"] + p["guardrail_max_height_in"]) / 2
                ),
                guardrails=rail,
                height_ft=height,
                height_to_base_ratio=round(height / b, 5),
                tie_levels_ft=tie,
                tie_columns=cols,
                ties=ties,
                maximum_intended_load_lb=intended,
                front_edge_gap_in=min(6, p["platform_front_edge_max_in"]),
                front_edge_guardrail="no",
                mudsill="yes",
                bearing_pressure_psf=round(leg / foot, 3),
                sill_area_per_leg_sf=foot,
                access_means="stair_tower",
                fall_protection="both",
            )
            systems_ok.append((score, system["system"], sc))
        scaffold = min(systems_ok)[2]
        plans[k] = dict(
            shoring=shoring,
            reshore=reshore,
            scaffold=scaffold,
            bracing=bracing,
            crane=crane,
        )
        profiles[k] = dict(
            area=area,
            face=face,
            height=height,
            extension=extension,
            load=load,
            core=int(z["stair_core"] == "yes"),
            lag=int(m["strike_days"]),
            full=int(m["full_strength_days"]),
            lay=int(r["laydown_units"]),
            lateral=lateral,
            duty=category,
            capacity=float(post["rated_capacity_lb"]),
            pick=float(r["heaviest_pick_lb"]),
        )
    return dict(
        params=params,
        p=p,
        work=work,
        profiles=profiles,
        groups=groups,
        acts=acts,
        plans=plans,
        plank=plank,
        protected=protected,
        proc=proc,
        levels=levels,
    )


def make_pattern(group, x, p):
    spans = {}
    for key in ("COL", "SCAF", "SHOR", "RBAR", "POUR", "STRK", "SCST"):
        row = group[key]
        start = max(
            [
                spans[op][1]
                for op, v in group.items()
                if op in spans and v["activity_id"] in row["predecessors"].split(";")
            ],
            default=0,
        )
        if key == "STRK":
            start = max(start, spans["POUR"][1] + x["lag"])
        spans[key] = (start, start + int(row["duration_days"]))
    occupancy = []
    for day in range(spans["POUR"][1] + x["full"]):
        active = [op for op, (a, b) in spans.items() if a <= day < b]
        hours = sum(
            float(group[op]["crane_hours"]) / float(group[op]["duration_days"])
            for op in active
        )
        shored = spans["SHOR"][0] <= day < spans["STRK"][1]
        stock = x["area"] * (
            1
            if shored
            else p["reshore_stock_fraction"]
            if day >= spans["STRK"][1]
            else 0
        )
        scaffold = x["face"] if spans["SCAF"][0] <= day < spans["SCST"][1] else 0
        staging = x["lay"] if spans["SHOR"][0] <= day < spans["POUR"][1] else 0
        occupancy.append(
            (len(active), hours, stock, scaffold, staging, x["core"] * shored)
        )
    return spans, occupancy


def schedule(data, attempts=500):
    p = data["p"]
    work = data["work"]
    groups = data["groups"]
    cap = [
        p[k]
        for k in (
            "crew_cap",
            "crane_shift_hours",
            "shoring_stock_sf",
            "scaffold_stock_ft",
            "laydown_capacity_units",
            "egress_cores_shored_max",
        )
    ]
    patterns = {k: make_pattern(groups[k], data["profiles"][k], p) for k in work}
    rng = random.Random(37)
    best = None
    deps = {
        k: {
            data["acts"][pid]["zone_lift"]
            for op in groups[k].values()
            for pid in op["predecessors"].split(";")
            if pid and data["acts"][pid]["zone_lift"] != k
        }
        for k in work
    }
    for k, v in work.items():
        deps[k].update(
            other
            for other, row in work.items()
            if row["zone"] == v["zone"]
            and int(data["levels"][row["level"]]["index"])
            < int(data["levels"][v["level"]]["index"])
        )
    limit = int(p["programme_deadline_days"])
    for rep in range(attempts):
        used = [[0.0] * 6 for _ in range(limit + 70)]
        starts = {}
        ends = {}
        pending = set(work)
        order = {k: rng.random() for k in sorted(work)}
        while pending:
            ready = [k for k in pending if deps[k] <= starts.keys()]
            require(ready, "cyclic programme")

            def priority(k):
                finish = max([ends[t] for t in deps[k]], default=0)
                x = data["profiles"][k]
                return (
                    finish + order[k] * (12 + rep % 6 * 8) - (12 if x["core"] else 0),
                    k,
                )

            k = min(ready, key=priority)
            spans, profile = patterns[k]
            day = max([ends[t] for t in deps[k]], default=0)
            while day + spans["SCST"][1] <= limit:
                for offset, row in enumerate(profile):
                    v = used[day + offset]
                    if any(a + b > c + 1e-7 for a, b, c in zip(row, v, cap)):
                        break
                else:
                    break
                day += 1
            if day + spans["SCST"][1] > limit:
                break
            for i, row in enumerate(profile):
                for col, val in enumerate(row):
                    used[day + i][col] += val
            starts[k] = day
            ends[k] = day + spans["SCST"][1]
            pending.remove(k)
        if pending:
            continue
        score = (sum(ends.values()), max(ends.values()))
        if best is None or score < best[0]:
            best = (score, starts, used)
    require(best, "no feasible resource calendar")
    return patterns, best[1], list(map(max, zip(*best[2]))), cap


def register(data):
    import re

    proc = data["proc"]
    name = re.search(r"^# (\S+) .*?revision (\w+)", proc, re.M)
    require(name, "missing active revision")
    doc = name[1]
    rows = []
    for r in data["params"]:
        require("\n" + r["clause"] + " " in proc, "missing parameter authority")
        rows.append(
            [
                r["parameter"],
                doc,
                r["clause"],
                r["value"],
                r["unit"],
                "all zone-lifts where applicable",
            ]
        )
    rule_rows = [
        ("activity precedence", "3.1", "all", "dependencies", "sequence"),
        ("issued activity duration", "3.2", "finish exclusive", "days", "sequence"),
        (
            "plank bearing and end restraint",
            "4.8",
            "secure",
            "ends and laps",
            "scaffolds",
        ),
        ("scaffold duty", "5.1", "light", "default", "scaffolds"),
        ("face coverage", "5.2", "round up", "bays", "scaffolds"),
        ("bucket placement", "5.3", "heavy", "duty", "bucket zones"),
        (
            "protective deck over occupied spaces",
            "5.4",
            "medium",
            "duty",
            "occupied zones",
        ),
        ("capacity and shore extension", "6.1", "rated", "catalogue", "posts"),
        ("temporary bracing", "6.2", "greater of wind and notional", "lb", "all lifts"),
        (
            "early strike only under reshoring",
            "6.3",
            "mix schedule",
            "days",
            "all pours",
        ),
        ("concurrent reshoring", "6.4", "RS-16", "post type", "all pours"),
        (
            "current drawings on site and competent design review",
            "6.5",
            "required",
            "hold",
            "site",
        ),
        ("zone exclusion", "7.2", 1, "active lift per zone", "all zones"),
        ("open egress routes", "7.3", 2, "means", "every level"),
        ("clear of openings", "8.4", 6, "ft", "staging"),
        ("lift capacity", "9.1", "interpolate by working radius", "lb", "all picks"),
        ("power line control", "9.2", "option3", "Table A", "all picks"),
    ]
    rows.extend(
        [label, doc, clause, value, unit, bound]
        for label, clause, value, unit, bound in rule_rows
        if "\n" + clause + " " in proc
    )
    cfr = [
        ("451", "(a)(1)", "scaffold capacity", "scaffold_capacity_factor"),
        ("451", "(a)(6)", "qualified designer", None),
        ("451", "(b)(1)", "platform fully planked", None),
        (
            "451",
            "(b)(1)(i)",
            "maximum clear gap between adjacent platform units and uprights",
            None,
        ),
        (
            "451",
            "(b)(1)(ii)",
            "residual opening limit only where a wider space is demonstrated necessary",
            None,
        ),
        ("451", "(c)(1)", "height to base ratio", "height_to_base_ratio_limit"),
        ("451", "(c)(1)(i)", "restraint location at both legs", None),
        ("451", "(b)(2)", "platform width", "platform_min_width_in"),
        ("451", "(b)(3)", "front gap", "platform_front_edge_max_in"),
        ("451", "(c)(1)(ii)", "tie height ratio", "height_to_base_ratio_limit"),
        ("451", "(c)(1)(ii)", "narrow tie interval", "tie_interval_narrow_ft"),
        ("451", "(c)(1)(ii)", "wide tie interval", "tie_interval_wide_ft"),
        ("451", "(c)(1)(ii)", "tie column interval", "tie_horizontal_interval_max_ft"),
        ("451", "(c)(2)", "base plates and mud sills", None),
        ("451", "(e)(1)", "independent access", None),
        ("451", "(e)(2)(iii)", "rest interval", "rest_platform_interval_ft"),
        ("451", "(g)(1)", "fall protection", "fall_protection_height_ft"),
        ("451", "(g)(4)(i)", "open sides and ends", None),
        ("451", "(g)(4)(ii)", "minimum top rail", "guardrail_min_height_in"),
        ("451", "(g)(4)(ii)", "maximum top rail", "guardrail_max_height_in"),
        ("703", "(a)(1)", "vertical and lateral demand", None),
        ("703", "(a)(2)", "current plans at site", None),
        ("703", "(b)(10)", "immediate reshores on striking", None),
        ("703", "(e)(1)", "sufficient strength before striking", None),
        ("703", "(e)(2)", "strength before reshore release", None),
        ("34", "(a)", "maintain exit routes", None),
        ("34", "(c)", "unobstructed egress", None),
        ("250", "(a)(2)(i)", "floor safe load limit", None),
        ("250", "(b)(1)", "opening setback", None),
        (
            "1408",
            "(a)(2)(iii)",
            "demarcate and respect Table A",
            "table_a_min_approach_ft",
        ),
    ]
    for section, clause, subject, item in cfr:
        if "1926." + section not in proc:
            continue
        val, unit = (
            next(
                (r["value"], r["unit"])
                for r in data["params"]
                if r["parameter"] == item
            )
            if item
            else ("required", "control")
        )
        if clause == "(b)(1)" and section == "451":
            val, unit = "yes", "fully planked"
        if section == "451" and clause in ("(b)(1)(i)", "(b)(1)(ii)"):
            val, unit = (1 if clause.endswith("(i)") else 9.5), "in"
        if subject == "opening setback":
            val, unit = 6, "ft"
        rows.append(
            [
                subject,
                "29 CFR 1926." + section,
                "1926." + section + clause,
                val,
                unit,
                "all applicable activities",
            ]
        )
    return rows, doc, name[2]


def archive(folder, destination):
    import hashlib

    data = read_project(folder)
    p = data["p"]
    require(
        "revision C" in data["proc"] and "supersedes revision B" in data["proc"],
        "unrecognized revision history",
    )
    handover = only(folder.rglob("instruction_to_engineer.md")).read_text()
    require(
        "revision A" in handover and "superseded" in handover,
        "baseline authority unclear",
    )
    plan = data["plans"]
    groups = data["groups"]
    pattern, start, peak, limits = schedule(data)
    sequence = []
    stability = []
    occupancy = []
    details = []
    calendar = {}
    for k in sorted(start, key=lambda k: (start[k], k)):
        r = data["work"][k]
        x = data["profiles"][k]
        v = plan[k]
        span = pattern[k][0]
        zone, level = r["zone"], r["level"]
        f = lambda op, t: start[k] + span[op][t]
        b = v["bracing"]
        sh = v["shoring"]
        sc = v["scaffold"]
        v["reshore"].update(
            install_day=f("STRK", 0), remove_day=f("POUR", 1) + x["full"]
        )
        total_hours = 0
        for op in span:
            row = groups[k][op]
            aid = row["activity_id"]
            st = f(op, 0)
            end = f(op, 1)
            volume = (
                x["face"] * sc["base_width_ft"] * x["height"]
                if op in ("SCAF", "SCST")
                else x["area"] * float(r["clear_height_ft"])
            )
            calendar[aid] = st, end
            total_hours += float(row["crane_hours"])
            sequence.append(
                [
                    aid,
                    zone,
                    level,
                    op,
                    row["predecessors"],
                    row["duration_days"],
                    st,
                    end,
                    row["crew_type"],
                    row["crane_hours"],
                    round(volume, 3),
                ]
            )
        occupancy.append(
            [
                k,
                zone,
                level,
                start[k],
                f("SCST", 1),
                f("SHOR", 0),
                f("STRK", 1),
                round(total_hours, 3),
                x["lay"],
            ]
        )
        stability.append(
            [
                k,
                zone,
                level,
                b["lateral_system"],
                round(x["lateral"], 3),
                b["capacity_lb"],
                "pass" if b["capacity_lb"] >= x["lateral"] else "fail",
            ]
        )
        plank = data["plank"]
        net = sc["platform_capacity_lb"] - sc["planks_per_bay"] * float(
            plank["weight_lb"]
        )
        applied = p["scaffold_capacity_factor"] * sc["maximum_intended_load_lb"]
        ratios = {
            "shore bearing": sh["design_load_per_post_lb"] / x["capacity"],
            "lateral bracing": x["lateral"] / b["capacity_lb"],
            "crane pick": x["pick"] / v["crane"]["rated_capacity_lb"],
            "scaffold load": applied / net,
        }
        governing = max(ratios, key=ratios.get)
        details.append(
            f"| {k} | {x['duty']} | {x['lag']} | {x['load']:.1f} | {x['capacity'] - sh['design_load_per_post_lb']:.1f} | {b['capacity_lb'] - x['lateral']:.1f} | {v['crane']['rated_capacity_lb'] - x['pick']:.1f} | {net - applied:.1f} | {governing} ({ratios[governing]:.1%}) |"
        )
    require(calendar.keys() == data["acts"].keys(), "lost activity")
    for aid, r in data["acts"].items():
        st, end = calendar[aid]
        require(end - st == int(r["duration_days"]), "duration")
        require(
            all(calendar[x][1] <= st for x in r["predecessors"].split(";") if x),
            "dependency",
        )
    register_rows, document, rev = register(data)
    completion = max(b for a, b in calendar.values())
    notes = f"""# Frame extension over occupied space

For independent engineering review only. The computational proposal has no professional seal. A qualified temporary works designer must check the support details, ground capacity, lifting positions and access before work is released.

## Governing record
{document} revision {rev} governs. The issued {document} revision C supersedes revision B. Where they conflict, revision B has no authority. The superseded baseline programme revision A is also excluded. The issued activity list governs durations, crane hours and precedence. I used the earliest permissible striking age only with concurrent reshoring. The schedule takeoff controls where an architectural export covers only part of the building. The issued mix schedule sets the early strike age. Full strength governs final removal. I have not carried over the method statement for unrelated facade work.

## Striking and reshoring method
The striking method follows the concrete mix schedule and the temporary works procedure, clauses 6.3 and 6.4. The table gives the minimum curing interval in days from the end of the pour to the start of striking. A later measured strength acceptance delays release. The support log must show the reshore installation and removal dates for each zone. Never lift reshores just to free stock.

## Installation and release
Start each lift with column and scaffold work. Use the placement method in the slab and mix schedules. Fit protection over continuing occupation and reserve both stair routes during all lifts. Check the deck and shore bearings before loading. Each post carries pressure times its tributary square. Temporary cross braces resist the larger of wind and the notional fraction of wet construction load. No adjacent diaphragm receives advance credit.

Measure cure from completion of placement. Check actual strength before releasing forms. At the specified early age, replace each shore progressively with RS-16 support at {p["reshore_spacing_ft"]:g} ft centres. Leave reshores until full strength. Do not transfer an unsupported load while changing the support system. Retain current drawings on site.

Install plates and mud sills under the standards. Include each plank's self weight in the capacity check as well as four times the intended live load. Fully plank every working level between the uprights and guardrail supports. Space the whole boards evenly across the bay so that both edge clearances and all joints stay within 1 inch. This design does not rely on the wider opening exception. Check member alignment at both legs and anchor each end and the intermediate columns at the elevations in the schedule. The first tie is at the horizontal member nearest the 4:1 height. Check the last tie against the top of the scaffold. Secure plank ends and laps. Guard open sides and ends and provide fall arrest and stair access with intermediate rests. Mark each crane sector at its scheduled radius and enforce option 3 with a dedicated observer. Keep the supply live for planning purposes. Hold the pick if the line clearance cannot be maintained. Keep the storage exclusion around openings clear.

## Resource replay
Finish day {completion}, leaving {p["programme_deadline_days"] - completion:g} days. Finish dates are exclusive. Peak simultaneous usage and issued limits follow.

"""
    for label, used, cap in zip(
        [
            "gangs",
            "crane hours per shift",
            "shoring ft²",
            "scaffold ft",
            "laydown units",
            "shored stair zones",
        ],
        peak,
        limits,
    ):
        notes += f"- {label} — {used:.2f} of {cap:g} with {cap - used:.2f} remaining.\n"
    notes += (
        """
## Governing constraint per zone and margins applied

For each zone-lift the governing constraint is the highest utilization among the four listed capacity checks. Programme and stock are shared constraints. Post, bracing, pick and platform margins are available capacity less demand. Platform margin includes the plank self weight and factored intended load. The first margin is per post, the second for all braces in the zone, the third at the tabulated lift radius.

| Lift | Duty | Cure days | Design psf | Post lb | Bracing lb | Pick lb | Deck lb | Governing constraint |
|---|---|---:|---:|---:|---:|---:|---:|---|
"""
        + "\n".join(details)
        + """

Design schedule geometry adapted from the LivingBIM Dataset, As-designed and As-built Dataset for an Academic Building including BIM 3d models, Point Clouds, and Panoramic Images, DOI 10.5281/zenodo.17934615, CC BY 4.0 (https://creativecommons.org/licenses/by/4.0/). Sequence and temporary works are derived calculations.
"""
    )
    files = {}

    def table(name, header, rows):
        out = io.StringIO()
        wr = csv.writer(out, lineterminator="\n")
        wr.writerow(header.split())
        wr.writerows(rows)
        files[name + ".csv"] = out.getvalue()

    table(
        "construction_sequence",
        "activity_id zone level activity_type predecessors duration_days start_day finish_day crew crane_hours workspace_volume_cf",
        sequence,
    )
    table(
        "stability_check",
        "stage_id zone level lateral_system demand_lb capacity_lb verdict",
        stability,
    )
    table(
        "occupancy_report",
        "zone_lift zone level occupied_from_day occupied_to_day shored_from_day shored_to_day crane_hours_total laydown_units",
        occupancy,
    )
    table(
        "constraint_register",
        "requirement document clause value unit items_bound",
        register_rows,
    )
    files["temporary_works.json"] = json.dumps(
        dict(
            designer="Datum computational design, qualified review pending",
            drawing_reference=f"{document} revision {rev} / issued model schedules and temporary works design",
            zone_lifts=plan,
        ),
        indent=2,
        allow_nan=False,
    )
    files["method_note.md"] = notes
    destination.parent.mkdir(exist_ok=True)
    require(
        not destination.parent.is_symlink() and not destination.is_symlink(),
        "unsafe path",
    )
    with zipfile.ZipFile(destination, "x") as z:
        for key, value in files.items():
            z.writestr(
                zipfile.ZipInfo(key), value.encode(), compress_type=zipfile.ZIP_DEFLATED
            )
    with zipfile.ZipFile(destination) as z:
        require(
            z.testzip() is None
            and all(z.read(k) == val.encode() for k, val in files.items()),
            "archive differs",
        )
    return dict(
        activities=len(calendar),
        lifts=len(plan),
        completion=completion,
        peak=peak,
        limits=limits,
        sha256=hashlib.sha256(destination.read_bytes()).hexdigest(),
    )


if __name__ == "__main__":
    import sys

    out = Path(sys.argv[1])
    print(json.dumps(archive(out.parent.parent, out)))
