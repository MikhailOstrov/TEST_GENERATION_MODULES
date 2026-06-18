# Refactor Plan 3: prove hybrid latch generation quality

## Implementation Status

Implemented in this branch:

- `repair.strategy: hybrid_latch_edit` is now the default.
- `HybridLatchEditStage` creates crop-local image-edit candidates.
- Patch-flip output is saved only as `bad_baseline_patch_flip.*`.
- Generated candidates carry `composite_mask_path` and
  `composite_mask_overlay_path`.
- `CompositeStage` and `ValidationStage` honor candidate-specific masks.
- VLM JSON parsing accepts a single-object JSON array.
- Local latch quality checks are part of validation.
- `reverse-side-batch` writes `runs/batch_<timestamp>/summary.json`.
- Unit tests cover candidate-specific masks, VLM array parsing, local quality,
  and the hybrid stage artifact contract.

Focused real checks on `input_0` were run:

- `runs/18`: rejected. Pipeline plumbing worked, but VLM validation judged the
  latch still physically wrong.
- `runs/19`: rejected after removing the raw VLM "flip horizontally"
  instruction from the prompt. The debug sheet still shows the model changes
  the crop without reliably synthesizing the correct opposite-side latch
  geometry.
- `runs/21`: rejected after adding `output_0.png` as a shape-only reference crop
  and edge guide. The model no longer produced a plain mirrored latch, but the
  generated geometry became blocky and still physically wrong.

Visual acceptance is therefore still blocked by model/shape-control quality,
not by the current composite/mask plumbing. Full real batch was not run because
the focused run already hit the stop condition for this model path.

## Purpose

This plan is for the next implementation agent/model.

The goal is not to make the architecture prettier. The goal is to remove
everything that obscures the main hypothesis:

```text
mirror the whole product
-> crop the latch area
-> ask an image model to generate a physically correct latch
-> insert only the latch pixels back into the mirrored baseline
-> validate on input_0, input_1, input_2, input_3
```

If this focused path cannot produce a usable latch, then the current
image-edit model path is not strong enough and more refactoring will not save
the result. In that case stop and report that the next direction must be a
different model, a reference-library workflow, manual CAD/3D, or a stronger
control/edit stack.

## Current Repository Facts

Project root:

```text
C:\Users\Asus\Desktop\new_work\realisation_1
```

Current important files:

```text
src/tasks/reverse_side.py
src/core/config.py
src/core/schemas.py
src/image_ops/crops.py
src/image_ops/composite.py
src/image_ops/metrics.py
src/providers/image_editor.py
src/providers/openrouter_client.py
src/analysis/validator.py
src/domains/door_handle.py
configs/default.yaml
docs/verification.md
```

Acceptance inputs:

```text
..\test_work\photos\input_0.png
..\test_work\photos\input_1.png
..\test_work\photos\input_2.png
..\test_work\photos\input_3.png
```

Before this refactor, the default config was wrong for this experiment:

```yaml
repair:
  strategy: parametric_latch
```

`docs/verification.md` already records that `runs/12` was rejected because the
procedural latch looked hollow/square/non-functional. Therefore
`parametric_latch` must not remain the default final strategy.

## Core Diagnosis

The current code has two major sources of noise:

1. `ParametricRepairStage` tries to render the final latch procedurally. That
   is the wrong default for this experiment. It does not currently produce
   photorealistic or mechanically convincing latch geometry.

2. `CompositeStage` always uses the global `context.data["mask_path"]`.
   Candidate-specific masks are not honored. This makes it hard to prove that
   each candidate was inserted through exactly the intended mask.

There is also a production-candidate distraction:

- `ImageEditStage._run_crop_local_edit()` creates a deterministic
  `candidate_00` by flipping the masked patch. This is useful as a bad
  baseline artifact, but it must not compete with generated candidates in the
  selected production set.

## Desired Flow

The refactor should create one clean default path:

