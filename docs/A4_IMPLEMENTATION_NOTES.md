# Assignment 4 — MVP v4.0 candidate

Origin: A3 final delivery 5a171373a4aad91da73ade063e16974a0e2d90c8, tested A3-Final v3.1 core. The update modifies agent.py and adds standalone files only; existing tools, dependencies and A3 evidence are unchanged.

## Technical scope
- Broaden recognized Chinese/English list and check phrases.
- Distinguish the phrase "simulation models" from simulation execution.
- Explicit operational negation; exclude specifically prohibited filenames.
- Fail closed for unrecognized intent: no LLM or arbitrary tool access; ask for clarification.
- Exact required-check allow-list at tool execution, plus defensive no-tool rejection.
- Keep two original tools, evidence-grounded finalization, bounded repair, task-local cache, and LangGraph graph structure.
- No MATLAB Runner, model-content parsing, Scenario switching, simulation, signal analysis, cross-task memory, or RAG.

## Evaluation
20 targeted prompt cases; deliberately designed from existing code review, not a blind holdout. Automatic rubric checks status, observed evidence count/matching, answer fragments and zero LLM/tools where required; manual review still needed. 24 deterministic checks include four mocked scope tests. Source-only tests do not run LangGraph or LLM. Full integration uses the same Podman runtime and real local LLM. Fixtures use copies of the user's legal model solely to check file presence. Warmups per block and variant excluded from measured rows; warmup failure aborts. Cases shuffled with fixed seed; A3/A4 paired with alternating first variant; repeat 2 gives 80 measured runs + 4 warmups. This does not completely eliminate server caching, thermal effects or model drift. No inference results are claimed before actual execution.

## Apply from Windows PowerShell
From a clean assignment4-final branch, first:
    git archive --format=zip --output=../a4-baseline-source.zip 5a171373a4aad91da73ade063e16974a0e2d90c8 agent.py tools.py
    Expand-Archive -LiteralPath ../a4-baseline-source.zip -DestinationPath ../a4-baseline-source
Then unzip the update bundle into the project root. Only agent.py overwrites a prior file.

    git status --short
    podman build --pull=never -f Containerfile.a4 -t simulink-experiment-agent:a4-v40 .
    podman run --rm -v "${PWD}/evaluation:/evaluation:ro" localhost/simulink-experiment-agent:a4-v40 python -u /evaluation/assignment4_planning_tests.py
    podman run --rm -v "${PWD}/evaluation:/evaluation:ro" localhost/simulink-experiment-agent:a4-v40 python -u /evaluation/planning_tests.py

After successful baseline and candidate standalone smoke, set current BaseUrl, then:
    $baseline = (Resolve-Path ../a4-baseline-source).Path
    $out = (New-Item -ItemType Directory -Force -Path evidence/assignment4/paired).FullName
    podman run --rm -e "LM_STUDIO_BASE_URL=$BaseUrl" -v "${baseline}:/baseline:ro" -v "${PWD}/models:/app/models:ro" -v "${PWD}/evaluation:/evaluation:ro" -v "${out}:/results" localhost/simulink-experiment-agent:a4-v40 python -u /evaluation/assignment4_benchmark.py --repeat 2

Preserve all logs, including FAIL and incomplete runs; .gitignore ignores *.log, so use a specific git add -f for new A4 log paths only after inspection. Do not commit the proprietary model or secrets.
