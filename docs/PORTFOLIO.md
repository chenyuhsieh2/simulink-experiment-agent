# Project case study | Reliable tool-calling agents

**MATLAB/Simulink Intelligent Experiment Agent — model-discovery MVP**  
Python · LangGraph · Gemma 4 E4B · LM Studio · Podman · Evaluation

## Problem
A language model may stop before all required tool evidence is collected, repeat tool calls, or answer beyond the user's requested scope. The prototype focuses on reliable, read-only discovery of Simulink model files, as a foundation for future research-experiment automation.

## Engineering approach
- Separate task completion from whether the LLM happens to emit another tool call. Track required checks, observations, pending work and explicit terminal states.
- Repair missing evidence within fixed budgets; cache completed queries within a task; finalize from tool observations. This is rule-based verification, not LLM self-reflection or persistent memory.
- Align the two filesystem tools: reject symlink lookups, exclude symlink entries from listings, distinguish invalid directories from empty ones.
- Compare four configurations to separate tool fixes (A→B) from agent workflow changes (B→C→D); report regression failures as well as successful runs.

## Results (recorded Dec 5, 2026)
| Metric | Baseline A | Tool fix B | v3.0 C | v3.1 D |
|---|---:|---:|---:|---:|
| Original-set task pass | 36/42 | 42/42 | 42/42 | 42/42 |
| Mean end-to-end latency (s) | 9.998 | 9.899 | 5.286 | 4.648 |
| LLM decisions | 87 | 87 | 48 | 45 |
| Challenge-set task pass | — | 36/36 | 21/36 | 36/36 |
| Challenge-set mean latency (s) | — | 6.861 | 5.222 | 3.324 |

The original-set mean latency fell 53.5% (A→D); the observed gain over B is efficiency, not improved accuracy. D passed 78/78 recorded integration runs across two known datasets; the challenge set informed D's fixes and is not an unseen benchmark. A/C/D mock mechanism tests scored 2/8, 8/8, 8/8; D rule tests scored 7/7. In total: 276 integration runs + 31 mechanism/rule checks, not 307 independent prompts.

## Evidence and reproducibility
- [Recorded experiment summary](../evidence/assignment3/final_experiment_summary.csv) and [review records](../evidence/assignment3/final_answer_review.csv)
- [E11 real Gemma repair trace (v3.0)](../evidence/assignment3/after/E11_Enhanced_Agent_Task_Verification.png): a missing second check was repaired in one loop; 2 LLM calls, 2 tool attempts, 1 repair.
- [Offline latency statistics](a3_latency_statistics.csv) and [audit output](a3_evidence_audit.txt)
- `python evaluation/audit_evidence.py` reconciles the archived records, without a live LLM.
- `python evaluation/tool_smoke_tests.py` uses disposable dummy files only; no SLX parsing or MATLAB execution.
- [Build and reproduce](../README.md#a3-build). Tested code checkpoint: `0b993f2` / `a3-final-v31`; evidence delivery: `0b55dbe`.

## Scope and lessons
The project does not execute MATLAB/Simulink, switch scenarios, parse model internals or calculate signal metrics yet. The planner covers bounded patterns rather than arbitrary language. The original answer review was ChatGPT-assisted, not independently blinded; execution order, cache and warm-up effects were not fully controlled. No new integration experiment or human rating is implied by this documentation revision. The next milestone is a teacher-approved MATLAB Runner deployment with scenario validation and real signal evidence.

AI-assisted development: ChatGPT supported implementation, evaluation design, debugging, answer review and documentation. The student performed the recorded local runs and retained Git/evidence records; this revision adds offline auditing and documentation with ChatGPT assistance.
