"""File integrity inspection. This source runs inside the task via python3 -c."""

import argparse
import csv
import json
import zipfile
from pathlib import Path, PurePosixPath, PureWindowsPath
from xml.etree import ElementTree as ET


def reject_constant(x):
    raise ValueError(x)


def unique_keys(items):
    result = {}
    for key, value in items:
        if key in result:
            raise ValueError("duplicate JSON key " + key[:120])
        result[key] = value
    return result


def validate_source(value, name):
    if name.lower().endswith(".json"):
        json.loads(value, parse_constant=reject_constant, object_pairs_hook=unique_keys)
    else:
        # ast.parse alone accepts constructs such as return outside a function.
        compile(value, name, "exec", dont_inherit=True)


def inspect(name, required=()):
    path = Path(name)
    out = dict(path=str(name), errors=[], warnings=[])
    bad, warn = out["errors"].append, out["warnings"].append
    try:
        if path.is_symlink():
            bad("symbolic link instead of a regular deliverable")
            return out
        if not path.is_file():
            bad("missing or not a regular file")
            return out
        size = out["bytes"] = path.stat().st_size
        if not size:
            bad("empty file")
            return out
        ext = path.suffix.lower()
        with path.open("rb") as f:
            start = f.read(1024)
            f.seek(max(0, size - 4096))
            end = f.read()
        if ext in (".zip", ".xlsx", ".docx", ".pptx", ".xlsm"):
            with zipfile.ZipFile(path) as z:
                members = [i for i in z.infolist() if not i.is_dir()]
                names = [i.filename for i in members]
                out.update(count=len(names), sample=names[:20])
                if not members or not any(i.file_size for i in members):
                    bad("archive has no content")
                if len(names) != len(set(str(PurePosixPath(n)) for n in names)):
                    bad("duplicate names in archive")
                if any(
                    PurePosixPath(s).is_absolute()
                    or PureWindowsPath(s).drive
                    or ".." in PurePosixPath(s).parts
                    or "\\" in s
                    for s in names
                ):
                    bad("unsafe or ambiguous archive path")
                if sum(i.file_size for i in members) <= 96 * 1024**2:
                    broken = z.testzip()
                    if broken:
                        bad("CRC failure: " + broken)
                else:
                    warn("CRC scan skipped due to expanded size")
                if ext == ".zip":
                    for key in dict.fromkeys(required):
                        if key not in names:
                            bad("missing member " + key)
                            continue
                        length = z.getinfo(key).file_size
                        if not length:
                            bad("empty member " + key)
                        elif length <= 4_000_000 and key.lower().endswith(
                            (".json", ".py")
                        ):
                            try:
                                value = z.read(key).decode("utf-8-sig")
                                validate_source(value, key)
                            except (SyntaxError, ValueError) as exc:
                                bad(f"invalid {key}: {str(exc)[:120]}")
                if ext != ".zip":
                    root = {
                        ".docx": "word/document.xml",
                        ".pptx": "ppt/presentation.xml",
                    }.get(ext, "xl/workbook.xml")
                    for key in ("[Content_Types].xml", root):
                        if z.getinfo(key).file_size <= 12_000_000:
                            ET.fromstring(z.read(key))
                        else:
                            warn("large XML, parse skipped")
                    if root.startswith("xl/"):
                        n = missing = 0
                        for key in names:
                            if not key.startswith(
                                "xl/worksheets/sheet"
                            ) or not key.endswith(".xml"):
                                continue
                            if z.getinfo(key).file_size > 12_000_000:
                                warn("large sheet, inspect separately")
                                continue

                            for cell in ET.fromstring(z.read(key)).findall(".//{*}c"):
                                if cell.get("t") == "e" and len(out["errors"]) < 8:
                                    bad(
                                        "spreadsheet error "
                                        + key
                                        + "!"
                                        + str(cell.get("r"))
                                    )
                                if cell.find("{*}f") is not None:
                                    n += 1
                                    missing += not bool(cell.findtext("{*}v"))
                        out["formulas"] = n
                        if missing:
                            warn(
                                f"{missing} formula cells without cached value; verify recalculation"
                            )
        elif ext == ".pdf":
            if b"%PDF-" not in start or b"%%EOF" not in end:
                bad("missing PDF header or trailer")
            try:
                import fitz
            except ImportError:
                warn("header check only")
            else:
                with fitz.open(path) as doc:
                    out["pages"] = len(doc)
                    if not len(doc) or doc.needs_pass:
                        bad("unreadable PDF")
        elif ext == ".ifc":
            if b"ISO-10303-21;" not in start or b"END-ISO-10303-21;" not in end:
                bad("STEP header/trailer missing")
            try:
                import ifcopenshell
            except ImportError:
                warn("header check only; validate geometry separately")
            else:
                doc = ifcopenshell.open(str(path))
                out.update(schema=doc.schema, products=len(doc.by_type("IfcProduct")))
                if not out["products"]:
                    warn("no products")
        elif ext in (".py", ".json", ".csv", ".txt", ".md") and size < 12_000_000:
            body = path.read_text(encoding="utf-8-sig")
            if not body.strip():
                bad("blank")
            if ext in (".py", ".json"):
                validate_source(body, str(path))
            elif ext == ".csv":
                widths = set()
                with path.open(encoding="utf-8-sig", newline="") as stream:
                    for row in csv.reader(stream, strict=True):
                        widths.add(len(row))
                if len(widths) > 1:
                    warn("unequal CSV row lengths")
        else:
            warn("size check only")
    except Exception as exc:
        bad(f"{type(exc).__name__}: {str(exc)[:200]}")
    return out


def main():
    parser = argparse.ArgumentParser(
        description="Reopen deliverables and print one JSON report per file."
    )
    parser.add_argument(
        "files",
        help='JSON map of output paths to required archive members, e.g. \'{"a.zip":["answer.json"]}\'',
    )
    args = parser.parse_args()
    try:
        files = json.loads(args.files)
        if not isinstance(files, dict) or any(
            not isinstance(items, list) or not all(isinstance(k, str) for k in items)
            for items in files.values()
        ):
            raise ValueError(
                "expected a JSON object mapping filenames to arrays of strings"
            )
    except ValueError as exc:
        parser.error(str(exc))
    for name, required in files.items():
        print(json.dumps(inspect(name, required)), flush=True)


if __name__ == "__main__":
    main()
