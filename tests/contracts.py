"""Offline ablation of file-type decisions, independent of PLE scoring.

Pass the kit root and a new results file. This experiment has no role in solve().
It uses only the public task instructions as model inputs. The published
deliverable list supplies the reference labels after inference. No grading
scripts, task files, example answers or project names are embedded here.
"""

import argparse
import json
from pathlib import Path
import re
import sys
import time
from urllib.request import Request, urlopen
from concurrent.futures import ThreadPoolExecutor

import yaml
from huggingface_hub import hf_hub_download, HfApi

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from delivery import targets

MODELS = ("smollm2:360m", "qwen3:1.7b")
TYPES = (".zip", ".py", ".ifc")
CHOICES = ("ZIP", "PY", "IFC", "OTHER")


def category(path):
    ext = Path(path).suffix.lower()
    return ext[1:].upper() if ext in TYPES else "OTHER"


def excerpt(brief):
    text = " ".join(brief.split())
    match = re.search(r"(?:output|submission)/[\w./-]+\.[a-z0-9]+", text, re.I)
    if match:
        return text[max(0, match.start() - 140) : match.end() + 85]
    return text[:110] + " ... " + text[-130:]


def infer(model, brief):
    prompt = (
        "What must be handed in? Classify the outer file, ignoring its contents. "
        "ZIP = zip archive, PY = python script, IFC = model file, OTHER = folder, "
        "message or other format. Choose just one.\n" + excerpt(brief)
    )
    data = dict(
        model=model,
        stream=False,
        messages=[dict(role="user", content=prompt)],
        format={"type": "string", "enum": list(CHOICES)},
        options=dict(
            temperature=0, seed=17, num_predict=10, num_ctx=1024, num_thread=2
        ),
    )
    if model.startswith("qwen3"):
        data["think"] = False
    request = Request(
        "http://127.0.0.1:11434/api/chat",
        json.dumps(data).encode(),
        {"Content-Type": "application/json"},
    )
    start = time.monotonic()
    with urlopen(request, timeout=150) as r:
        ans = json.load(r)
    label = ans["message"]["content"].strip().strip('"').upper()
    return dict(
        model=model,
        raw=label if label in CHOICES else "INVALID",
        prompt=ans.get("prompt_eval_count"),
        generated=ans.get("eval_count"),
        seconds=round(time.monotonic() - start, 3),
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("kit", type=Path)
    parser.add_argument("results", type=Path)
    parser.add_argument("--revision")
    args = parser.parse_args()
    spec = yaml.safe_load((args.kit / "eval/dev_set.yaml").read_text())
    repo = spec["tasks_repo"]
    revision = args.revision or HfApi().dataset_info(repo).sha

    def read(task):
        f = hf_hub_download(
            repo,
            "tasks/" + task["id"] + "/instruction.md",
            repo_type="dataset",
            revision=revision,
        )
        return Path(f).read_text()

    with ThreadPoolExecutor(max_workers=4) as pool:
        briefs = list(pool.map(read, spec["tasks"]))
    print("Read", len(briefs), "public briefs at", revision, flush=True)
    with args.results.open("x") as out:
        for model in MODELS:
            for row, brief in zip(spec["tasks"], briefs):
                res = infer(model, brief)
                paths = targets(brief)
                res["hybrid"] = category(paths[0]) if len(paths) == 1 else res["raw"]
                res["explicit"] = len(paths) == 1
                ref = {category(path) for path in row["deliverables"]}
                if len(ref) != 1:
                    raise ValueError("ambiguous reference")
                res.update(task=row["id"], expected=ref.pop(), revision=revision)
                print(json.dumps(res), file=out, flush=True)
                print(
                    model,
                    row["id"],
                    res["raw"],
                    res["hybrid"],
                    res["expected"],
                    res["seconds"],
                    flush=True,
                )


if __name__ == "__main__":
    main()