```text
00_input
01_preprocess
02_transform_mirror
03_analysis_region_proposer
04_proposal_sanitizer
05_proposal_refiner
06_mask_builder
07_hybrid_latch_edit
08_composite
09_validation
10_final
```

Stage `07_hybrid_latch_edit` may still use the existing stage name
`07_repair_strategy` to avoid changing artifact layout too much. The metadata
must say `repair_strategy: hybrid_latch_edit`.

## Behavior Contract

The implementation must preserve these rules:

- The mirrored image from `02_transform_mirror/image.png` is authoritative.
- The image model may only help with the latch crop.
- Even if the model changes the crop border, plate, background, or lock body,
  only pixels inside the selected latch mask may be inserted into the final
  full image.
- Every generated candidate must have an explicit `composite_mask_path`.
- `CompositeStage` must use the candidate's own mask when present.
- `ValidationStage` must validate with the same candidate mask used for
  composite.
- `final.png` is allowed only if the selected candidate passes validation.
- `input_0` alone is not enough. The final check must run on all four inputs.

## Non-Goals

Do not spend this refactor on:

- improving the current procedural parametric latch renderer;
- building a large geometry framework;
- full-image generation of the whole handle;
- solving every possible door-handle type;
- making architecture perfect before proving model quality;
- accepting a result because VLM says `passed=true` while visual artifacts show
  a bad latch.

## Config Changes

Change `configs/default.yaml` to make the experiment explicit:

```yaml
candidates: 3

repair:
  strategy: hybrid_latch_edit
  min_geometry_confidence: 0.45  # keep only if still used elsewhere

edit:
  mode: crop_local
  crop_padding_px: 96
  use_original_reference_crop: true

validation:
  max_outside_mask_mean_abs_diff: 1.0
  max_outside_mask_changed_ratio: 0.002
```

Add config fields only if they are actually used. Recommended minimal additions:

```python
@dataclass(frozen=True)
class RepairConfig:
    strategy: str
    min_geometry_confidence: float
    save_bad_baseline_candidate: bool = True

@dataclass(frozen=True)
class EditConfig:
    mode: str
    crop_padding_px: int
    use_original_reference_crop: bool
    prompt_variant_count: int = 1
```

Do not add a complex config tree until the first run proves this path has
promise.

## API Budget

This is a focused proving experiment, not the final cost-optimized production
path.

With:

```yaml
candidates: 3
repair:
  strategy: hybrid_latch_edit
```

Expected logical calls for one input:

```text
1 VLM region proposal
3 image-edit calls
3 VLM validation calls
= 4 VLM calls + 3 image-edit calls
```

Expected logical calls for `input_0..3`:

```text
16 VLM calls + 12 image-edit calls
```

`openrouter.max_retries` can increase physical HTTP attempts when provider
responses are retryable. This is acceptable for the experiment, but if the model
quality is proven, the next step should reduce cost by lowering candidates,
using local quality prefilters, or validating only shortlisted candidates.

## Candidate Contract

Use the existing `Candidate` dataclass at first. Do not over-abstract before
the experiment works.

Put these fields in `Candidate.metadata`:

```json
{
  "repair_strategy": "hybrid_latch_edit",
  "edit_mode": "crop_local",
  "crop_region": {"box": [x1, y1, x2, y2], "size": [w, h], "source_size": [W, H]},
  "generated_crop_path": "...",
  "composite_mask_path": "...",
  "composite_mask_overlay_path": "...",
  "prompt_variant": "strict_latch_repair",
  "model": "...",
  "candidate_index": 0
}
```

Only introduce a dedicated `RepairCandidate` dataclass after this minimal
metadata contract gets annoying.

## Stage 0: Make VLM JSON Parsing Robust

Current issue:

Some VLM responses return a JSON array with one object:

```json
[
  {
    "passed": false,
    "checklist": {},
    "notes": "..."
  }
]
```

The current parser expects an object and can collapse this to `{}`, losing the
validation checklist and notes.

Required behavior:

- if the response is a JSON object, keep existing behavior;
- if the response is a JSON array and the first item is an object, use the first
  object;
