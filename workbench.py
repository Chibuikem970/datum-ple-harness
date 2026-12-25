"""Tools for task-side computation, model vision, app discovery and review."""

import base64
import json
import re
import shlex
from decimal import Decimal, localcontext
from pathlib import Path

from taskbridge import Cancelled, MCPClient


def clip(s, size=18000):
    s = str(s)
    if len(s) <= size:
        return s
    return (
        s[: size * 2 // 3]
        + "\n... [middle omitted; narrow query] ...\n"
        + s[-size // 3 :]
    )


def schema(tool_name, description, **params):
    props, required = {}, []
    for key, info in params.items():
        if not key.endswith("_"):
            required.append(key)
        typ, desc = info.split(" ", 1)
        props[key.rstrip("_")] = dict(type=typ, description=desc)
    return dict(
        type="function",
        function=dict(
            name=tool_name,
            description=description,
            parameters=dict(type="object", properties=props, required=required),
        ),
    )


BASE = [
    schema(
        "shell",
        "Bash in project; persistent files, fresh shell. Use python3 or provided tools.",
        command="string Command to run",
        seconds_="integer Timeout 1-600, default 120",
    ),
    schema(
        "write",
        "Create/replace a UTF-8 file in the task. Parents created.",
        path="string Target path",
        content="string Literal contents",
        append_="boolean Append instead",
    ),
    schema(
        "view",
        "Look at a small PNG or JPEG in the task. For PDFs render a page or crop to /tmp first.",
        path="string PNG or JPEG path up to 3 MB",
    ),
    schema(
        "note",
        "Store or replace a short project fact through context compression. Use source locations.",
        key="string Short label",
        value="string Findings, assumptions, paths or remaining work",
    ),
    schema(
        "issue",
        "Register a required output for automatic read-back before finishing. One per file.",
        path="string Exact final path, not scratch",
        requirement="string What belongs here, per brief",
        members_="string For ZIP, newline-separated exact required member paths from the brief",
    ),
    schema(
        "margin",
        "Independently compare two quantities in common base units. Reuse label to update.",
        label="string Binding requirement or critical check",
        source="string Drawing, clause or cell reference",
        value="string Observed numeric value",
        unit="string Units of observation",
        op="string One of <=, >=, <, >, ==",
        limit="string Numeric threshold",
        limit_unit="string Threshold unit",
    ),
    schema(
        "probe",
        "Run and retain an executable check. Use assertions that read the actual deliverable. Rerun after edits.",
        name="string Reusable check name",
        command="string Self-contained bash, exit 0 for pass and print evidence",
    ),
    schema(
        "inspect",
        "Reopen all registered deliverables and report file issues and current evidence.",
    ),
]
APPS = [
    schema(
        "find_app",
        "Search project apps by keyword or get exact schemas by tool name. Empty query lists names.",
        query="string Search words or server/tool",
        offset_="integer Page offset, default 0",
    ),
    schema(
        "app",
        "Call a discovered local project tool. Optionally save its complete JSON response in task scratch space.",
        tool="string server/tool from find_app",
        arguments="string JSON object encoded as a string",
        save_="string Optional /tmp output path",
    ),
]
# Scale factors relative to common units. Unrecognised units only compare verbatim.
UNITS = {}
for group, items in {
    "length": "mm:0.001 cm:0.01 m:1 km:1000 in:0.0254 ft:0.3048",
    "area": "mm2:0.000001 cm2:0.0001 m2:1 ft2:0.09290304 in2:0.00064516",
    "force": "N:1 kN:1000 MN:1000000 lbf:4.4482216152605 kip:4448.2216152605",
    "pressure": "Pa:1 kPa:1000 MPa:1000000 GPa:1000000000 psi:6894.757293168 ksi:6894757.293168",
    "current": "mA:0.001 A:1 kA:1000",
    "voltage": "V:1 kV:1000",
    "power": "W:1 kW:1000 MW:1000000",
    "apparent": "VA:1 kVA:1000 MVA:1000000",
    "energy": "Wh:1 kWh:1000 MWh:1000000",
    "ratio": "%:0.01 1:1",
    "mass": "g:0.001 kg:1 t:1000",
    "time": "s:1 min:60 h:3600",
    "moment": "Nm:1 kNm:1000",
    "flow": "L/s:0.001 m3/s:1",
}.items():
    for pair in items.split():
        unit, factor = pair.split(":")
        UNITS[unit] = group, Decimal(factor)


# Produce cross-checks for unambiguous standalone scalar mentions only.
# Never rewrite the source. Omit ratios, compound units and ambiguous groupings.
ALIASES = {
    "metre": "m",
    "meter": "m",
    "millimetre": "mm",
    "millimeter": "mm",
    "centimeter": "cm",
    "centimetre": "cm",
    "kilometer": "km",
    "kilometre": "km",
    "inch": "in",
    "inches": "in",
    "foot": "ft",
    "feet": "ft",
}
ALIASES.update(
    {k + "s": v for k, v in list(ALIASES.items()) if k.endswith(("er", "re"))}
)
CANON = {
    "length": "mm",
    "power": "W",
    "force": "N",
    "pressure": "Pa",
    "current": "A",
    "voltage": "V",
    "mass": "kg",
    "apparent": "VA",
    "energy": "Wh",
}
MENTION = re.compile(
    r"(?<![\w.,/+-])([+-]?(?:\d{1,14}(?:\.\d{1,12})?|\.\d{1,12}))\s*([a-zA-Z]+)\b(?!\s*(?:[/^*·²³]|per\b|squared\b|cubed\b))"
)


def equivalents(text, compare=True):
    pairs = []
    groups = {}
    for match in MENTION.finditer(text):
        num, raw = match.groups()
        if raw == "in":
            continue  # often the English preposition
        u = ALIASES.get(raw, raw)
        if u not in UNITS:
            continue
        family, f = UNITS[u]
        target = CANON.get(family)
        if not target:
            continue
        with localcontext() as ctx:
            ctx.prec = 50
            v = Decimal(num) * f / UNITS[target][1]
            hint = f"{num} {raw} = {v.normalize():f} {target}"
        groups.setdefault(target, []).append(v)
        if target != u and hint not in pairs:
            pairs.append(hint)
    pairs = pairs[:18]
    if compare:
        for unit, nums in groups.items():
            if len(nums) != 2:
                continue
            with localcontext() as ctx:
                ctx.prec = 50
                x, y = nums
                relation = "below" if x < y else "above" if x > y else "equal to"
                pairs.append(
                    f"{x.normalize():f} {unit} is {relation} {y.normalize():f} {unit} (difference {abs(x - y).normalize():f} {unit}). Check which, if either, is a binding limit."
                )
    return "; ".join(pairs)


def margin(label, source, value, unit, op, limit, limit_unit):
    def parse(num, u):
        if not u.strip():
            raise ValueError("Unit required")
        u = u.strip().replace("²", "2").replace("³", "3").replace("^", "")
        group, f = UNITS.get(u, ("literal:" + u, Decimal(1)))
        d = Decimal(str(num))
        if not d.is_finite() or abs(d.adjusted()) > 100 or len(str(num)) > 64:
            raise ValueError("Need a finite decimal quantity")
        return group, d * f, f

    with localcontext() as ctx:
        ctx.prec = 90
        g, x, _ = parse(value, unit)
        h, y, k = parse(limit, limit_unit)
        if g != h:
            raise ValueError(
                "Different dimensions or unsupported conversion. Check original units."
            )
        if op not in ("<", "<=", ">", ">=", "=="):
            raise ValueError("Unsupported comparison")
        slack = (
            (y - x)
            if op.startswith("<")
            else (x - y)
            if op.startswith(">")
            else -abs(x - y)
        ) / k
        ok = slack > 0 or (slack == 0 and "=" in op)
        return dict(
            label=label,
            source=source,
            comparison=f"{value} {unit} {op} {limit} {limit_unit}",
            margin=str(slack.normalize()),
            unit=limit_unit,
            passed=ok,
        )


class Workbench:
    def __init__(self, session):
        self.s = session
        self.notes, self.paths, self.checks, self.apps, self.catalog = (
            {},
            {},
            {},
            {},
            {},
        )
        self.tools = BASE + (APPS if session.mcp_servers else [])
        self.images, self.events = [], []
        self.required = {}
        self.vision = True
        self.epoch = 0
        self.last_audit = ""
        self.file_errors = []
        self.failures = 0

    def memory(self):
        return clip(
            json.dumps(
                dict(
                    change_counter=self.epoch,
                    notes=self.notes,
                    outputs=self.paths,
                    checks=self.checks,
                    recent=self.events[-8:],
                ),
                ensure_ascii=False,
            ),
            24000,
        )

    async def discover(self, query, offset=0):
        for spec in self.s.mcp_servers:
            server = spec["name"]
            if server not in self.apps:
                c = MCPClient(self.s, spec["url"])
                await c.initialize()
                for item in await c.list_tools():
                    self.catalog[server + "/" + item["name"]] = item
                self.apps[server] = c
        words = re.findall("[a-z0-9]+", query.lower())

        def rank(k):
            return sum(
                4 * (w in k.lower()) + (w in self.catalog[k]["description"].lower())
                for w in words
            )

        exact = [k for k in self.catalog if query in (k, k.split("/", 1)[1])]
        if exact:
            return json.dumps({k: self.catalog[k] for k in exact}, ensure_ascii=False)
        names = sorted(self.catalog, key=lambda k: (-rank(k), k))
        subset = names[offset : offset + 35]
        return (
            f"{len(names)} tools, offset {offset}. Query exact name for schema.\n"
            + "\n".join(k + " " + self.catalog[k]["description"][:140] for k in subset)
        )

    async def inspect(self):
        self.file_errors = []
        if not self.paths:
            return "No registered files. Register required outputs with issue, or verify requested app edits via app read-back."
        code = Path(__file__).with_name("audit.py").read_text()
        cmd = (
            "python3 -c "
            + shlex.quote(code)
            + " "
            + shlex.quote(json.dumps({p: self.required.get(p, []) for p in self.paths}))
        )
        r = await self.s.exec(cmd, 90)
        self.last_audit = clip(f"exit={r['exit_code']} {r['output']}", 12000)
        # Parse the raw response before clipping it for the model. A partial
        # bridge response must never become an all-clear.
        seen = set()
        for line in r["output"].splitlines():
            try:
                record = json.loads(line)
                path, errors = record["path"], record["errors"]
                if path not in self.paths or not isinstance(errors, list):
                    continue
                seen.add(path)
                if errors:
                    self.file_errors.append(
                        path + " — " + clip(", ".join(map(str, errors)), 400)
                    )
            except (ValueError, TypeError, KeyError):
                continue
        if r["exit_code"] or r.get("truncated") or r.get("timed_out"):
            self.file_errors.append(
                "File audit incomplete. Run inspect and check the task shell."
            )
        for path in self.paths:
            if path not in seen:
                self.file_errors.append(path + " — no readable inspection result")
        stale = [
            k
            for k, v in self.checks.items()
            if k.startswith("probe/") and v.get("epoch") != self.epoch
        ]
        failed = [k for k, v in self.checks.items() if not v.get("passed")]
        if stale:
            self.last_audit += (
                "\nPossible changes since probe, repeat if material: " + str(stale)
            )
        if failed:
            self.last_audit += "\nFailed or unresolved checks: " + str(failed)
        return self.last_audit

    async def call(self, name, a):
        if name in ("shell", "probe"):
            timeout = max(
                1, min(int(a.get("seconds", 180 if name == "probe" else 120)), 600)
            )
            r = await self.s.exec(a["command"], timeout)
            ok = r["exit_code"] == 0 and not r.get("timed_out")
            msg = f"exit={r['exit_code']} truncated={bool(r.get('truncated'))}\n{r['output']}"
            if name == "probe":
                self.checks["probe/" + a["name"]] = dict(
                    passed=ok,
                    result=clip(msg, 1300),
                    command=clip(a["command"], 600),
                    epoch=self.epoch,
                )
            else:
                self.epoch += 1
            if not ok:
                self.failures += 1
            return msg
        if name == "write":
            self.epoch += 1
            n = await self.s.write_file(a["path"], a["content"], a.get("append", False))
            return f"{a['path']}: {n} bytes on disk"
        if name == "view":
            if not self.vision:
                return "Use text extraction or geometry; image input unavailable."
            buf = await self.s.read_file(a["path"])
            mime = (
                "png"
                if buf.startswith(b"\x89PNG\r\n\x1a\n")
                else "jpeg"
                if buf.startswith(b"\xff\xd8")
                else ""
            )
            if not mime or len(buf) > 3000000 or len(self.images) >= 6:
                return "Render a smaller PNG/JPEG, maximum three per turn."
            data = base64.b64encode(buf).decode()
            self.images.extend(
                [
                    dict(type="text", text=a["path"]),
                    dict(
                        type="image_url",
                        image_url={"url": f"data:image/{mime};base64,{data}"},
                    ),
                ]
            )
            return "Attached after tool results."
        if name == "note":
            self.notes[a["key"][:80]] = clip(a["value"], 2200)
            return "Saved"
        if name == "issue":
            path = a["path"]
            if not isinstance(path, str) or not path.strip() or path.endswith("/"):
                raise ValueError("Register an individual output filename with issue.")
            if "members" in a or path not in self.required:
                self.required[path] = [
                    s.strip() for s in a.get("members", "").splitlines() if s.strip()
                ]
            self.paths[a["path"]] = clip(a["requirement"], 480)
            return "Registered. No file is created by this action."
        if name == "margin":
            key = "limit/" + a["label"]
            self.checks[key] = dict(passed=False, error="Unresolved units or values")
            m = margin(**a)
            self.checks[key] = m
            return json.dumps(m)
        if name == "inspect":
            return await self.inspect() + "\n" + self.memory()
        if name == "find_app":
            return await self.discover(**a)
        if name == "app":
            if not self.apps:
                await self.discover("")
            key = a["tool"]
            if key not in self.catalog:
                matches = [k for k in self.catalog if k.split("/", 1)[1] == key]
                if len(matches) != 1:
                    return "Unknown or ambiguous. Use find_app."
                key = matches[0]
            server, op = key.split("/", 1)
            args = a["arguments"]
            if isinstance(args, str):
                args = json.loads(args)
            if not isinstance(args, dict):
                raise ValueError("arguments must encode a JSON object")
            self.epoch += 1
            result = await self.apps[server].call_tool(op, args)
            data = json.dumps(result, ensure_ascii=False)
            if a.get("save"):
                await self.s.write_file(a["save"], data)
                return "Saved response to " + a["save"] + "\n" + clip(data, 2400)
            return data
        return "Unknown tool. Use one of the listed tools."

    async def execute(self, fn):
        name = fn["name"]
        try:
            args = fn["arguments"]
            a = json.loads(args) if isinstance(args, str) else args
            out = clip(await self.call(name, a))
        except Cancelled:
            raise
        except Exception as exc:
            self.failures += 1
            out = clip(f"Tool error: {type(exc).__name__}: {exc}", 800)
        self.events.append(name + " " + clip(out, 520))
        await self.s.log("datum " + name + " " + clip(out, 160))
        return out
