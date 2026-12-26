# Datum

Datum is a [PLE](https://github.com/google-research/ple) engineering agent. Before it reports completion, it checks what the next person will actually open. An early routing attempt said it had finished while the original 536-byte Python file was still on disk. That failure is the reason for the file checks below.

![Plan reconstructed from the exported IFC, with the two search budgets compared](docs/site-plan.svg)

## Check the submitted files

[Open the design](artifacts/data-center-site-model/files/app/files/frontier__DCBim__p6_002/submission/model.ifc) · [Read the handoff](artifacts/data-center-site-model/final_message.md) · [Inspect the export manifest](artifacts/manifest.json)

From a checkout of the commit listed on Kaggle, run this with Python 3.12. It works offline without installing packages, Docker, a model or a key.

```sh
python verify_export.py
```

The script checks each file against its recorded Git blob digest, reads the service routes inside the IFC and measures them again. Expect seven structures, three feeds, 257.62 weighted metres in phase one and 272.21 at full build. A missing file, a changed byte or a disagreement with the reported route totals gives a nonzero exit code. This checks internal consistency. Only the separate PLE evaluator checks the site against its full brief.

**Development coverage** · 2 usable exports out of 29. The local replay gave the site 1.000 and the frame 0.7602. The mean is 0.060697. The site task scored 1.000 twice with the revised controller. Missing tasks count as zero. The official model in `submission.yaml` is Gemini 4 Neon. I have not run the sponsored endpoint. The public results below use local hardware and are separate from any competition score.

## Test the controller and service

The service uses Python 3.12. From the repository root, run the following in a temporary environment. Installing dependencies needs package access. The tests use the committed export, synthetic inputs and loopback connections. No inference key, competition data or Docker is needed for these checks.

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

The [exported IFC model](artifacts/data-center-site-model/files/app/files/frontier__DCBim__p6_002/submission/model.ifc) passed 17 of 17 requirements on the public site task. The official kit scored it 1.000. Two of 29 public tasks have usable exports. The mean with 27 missing tasks is (1 + 0.7602) / 29 = 0.060697. This is a local development result. No hidden score is available.

| Local run | Task | Configured model | Layouts | Score | Weighted length (m) |
| --- | --- | --- | ---: | ---: | ---: |
| Original controller | Overhead routing | Qwen3 1.7B | — | 0.000 | — |
| campus-one | Campus siting | Qwen3 1.7B | 1 | 1.000 | 311.6 |
| campus-a | Campus siting | Qwen3 1.7B | 8,192 | 1.000 | 272.2 |
| campus-alt | Campus siting | SmolLM2 360M | 8,192 | 1.000 | 272.2 |
| network-r3, submitted | Campus siting | Qwen3 1.7B | 8,192 | 1.000 | 272.2 |
| network-r5, repeat | Campus siting | Qwen3 1.7B | 8,192 | 1.000 | 272.2 |

The routing attempt ended with the starter script unchanged. It produced no usable artifact. In the new controller, `delivery.py` records the initial footprint of a single clearly identified deliverable. It compares the file at close and requests repair if the path is absent or unchanged. An ambiguous destination goes through the general tool and review loop. A separate transfer path handles narrow requests to copy a literal line or the single word returned by a named no-argument tool. A direct transfer succeeds only if the bytes read back match the requested text.

For a compatible phased campus brief, `campus.py` reads parcel geometry, program areas, setbacks, environmental buffers and equipment properties at runtime. It searches a south-entry spine with a cross aisle, checks noise and screening over both phases, and ranks layouts by penalties and weighted route length. It writes footprints, real storeys, property sets and network topology into the supplied STEP template. No layout coordinates come from a stored solution. Its topology and clause parser are deliberately narrow. It uses conservative bounding rectangles around exclusions and assumes two halls, two buffered exclusion polygons and a rectangular parcel. Other cases can fall back to the model. A feasible output does not establish optimality.

The [original controller](https://github.com/Chibuikem970/datum-ple-harness/tree/ef5e31b761a23f7b4d2307d9d9a27507ede6d109) wrote a feasible file and then waited for optional advice. None of the three campus runs received a usable response. The [revised solver](https://github.com/Chibuikem970/datum-ple-harness/tree/5314dd97f4ea7a6f69ac1f9754366522abe48a5d) parses the saved service graph, checks its identifiers, feed connections and energization phases, then recomputes both costs from the route vertices. The two repeats at 8,192 candidates took 6 s and 12 s compared with 190 s for campus-a. All three IFC files matched byte for byte. These are observations on a shared two-CPU machine, with different background load. Removing the 180 s review timeout explains most of the difference. The revised path makes no inference call for this input, so it cannot rank the models. The site grader is mechanical.

The submitted IFC and final message come from network-r3. The kit records the development configuration in the manifest. Subsequent changes added an independent furnace-report route, offline tests, reviewer tools and documentation, and restored the sponsored setting. The optional trajectory is omitted. The kit warns about the changed source and partial coverage.

## Construction sequencing

[Download the generated package](artifacts/frame-extension-method/files/filesystem/field_eng__constructability_4d__blind/output/submission.zip) · [Read the reported resource limits](artifacts/frame-extension-method/final_message.md)

![Schedule by construction zone and crane usage by day](docs/frame-calendar.svg)

Across 14 zones, the three levels share a crane. The bars show when each zone is occupied. The busiest shift falls on day 179, when scheduled lifts use 9.735 of 10 hours. The last activity ends on day 194. The picture comes from the same ZIP as the verifier reads.

To regenerate the figure, pass the exported ZIP to `python tests/calendar_plot.py /path/to/submission.zip > calendar.svg`.

The exported package was produced by frame26c at 08d6806 with Qwen3 1.7B configured. The schedule and file verification ran without inference. The first run earned 0.3355. It counted nominal plank strength without the weight of the boards and left excessive clear gaps. The register also omitted two mandatory requirements. I changed the calculation to deduct board weight, fill the width with whole boards, check clearances and place ties on allowable horizontal members. I also made the activity list and revision precedence explicit and compared 500 candidate orders. With those changes together, the new package scored 0.7390. That run still failed the tie elevation check on two of 31 evaluated lifts. The spacing between successive ties and the allowed projection above the top tie are different limits. Applying them separately raised the score to 0.7602. Every reported constraint family passed across the 31 evaluated lifts. The cost objective still leaves room for improvement.

The host has two CPUs. For this local run and replay, I used the kit’s `--tasks-dir` option with both CPU allocations in the frame task reduced from four to two. The project and grader files are unchanged. Use the original allocation where available. To reproduce the task run, substitute `frame-extension-method` in the local evaluation command below. For the saved outputs, run `uv run python eval/run.py --artifacts ../entry --trials 1` from the kit. No judge model is needed for either of these two exports.

The offline verification script reads the six files in the exported ZIP, checks activity dependencies and occupancy, and recalculates peak crane and crew demand. It does not evaluate the scaffold design.

A pour can fit the crane shift and still leave too little shoring for tomorrow. The scheduling routine in [sequence.py](sequence.py) reads issued activity, mix, equipment and geometry schedules. It searches different orders of work for a crew and resource calendar that preserves the required dependencies. It charges the shoring stock for both the formwork period and the remaining support during curing. It also tracks scaffold face length, laydown and access to stair cores. A missing input or an unsuccessful search returns control to the general tool loop.

The fastest final completion and the lowest sum of finish dates need not coincide. The procedure charges four cost units per day for each lift until that lift finishes. The search therefore minimizes the sum first, using project completion as the tie-breaker. I varied only the number of candidate orders with seed 37. The following numbers are local calculations on the issued frame schedules. They exclude equipment costs.

| Orders tried | Last finish, day | Sum of finish days | Time cost, units | Peak crane hours per day |
| ---: | ---: | ---: | ---: | ---: |
| 1 | 204 | 4,385 | 17,540 | 8.835 |
| 8 | 200 | 4,220 | 16,880 | 9.950 |
| 25 | 198 | 4,210 | 16,840 | 9.240 |
| 100 | 201 | 4,177 | 16,708 | 9.490 |
| **500 (default)** | **194** | **4,073** | **16,292** | **9.735** |

At 25 orders the schedule covers 294 activities across 42 lifts. At that search budget, the tightest continuous resource was shoring, with just 10.8 ft² left out of 3,600 ft² on the busiest day. The 100-order schedule illustrates the tradeoff. It ends three days later but reduces aggregate time cost by 132 units. At 500 orders all 294 activities end by day 194. The time cost drops another 548 units from the 25-order case. Peak shoring rises to 3,595.875 ft², leaving 4.125 ft² of slack. Each comparison starts a new search and leaves the issued package alone.

To reproduce the table, pass the path to your authorized copy of the frame project under the task's `environment/filesystem/` directory. No grader, credentials or model calls are used by the comparison.

    python tests/calendar_search.py /path/to/frame-project --orders 1 8 25 100 500

The structural design assumptions and catalogue mappings are specific to supported project formats. Independent professional review is required. The search cannot certify safety or optimality.

## What the two local models got wrong

Given a short excerpt from each of the 29 public instructions, each model chose the outer deliverable type from ZIP, Python, IFC and other. I scored the raw choice and then used the same response with an override whenever the full instruction supplied one explicit destination. The override applied to 15 briefs. I took reference labels from the public deliverables list after inference.

| Model | Raw | With path check | Prompt / generated tokens | Elapsed |
| --- | ---: | ---: | ---: | ---: |
| Qwen3 1.7B | 23/29 | 28/29 | 3,533 / 116 | 176.7 s |
| SmolLM2 360M | 12/29 | 15/29 | 4,228 / 144 | 72.0 s |

Both models chose ZIP for two briefs that actually asked for Python. The explicit path fixed those mistakes. For open-ended briefs the rule often abstains. Qwen3 still guessed ZIP on a permission-to-operate memo. This diagnostic tests one decision using 58 model calls. It cannot establish engineering accuracy, a full-task comparison, or the causal effect of the parser alone because the parser sees more of each brief.

To repeat with Ollama serving both named models on localhost and an authorized dataset login, run from the kit directory. The output file must be new. The test uses seed 17, temperature zero, a 10-token generation cap and a fixed set of choices. It disables thinking on Qwen3. This script is independent of the submission service.

    uv run python ../entry/tests/contracts.py . /tmp/datum-choices.jsonl --revision a10b6d1b56534e2b029615b9df903e13d0a20ad7

## A document the reviewer can challenge

The [thermal workflow](thermal.py) operates on a narrow family of paired time histories, certification records and QA procedures. It interpolates the maximum and the mean separately and computes the mean at the instant the maximum governs. It checks the record identifiers, wall proportions and dimensions, reads the uncertainty terms and writes a Word memo inside the task container. It reopens the saved document before completing the task. Unrecognized inputs go to the general controller. The section-image check compares line spacing only. It cannot establish material assignments or certify a model.

On one public validation brief, the harness generated a three-page memo. The first point crossed at 131 min, compared with the certified 118 min. The signed error of +13 min exceeded the 11.8 min tolerance and the combined uncertainty of ±9 min. The local Qwen3 1.7B judge did not record a reward before the grading retry was interrupted. The memo is unscored and excluded from the submitted artifacts.

## Repeat the local experiment

Use the PLE kit revision in the execution section, a Docker host, and an authorized Hugging Face login for the dataset. The recorded dataset revision was `a10b6d1b56534e2b029615b9df903e13d0a20ad7`. The evaluator resolves the dataset head at runtime. Changed data can change results.

In a disposable copy, set `model_api` to `openai-compatible/qwen3:1.7b` or `openai-compatible/smollm2:360m`, use `model_base_url: https://llm.example.org/v1` as the local override placeholder, and set `DATUM_LAYOUTS` in the YAML env mapping to the quoted value `"1"` or `"8192"`. The default is 8,192. Use Ollama on a Docker-reachable host. From the kit directory, with a local copy at `../entry`, run

    MODEL_API_KEY=ollama uv run python eval/run.py ../entry --tasks data-center-site-model --trials 1 --attempts 1 --model-base-url http://127.0.0.1:11434/v1
    uv run python -m kit artifacts ../entry

Use a fresh output directory for each run. Compare the exported files and the grader's `metrics.json` in the run directory. Under the two-CPU development limit, running one evaluation at a time is preferable. The submitted runtime does not depend on Ollama.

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

Software is licensed under Apache 2.0. See NOTICE for the upstream transport and documentation terms.

Han et al., [PLE: Physical-Engineering’s Last Exam](https://arxiv.org/abs/2610.30537), 2026.

## Numerical cross-checks

Datum leaves the original task text intact. It adds a bounded list of decimal unit conversions for recognized scalar mentions in the brief. When exactly two recognized quantities share a supported physical dimension, it also shows their numerical order and absolute difference. Matching dimensions alone do not establish a design constraint. The solver still has to identify which quantity governs. Units in drawings and app results need separate review. The parser is intentionally limited and can miss ambiguous expressions.

For local ablations, DATUM_EQUIVALENTS=0 disables both suggestions. DATUM_COMPARE=0 retains conversions without pair comparisons. DATUM_REQUIRE=0 leaves tool selection voluntary even on short file jobs. With the default settings, short text-file requests lacking domain triggers start with a reduced tool set and require an action on compatible endpoints. The controller avoids forced tools on Claude and backs off on rejection elsewhere.