- support fenced JSON the same way as before;
- add a unit test for array validation payloads.

This should happen before the hybrid experiment so rejected runs preserve useful
failure evidence.

## Stage 1: Disable the Wrong Default

Change pipeline selection in `build_reverse_side_pipeline()`:

```text
parametric_latch      -> legacy/debug only
image_edit            -> legacy comparison path
hybrid_latch_edit     -> new default path
```

Do not delete `ParametricRepairStage` yet. It is useful as historical context
and maybe for control/debug later, but it must not run by default.

Verification:

```powershell
.\.venv\Scripts\python.exe -m compileall -q src
.\.venv\Scripts\python.exe -m unittest discover -s tests
```

## Stage 2: Implement Candidate-Specific Composite Masks

Current problem:

```python
# src/tasks/reverse_side.py
mask = load_image(context.data["mask_path"], mode="L")
...
result = compositor.composite(baseline, edited, mask)
```

This uses one global mask for every candidate.

Required behavior:

```python
mask_path = candidate.metadata.get("composite_mask_path") or context.data["mask_path"]
mask = load_image(Path(mask_path), mode="L")
```

Save the selected mask path and mask bbox in composite metadata.

Also update `ValidationStage` so that each candidate is validated with the same
mask used in `CompositeStage`. If a candidate has
`composite_mask_overlay_path`, pass that overlay to VLM validation instead of
the global `context.data["mask_overlay_path"]`.

Tests to add:

- `CompositeStage` uses candidate-specific mask when present.
- Validation uses candidate-specific mask when present.
- If candidate metadata has no mask, fallback to global `context.data["mask_path"]`
  preserves old behavior.

## Stage 3: Create HybridLatchEditStage

Start from the useful parts of `ImageEditStage._run_crop_local_edit()`, but
remove production use of the patch-flip candidate.

Recommended shape:

```python
@dataclass(frozen=True)
class HybridLatchEditStage:
    editor: ImageEditor
    name: str = STAGE_REPAIR

    def run(self, context: PipelineContext) -> None:
        ...
```

Inputs:

- `baseline_image_path` from mirrored stage.
- `mask_path` from mask builder.
- `region_proposals`.
- `preprocessed_image_path` for original-side reference crop.

Steps:

1. Load mirrored baseline and full mask.
2. Compute `mask_bbox`.
3. Build square crop with `square_crop_around(mask_bbox, baseline.size, padding=config.edit.crop_padding_px)`.
4. Save mirrored crop.
5. Save crop mask.
6. Save crop mask overlay.
7. Save original-side reference crop using `mirrored_horizontal_box()`.
8. Build a strict prompt.
9. Call `ImageEditor.edit_masked()` with `candidates=config.candidates`.
10. For each generated image:
    - save generated crop;
    - paste generated crop into the full baseline with crop mask;
    - save full precomposite candidate;
    - save full-size composite mask;
    - save candidate mask overlay;
    - save raw response;
    - append `Candidate` with metadata paths.
11. Optionally save the deterministic patch-flip result as
    `bad_baseline_patch_flip.png`, but do not append it to `edit_candidates`.

Suggested artifact names:

```text
07_repair_strategy/
  crop_mirrored.png
  crop_mirrored.metadata.json
  crop_mask.png
  crop_mask.metadata.json
  crop_mask_overlay.png
  crop_original_reference.png
  crop_original_reference.metadata.json
  prompt.txt
  request.json

  bad_baseline_patch_flip.crop.png
  bad_baseline_patch_flip.full.png

  candidate_00.crop_generated.png
  candidate_00.full_precomposite.png
  candidate_00.composite_mask.png
  candidate_00.composite_mask_overlay.png
  candidate_00.raw_response.json
  candidate_00.metadata.json

  candidate_01...
  debug_sheet.png
```

## Prompt Requirements

The prompt must be direct and constrained. It should say:

- This is a local crop from a mirrored product photo.
- Edit only the masked latch tongue.
- Preserve crop borders, plate, lock body, hole, background, shadows, material,
  scale, and alignment.
