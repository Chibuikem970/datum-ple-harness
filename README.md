# Datum

An engineering task harness for [PLE](https://github.com/google-research/ple). The default is one Google-sponsored Gemini 4 Neon endpoint. Software is licensed under Apache 2.0. See NOTICE for the upstream transport and documentation terms.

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

The WebSocket transport opens one session per task. The driver keeps the job brief and complete tool exchanges, dropping old turns together when compressing context. Project notes and probe results persist in memory within that task. Local app discovery searches a paginated catalog and retrieves exact schemas. The vision tool accepts task-side crops. The harness can run scripts in the task, with no shell execution on the model server.

For a substantial handoff, the driver asks the model to register paths and archive members. An audit script reopens registered paths in the task container. Scalar comparisons convert known units into common dimensions, express slack in the threshold unit and reject incompatible units. A probe is a model-written shell command whose status and short transcript the harness records. The driver treats shell, write and app calls as possible changes and warns about older probes. It cannot infer whether a particular assertion is sufficient.

When budget permits, one fresh call to the same model sees the assignment, summary, stored evidence and audit. It can flag objections but cannot write files. The original conversation can repair the handoff. DATUM_REVIEW=0 removes the added registration reminder and second review, leaving voluntary checks available. DATUM_CALLS limits attempted requests including retries. The default is 160. Optional DATUM_MAX_TOTAL is a soft per-task ceiling on reported input plus output tokens checked between calls. Neither bounds judge charges.

File integrity, model judgments and self-written checks do not certify engineering correctness. Errors in source interpretation can survive every check. This project is for benchmark evaluation and is unsuitable for professional sign-off.

Reference: Han et al., [PLE: Physical-Engineering’s Last Exam](https://arxiv.org/abs/2610.30537), 2026.

## Numerical cross-checks

Datum leaves the original task text intact. It adds a bounded list of decimal unit conversions for recognized scalar mentions in the brief. When exactly two recognized quantities share a supported physical dimension, it also shows their numerical order and absolute difference. Matching dimensions alone do not establish a design constraint. The solver still has to identify which quantity governs. Units in drawings and app results need separate review. The parser is intentionally limited and can miss ambiguous expressions.

For local ablations, DATUM_EQUIVALENTS=0 disables both suggestions. DATUM_COMPARE=0 retains conversions without pair comparisons. DATUM_REQUIRE=0 leaves tool selection voluntary even on short file jobs. With the default settings, short text-file requests lacking domain triggers start with a reduced tool set and require an action on compatible endpoints. The controller avoids forced tools on Claude and backs off on rejection elsewhere.
