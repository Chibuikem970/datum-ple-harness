# Datum

An engineering task harness for [PLE](https://github.com/google-research/ple). The default is one Google-sponsored Gemini 4 Neon endpoint. Software is licensed under Apache 2.0. See NOTICE for the upstream transport and documentation terms.

## Start with an offline check

The service uses Python 3.12. From the repository root, run the following in a temporary environment. Installing dependencies needs package access. The tests use synthetic inputs and loopback connections. No inference key, competition data or Docker is needed for these checks.

    uv run --no-project --python 3.12 --with-requirements requirements.txt python -m unittest discover -s tests -v
    uv run --no-project --python 3.12 --with-requirements requirements.txt python tests/compare.py .

To check the service boundary on Linux, place the trusted PLE kit at `../ple-kit`. With both projects' dependencies installed and the kit on the Python path, run

    PYTHONPATH=../ple-kit python tests/verify_service.py

This starts the real `serve.py` process. It supplies the kit's text and MCP examples over WebSocket, starts the kit's local MCP stub with a fresh random value, and validates file content, read-back, protocol requests and the final reply. This narrow test cannot certify the Docker build, a live inference endpoint or an engineering result.

## When is it safe to say the file is ready?

I held the proposed final message constant and varied only what was on disk. The driver received an identical scripted sequence in each version with optional model review off. A withheld close counts as correct if the prescribed file is missing or broken. A valid file should be accepted, including a valid report of a design deficiency.

| Offline fixture | Earlier version | Current check |
| --- | ---: | ---: |
| Defective outputs held for repair | 2/9 | 9/9 |
| Valid outputs accepted | 4/4 | 4/4 |
| Visual payloads preserved for the next turn | 1/3 | 3/3 |

The old controller detected a missing or unchanged single target. It accepted a changed script containing a top-level return, a missing file registered during the job, a truncated PDF, two invalid ZIP submissions and two failed folder deliveries. The current controller requests repair after a failed disk check. The fixture stays broken deliberately, so this experiment measures detection. Separate unit tests simulate successful repairs. The three visual cases use 40,000, 400,000 and 3,900,000 characters in place of a picture. Retention is a transport test and says nothing about interpretation accuracy. None of these fixtures contributes to the public PLE score.

To repeat the controlled comparison, keep this checkout and make a second worktree from the earlier version. Use an environment with the pinned requirements.

    git worktree add --detach ../datum-original ef5e31b761a23f7b4d2307d9d9a27507ede6d109
    python tests/compare.py ../datum-original
    python tests/compare.py .

## What the public runs show

The [exported IFC model](artifacts/data-center-site-model/files/app/files/frontier__DCBim__p6_002/submission/model.ifc) passed 17 of 17 requirements on the public site task. The official kit scored it 1.000. One of 29 public tasks has a usable export. Counting missing tasks as zero gives 1/29 (0.03448). This is a local development result. No hidden score is available.

| Local run | Task | Configured model | Layouts | Score | Weighted length (m) |
| --- | --- | --- | ---: | ---: | ---: |
| Original controller | Overhead routing | Qwen3 1.7B | — | 0.000 | — |
| campus-one | Campus siting | Qwen3 1.7B | 1 | 1.000 | 311.6 |
| campus-a, submitted | Campus siting | Qwen3 1.7B | 8,192 | 1.000 | 272.2 |
| campus-alt | Campus siting | SmolLM2 360M | 8,192 | 1.000 | 272.2 |

The routing attempt ended with the starter script unchanged. It produced no usable artifact. In the new controller, `delivery.py` records the initial footprint of a single clearly identified deliverable. It compares the file at close and requests repair if the path is absent or unchanged. An ambiguous destination goes through the general tool and review loop. A separate transfer path handles narrow requests to copy a literal line or the single word returned by a named no-argument tool. A direct transfer succeeds only if the bytes read back match the requested text.

For a compatible phased campus brief, `campus.py` reads parcel geometry, program areas, setbacks, environmental buffers and equipment properties at runtime. It searches a south-entry spine with a cross aisle, checks noise and screening over both phases, and ranks layouts by penalties and weighted route length. It writes footprints, real storeys, property sets and network topology into the supplied STEP template. No layout coordinates come from a stored solution. Its topology and clause parser are deliberately narrow. It uses conservative bounding rectangles around exclusions and assumes two halls, two buffered exclusion polygons and a rectangular parcel. Other cases can fall back to the model. A feasible output does not establish optimality.

The recorded site runs used the original controller at [ef5e31b](https://github.com/Chibuikem970/datum-ple-harness/tree/ef5e31b761a23f7b4d2307d9d9a27507ede6d109). That version wrote the site solution before an optional advisory model call. All three runs completed without a usable review response. The revised solver reads the saved IFC network, checks its identifiers, feed graph and energization phases, and recomputes both weighted lengths directly from the exported routes. This replaces the advisory call for this structured case. Unsupported briefs still use the model. The earlier site grades cannot establish a performance gain for these revisions. The model comparison measures resilience of this path and cannot establish relative language-model reasoning quality. The mechanical grader used no LLM judge. The official submission selects Gemini 4 Neon. The original development runs used a local configuration and the Python files of that earlier revision. The generated manifest captures their file digests. Its base commit was 43e35e9cd7162ab6fdd67c79a34cb7d3cbb65854 with those changes still uncommitted. The optional trajectory is omitted from the public repository.

## Repeat the local experiment

Use the PLE kit revision in the execution section, a Docker host, and an authorized Hugging Face login for the dataset. The recorded dataset revision was `a10b6d1b56534e2b029615b9df903e13d0a20ad7`. The evaluator resolves the dataset head at runtime. Changed data can change results.

In a disposable copy, set `model_api` to `openai-compatible/qwen3:1.7b` or `openai-compatible/smollm2:360m`, use `model_base_url: https://llm.example.org/v1` as the local override placeholder, and set `DATUM_LAYOUTS` in the YAML env mapping to the quoted value `"1"` or `"8192"`. The default is 8,192. Use Ollama on a Docker-reachable host. From the kit directory, with a local copy at `../entry`, run

    MODEL_API_KEY=ollama uv run python eval/run.py ../entry --tasks data-center-site-model --trials 1 --attempts 1 --model-base-url http://127.0.0.1:11434/v1
    uv run python -m kit artifacts ../entry

Use a fresh output directory for each run. Compare the exported files and the grader's `metrics.json` in the run directory. The local advisory cap was 180 seconds. Under the two-CPU development limit, running one evaluation at a time is preferable. The submitted runtime does not depend on Ollama.

## Execution

Use the official kit at 40357c967e22240509792623c54ffd4a61e044d3 with Docker, uv, Harbor 0.20.0 plus websockets, gated dataset access and an authorized inference endpoint. Keep secrets outside this repository. In the adjacent kit directory after configuring MODEL_PROXY_URL, MODEL_PROXY_KEY, HF_TOKEN and any judge override, run

    uv run python -m kit validate ../entry
    uv run python eval/run.py ../entry --trials 1
    uv run python -m kit artifacts ../entry
    git -C ../entry add artifacts
    git -C ../entry commit -m "Export development deliverables"
    uv run python -m kit check ../entry --cancel-test

The evaluation and check commands can incur charges. Inspect outputs for private data before committing. The final check must see the committed source and generated artifacts. Retain the original model and judge names for the writeup if a different model was used in development.

## Design

The WebSocket transport opens one session per task. The driver keeps the brief, groups tool calls with their responses and budgets encoded images separately from text. It can retain a recent crop when older turns are dropped. Project notes and probe results persist in memory within that task. Local app discovery searches a paginated catalog and retrieves exact schemas. The vision tool accepts task-side crops. The harness can run scripts in the task, with no shell execution on the model server.

For a substantial handoff, the driver asks the model to register paths and archive members. Before accepting a final response, an audit script reopens registered files in the task container, including new or modified files when a brief explicitly directs the answer to a relative output folder. Folder checks cover up to 128 files. The controller blocks missing or invalid files and requests repair up to three times. It can miss an ambiguous destination or an unregistered requirement. A negative engineering margin alone never blocks an honest failure report. Scalar comparisons convert known units into common dimensions, express slack in the threshold unit and reject incompatible units. A probe is a model-written shell command whose status and short transcript the harness records. The driver treats shell, write and app calls as possible changes and warns about older probes. It cannot infer whether a particular assertion is sufficient.

When budget permits, one fresh call to the same model sees the assignment, summary, stored evidence and audit. It can flag objections but cannot write files. The original conversation can repair the handoff. DATUM_REVIEW=0 removes the added registration reminder and second review, leaving the final disk checks active. DATUM_CALLS limits attempted requests including retries. The default is 160. Optional DATUM_MAX_TOTAL is a soft per-task ceiling on reported input plus output tokens checked between calls. Neither bounds judge charges.

File integrity, model judgments and self-written checks do not certify engineering correctness. Errors in source interpretation can survive every check. This project is for benchmark evaluation and is unsuitable for professional sign-off.

Reference: Han et al., [PLE: Physical-Engineering’s Last Exam](https://arxiv.org/abs/2610.30537), 2026.

## Numerical cross-checks

Datum leaves the original task text intact. It adds a bounded list of decimal unit conversions for recognized scalar mentions in the brief. When exactly two recognized quantities share a supported physical dimension, it also shows their numerical order and absolute difference. Matching dimensions alone do not establish a design constraint. The solver still has to identify which quantity governs. Units in drawings and app results need separate review. The parser is intentionally limited and can miss ambiguous expressions.

For local ablations, DATUM_EQUIVALENTS=0 disables both suggestions. DATUM_COMPARE=0 retains conversions without pair comparisons. DATUM_REQUIRE=0 leaves tool selection voluntary even on short file jobs. With the default settings, short text-file requests lacking domain triggers start with a reduced tool set and require an action on compatible endpoints. The controller avoids forced tools on Claude and backs off on rejection elsewhere.