- The latch must be a real solid satin/brushed metal latch tongue.
- It must protrude from the existing faceplate slot/root.
- The bevel/curved strike face must be correct for the reversed side.
- It must not become a white plastic block, hollow frame, pasted flat blob, or
  decorative shape.
- Do not redraw the surrounding door hardware.

Prompt draft:

```text
You are editing a local crop from a mirrored product photo of a door lock
mechanism.

Edit only the masked latch tongue area. Keep every unmasked pixel visually
unchanged: the faceplate, lock body, slot opening, screws, crop border,
background, shadows, brushed metal material, scale, and alignment.

The current masked latch is wrong because it was mirrored. Replace it with a
physically correct latch tongue for this reversed side. The new latch must be a
solid satin/brushed metal part emerging from the same faceplate slot/root, with
real thickness, soft contact shadow, correct bevel/curved strike face
orientation, and material matching the original hardware.

Do not create a white plastic block. Do not create a hollow rectangular frame.
Do not paste the old mirrored latch. Do not change the faceplate, body, holes,
background, crop, or any unmasked details.
```

If there are prompt variants, keep them few and explicit:

- `strict_latch_repair`
- `material_and_shadow_focus`
- `mechanical_shape_focus`

Do not create a large prompt search system before seeing results.

## Stage 4: Debug Sheet

Create a simple debug sheet function. It can live in `image_ops/debug.py` or
inside the stage for the first implementation.

For each run, save one `debug_sheet.png` showing:

```text
mirrored crop
crop mask overlay
original-side reference crop
candidate_00 generated crop
candidate_00 final crop after insertion
candidate_00 diff/outside-mask visualization
candidate_01 ...
```

This is mandatory. The next agent must be able to inspect one image and know
whether failure came from:

- bad mask;
- bad crop;
- bad model generation;
- bad insertion;
- bad validation.

## Stage 5: Validation Changes

Keep current outside-mask metric, but use candidate-specific masks.

Add a small local quality check module, for example:

```text
src/analysis/latch_quality.py
```

First version should be conservative and focused on obvious failures:

- Candidate is not identical to baseline inside the mask.
- Candidate did not change too much outside the candidate mask.
- Mask area ratio is plausible.
- In-mask pixels are not almost pure white.
- In-mask region is not almost flat single-color.
- Generated crop did not change crop dimensions unexpectedly.

Then VLM validation should review:

- mirrored baseline;
- candidate mask overlay;
- full final image;
- preferably final crop/debug sheet when available.

Final pass formula:

```text
passed = outside_mask_passed and local_quality_passed and vlm_passed
```

For the first experiment, local quality may produce warnings, but obvious
failures should be hard failures:

- no visible change inside mask;
- pure white blob;
- candidate changed outside mask;
- model returned no image.

## Stage 6: Batch Runner for input_0..3

Add one simple way to run all inputs.

Preferred:

```powershell
.\.venv\Scripts\python.exe -m src.cli reverse-side-batch `
  --domain door_handle `
  --inputs ..\test_work\photos\input_0.png ..\test_work\photos\input_1.png ..\test_work\photos\input_2.png ..\test_work\photos\input_3.png
```

Simpler acceptable alternative:

```powershell
.\.venv\Scripts\python.exe -m src.cli reverse-side --domain door_handle --input ..\test_work\photos\input_0.png
.\.venv\Scripts\python.exe -m src.cli reverse-side --domain door_handle --input ..\test_work\photos\input_1.png
.\.venv\Scripts\python.exe -m src.cli reverse-side --domain door_handle --input ..\test_work\photos\input_2.png
.\.venv\Scripts\python.exe -m src.cli reverse-side --domain door_handle --input ..\test_work\photos\input_3.png
```

But the final implementation must save a summary table, for example:

```text
runs/batch_<timestamp>/summary.json
```

Fields:

