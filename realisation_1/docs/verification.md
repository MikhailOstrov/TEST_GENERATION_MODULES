# Verification Runbook

Use this as the final gate before treating the MVP pipeline as ready.

## 1. Environment

Install Python 3.10+ and project dependencies:

```powershell
cd C:\Users\Asus\Desktop\new_work\realisation_1
python -m venv .venv
.\.venv\Scripts\activate
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

Copy environment variables:

```powershell
Copy-Item ..\.env.example ..\.env
```

Fill `OPENROUTER_API_KEY` in the project root `.env` before real API runs.

## 2. Static Python Gate

```powershell
python -m compileall -q src
python -m unittest discover -s tests
```

Both commands must pass before any API run.

## 3. Local Dry Run

Dry run should not call OpenRouter. It verifies image IO, preprocessing, mirror,
empty/fallback proposal handling, mask creation, composite, validation metrics,
stage folders, manifest, logs, and summary.

```powershell
python -m src.cli reverse-side `
  --domain door_handle `
  --input ..\test_work\photos\input_0.png `
  --dry-run
```

Expected run tree:

```text
runs/<number>/
  manifest.json
  run.log
  events.jsonl
  summary.json
  00_input/
  01_preprocess/
  02_transform_mirror/
  03_analysis_region_proposer/
  04_proposal_sanitizer/
  05_proposal_refiner/
  06_mask_builder/
  07_repair_strategy/
  08_composite/
  09_validation/
  10_final/
```

If no valid repair region exists in dry run, `10_final/rejected.png` is expected.

## 4. Real OpenRouter Run

After `.env` has a key:

```powershell
python -m src.cli reverse-side `
  --domain door_handle `
  --input ..\test_work\photos\input_0.png
```

Inspect:

- `03_analysis_region_proposer/proposals.json`
- `03_analysis_region_proposer/overlay.png`
- `04_proposal_sanitizer/accepted_proposals.json`
- `04_proposal_sanitizer/rejected_proposals.json`
- `05_proposal_refiner/refinements.json`
- `06_mask_builder/mask_overlay.png`
- `07_repair_strategy/crop_mirrored_baseline.png`
- `07_repair_strategy/crop_mask_overlay.png`
- `07_repair_strategy/reference_crop_original_side.png`
- `07_repair_strategy/bad_baseline_patch_flip.png`
- `07_repair_strategy/debug_sheet.png`
- `07_repair_strategy/candidate_*.raw_response.json`
- `07_repair_strategy/candidate_*.composite_mask.png`
- `07_repair_strategy/candidate_*.composite_mask_overlay.png`
- `08_composite/final_candidate_*.png`
- `09_validation/validation.json`
- `10_final/final.png` or `10_final/rejected.png`

## 5. Batch Run

Run all provided inputs before judging the flow:

```powershell
python -m src.cli reverse-side-batch `
  --domain door_handle `
  --inputs ..\test_work\photos\input_0.png ..\test_work\photos\input_1.png ..\test_work\photos\input_2.png ..\test_work\photos\input_3.png
```

The batch command writes individual numbered runs and one summary:

```text
runs/<number>/
runs/batch_<timestamp>/summary.json
```

## 6. Acceptance Criteria

- `compileall` passes.
- Unit tests pass.
- Dry run creates all stage directories and writes rejected output when no real
  proposal exists.
- Batch dry run creates individual numbered runs and one batch summary.
- Real run saves raw OpenRouter responses and parsed artifacts.
- Proposal sanitizer rejects unsafe regions, including text/logo edits by
  default.
- Proposal parser handles normalized, 0..10, 0..100, and 0..1000 VLM bbox
  formats.
- Proposal parser replaces full-span VLM bboxes with polygon-derived bboxes
  when a tighter polygon is available.
- Polygon masks are used when the VLM returns a latch polygon.
- Default repair strategy is `hybrid_latch_edit`, which generates crop-local
  image-edit candidates for the latch only.
- Patch-flip output is saved only as a bad baseline artifact and is not part of
  production candidate selection.
- Every generated candidate has `composite_mask_path`.
- Composite and validation use the same candidate-specific mask when present.
- Mask is clipped to object alpha to avoid editing transparent/background pixels.
- Masked composite keeps non-mask pixels from mirrored baseline.
- Validation includes pixel metrics outside mask, local latch quality checks,
  and VLM checklist.
- `final.png` is written only when selected candidate passes validation;
  otherwise `rejected.png` is written.
- The project root `.env` is ignored; `.env.example` contains only non-secret defaults.

## 7. Latest Verified Run

Static and local dry-run gates after the hybrid refactor:

- `python -m compileall -q src`: passed.
- `python -m unittest discover -s tests`: passed, 24 tests.
- Single dry run: `runs/13`, rejected as expected because dry-run VLM returns no
  proposals.
- Batch dry run: `runs/14` through `runs/17`, summary at
  `runs/batch_20260617_133705/summary.json`.

Focused real OpenRouter checks:

- `runs/18`: first `hybrid_latch_edit` focused run on `input_0` with
  `--candidates 1`; rejected. Mask, crop, reference, candidate-specific
  composite, outside-mask metrics, and local quality worked, but VLM validation
  judged the latch still physically wrong.
- `runs/19`: repeated after removing raw VLM "flip horizontally" instruction
  from the image-edit prompt; rejected for the same core reason. The debug sheet
  confirms the model changes the masked crop but does not reliably synthesize
  the correct opposite-side latch geometry.
- `runs/21`: repeated with `output_0.png` as an explicit shape-reference crop
  plus an edge guide. The model changed the latch more strongly and VLM marked
  `not_plain_mirrored_latch: true`, but the result was still rejected because
  the generated latch became blocky/physically implausible instead of matching
  the correct latch shape.

Full real batch was not run to avoid spending the larger default budget after
the focused run already showed model-quality failure. With `candidates: 3`,
expected logical calls for `input_0..3` remain `16 VLM + 12 image-edit` plus
retry attempts.
