# Final release QA (development workspace)

- A4 PDFs: 8 and 15 A4 pages; all pages rendered and inspected, Chinese text extracted, clickable references confirmed.
- Original v4.1 runtime agent/tools, v4.2 client/runner/scripts, v4.3 entry and report engine byte-identical to their previously tested sources; see SOURCE_RECEIPT.
- A42: 17/17 synthetic tests, A43: 16/16 synthetic tests rerun from this source snapshot in Python. Logs in evidence development folders.
- A4 historical benchmark audit: all 80 records, 80 logs, 4 warmups, schedule and source hashes verified. Strict retrospective v4.1 regrade of the old data: A3 28/40 and A4 v4.0 40/40 unchanged (0 changed grades).
- Portable evidence audit passed for present files, expected missing raw/other artifacts explicitly listed; independent S06 and S07 CSV replay exact 8/8 each. S06 E2E 15/16 (raw MAT omitted; both logs verified), exact run linkage and 3/3 report SHA, 8 recomputed signal metric sets, 8 plots.
- New Containerfile.final was not executed in a fresh Podman build here; earlier actual Windows v4.3 image run is user-supplied evidence.
- No new MATLAB runs performed in this QA pass. v4.4 remains incomplete; raw MAT recovery failed.
- The PDF is rendered from the same HTML content via a separate layout renderer because Chromium was unavailable; minor pagination and styling may differ from HTML. Use README for copyable commands.

## Documentation revision
- Resolved the independent review’s repair-loop description, image tag mismatch and directory preconditions. No runtime source change; a4-v43 remains the actual tested baseline.
- Original S06 E2E archive added and independently re-audited. No new simulation, no MAT decode.
- Instructor confirmation of the Host Runner deployment boundary and GitHub publishing remain author tasks.