```json
{
  "inputs": [
    {
      "input": "...input_0.png",
      "run_dir": "...runs/13",
      "selected_candidate_id": "candidate_01",
      "selected_candidate_passed": true,
      "final_image": ".../10_final/final.png",
      "rejected_image": null,
      "notes": "..."
    }
  ]
}
```

## Stage 7: Clean Up Only After the Experiment

Do not start by deleting large chunks. First make the experiment run.

After at least one successful or clearly failed batch run:

Remove or demote:

- production use of `ParametricRepairStage`;
- production use of patch-flip candidate;
- docs that claim `parametric_latch` is the default ready path;
- acceptance criteria that only mention input_0;
- any path that writes `final.png` without candidate-specific mask validation.

Keep:

- region proposal/parser/sanitizer/refiner if they provide useful masks;
- artifact manager;
- mirror/preprocess;
- image editor provider;
- outside-mask metric;
- old parametric code as legacy/debug only until review decides deletion is safe.

## Verification Ladder

After each meaningful implementation slice:

```powershell
cd C:\Users\Asus\Desktop\new_work\realisation_1
.\.venv\Scripts\python.exe -m compileall -q src
.\.venv\Scripts\python.exe -m unittest discover -s tests
```

Dry run:

```powershell
.\.venv\Scripts\python.exe -m src.cli reverse-side `
  --domain door_handle `
  --input ..\test_work\photos\input_0.png `
  --dry-run
```

Real focused run:

```powershell
.\.venv\Scripts\python.exe -m src.cli reverse-side `
  --domain door_handle `
  --input ..\test_work\photos\input_0.png
```

Real batch run:

```powershell
.\.venv\Scripts\python.exe -m src.cli reverse-side-batch `
  --domain door_handle `
  --inputs ..\test_work\photos\input_0.png ..\test_work\photos\input_1.png ..\test_work\photos\input_2.png ..\test_work\photos\input_3.png
```

Manual inspection is required:

- inspect `07_repair_strategy/debug_sheet.png`;
- inspect each candidate crop;
- inspect `08_composite/final_candidate_*.png`;
- inspect `09_validation/validation.json`;
- compare final image against mirrored baseline outside mask.

## Stop Conditions

Stop and report model failure if all of these are true:

- crop and mask are visually correct;
- original-side reference crop is present;
- prompt is strict and specific;
- at least 2-3 generated candidates were attempted for `input_0`;
- all generated latches are still physically bad, white/flat, hollow, or
  materially inconsistent.

In that case do not keep refactoring the pipeline. The next direction should be
one of:

- try another image model/provider;
- add real latch reference examples;
- use a local control/inpainting stack;
- use manual CAD/3D/reference compositing;
- accept that this assignment needs a stronger visual prior than prompt-only
  image editing.

Continue only if the model produces at least one visually plausible latch crop.
If generation is good but insertion is dirty, then continue with:

- better candidate-specific masks;
- texture/color matching;
- feathering/blending;
- local seam cleanup.

## Senior Review Gate

Before declaring the refactor done, run a review with this checklist:

- Default config uses `hybrid_latch_edit`, not `parametric_latch`.
- `input_0..3` were all run.
- Each candidate has `composite_mask_path`.
- `CompositeStage` uses candidate-specific mask when present.
- `ValidationStage` uses the same candidate-specific mask.
- Patch-flip is not part of production candidate selection.
- VLM-only pass cannot produce `final.png` when local checks fail.
- Outside-mask pixel metrics pass.
- Debug sheet exists and is useful.
- `final.png` exists only for genuinely accepted candidates.
- If outputs are rejected, rejection reasons are specific enough to know whether
  failure is mask, generation, insertion, or validation.

Expected final report from the implementation agent:

```text
Verdict: CLEAN | NEEDS_WORK

Batch results:
- input_0: run, selected candidate, passed/fail, notes
- input_1: ...
- input_2: ...
- input_3: ...

Evidence:
- links/paths to final images or rejected images
- links/paths to debug sheets
- validation summary

Remaining risk:
- model quality
- mask quality
- insertion/blending
```
