# Refactor Plan 2: ROI vectorization + 2.5D latch renderer

## Skill route

Used local skills:

- `system-fit-check`: decide where the durable change belongs.
- `code-improvement-loop`: plan a multi-step improvement with verification.
- `safe-refactor`: keep the existing pipeline working while replacing the repair strategy.

## Outcome

Current system can localize and edit the latch area, but the final latch can look fake because the core repair is prompt-only image editing. The new goal is to refactor the system so the door-handle task uses a deterministic, inspectable latch repair path:

```text
mirror body pixels
-> localize latch
-> extract keypoints/geometry inside latch ROI
-> build a 2.5D target latch
-> synthesize metal texture from the source image
-> render and composite the latch
-> validate
```

The generative image-edit path should stay available as a fallback, but not be the default quality path.

## System-fit note

- Surface: code + tests + docs. This is product behavior and should be testable, not only prompt wording.
- Compatibility: keep existing CLI, run folders, config loading, artifacts, and validation contract.
- Verification: unit tests for geometry/texture/composite, dry run, then real run on `input_0`.
- Risk: geometry fitting can be brittle; keep old OpenRouter image edit strategy behind config.
- Reusable artifact: this document plus future debug sheets from every geometry/render stage.

## API call budget

### Current pipeline

Default config:

```yaml
candidates: 1
edit.mode: crop_local
dry_run: false
```

Current logical calls for a successful run with one accepted region:

| Stage | Call type | Count |
|---|---:|---:|
| `03_analysis_region_proposer` | VLM region analysis | 1 |
| `07_image_edit` | image generation/edit | `candidates` |
| `09_validation` | VLM validation | `1 + candidates` in `crop_local` mode |

With `candidates = 1`, this is:

```text
3 VLM calls + 1 image-edit call
```

Why 3 VLM calls:

- one VLM call proposes repair regions;
- one VLM call validates deterministic `candidate_00`;
- one VLM call validates generated `candidate_01`.

Current edge cases:

- If no repair region is accepted, image edit is skipped, but validation still calls VLM for the skipped candidate. This should be fixed.
- `max_retries: 2` means each logical OpenRouter call can become up to 3 HTTP attempts on retryable failures.

### Target pipeline

Default target path should be:

```text
0 image-edit calls
1-2 VLM calls
```

Recommended target budgets:

| Mode | VLM calls | Image-edit calls | Use when |
|---|---:|---:|---|
| `local_only` | 0 | 0 | OpenCV/keypoint confidence is high and validation is local/manual |
| `vlm_keypoints` | 1 | 0 | VLM helps with latch bbox/keypoints, renderer creates final |
| `vlm_keypoints_validate` | 2 | 0 | VLM helps with keypoints and reviews final candidate |
| `fallback_image_edit` | 2-3 | 1 | Renderer fails or confidence is low |

Practical default for quality:

```text
1 VLM geometry/keypoint call
+ 1 VLM final review call
+ 0 image-edit calls
= 2 API calls total, both VLM
```

Cost-control rule:

Do not generate multiple random candidates by default. Spend budget on geometry confidence and debug artifacts, not brute-force generations.

## Behavior contract

Must preserve:

- CLI command shape.
- Sequential run folders.
- Existing baseline mirror output.
- Stage-by-stage artifacts.
- Non-edited pixels should stay identical or near-identical to the mirrored baseline.
- `final.png` only when validation passes; otherwise `rejected.png`.
- Existing OpenRouter image-edit path as fallback until the new renderer is proven.

May change:

- internal stages after mask/proposal;
- candidate naming strategy;
- validation criteria;
- config structure, if backward compatible defaults are provided.

## Refactor strategy

Use branch-by-abstraction:

```text
RepairStrategy interface
  -> ExistingImageEditRepairStrategy
  -> ParametricLatchRepairStrategy
```

The pipeline should call a repair strategy and receive `Candidate` outputs. The rest of the pipeline should not care whether a candidate came from Gemini, OpenRouter image edit, patch flip, or the 2.5D renderer.

## Proposed module layout

```text
src/
  repair/
    base.py
    image_edit_strategy.py
    parametric_latch_strategy.py

  geometry/
    primitives.py
    roi_vectorizer.py
    latch_keypoints.py
    latch_geometry_fitter.py
    target_latch_builder.py

  rendering/
    metal_texture.py
    latch_renderer.py

  validation/
    latch_realism.py
    debug_sheet.py
```

Keep old modules where they already make sense:

- `image_ops/transforms.py`
- `image_ops/masks.py`
- `image_ops/crops.py`
- `image_ops/composite.py`
- `providers/vlm.py`
- `providers/image_editor.py`

## New data contracts

### `RepairStrategy`

```python
class RepairStrategy(Protocol):
    name: str

    def repair(self, context: PipelineContext) -> list[Candidate]:
        ...
```

### `LatchKeypoints`

```python
@dataclass(frozen=True)
class LatchKeypoints:
    base_top: Point
    base_bottom: Point
    tip_top: Point | None
    tip_bottom: Point | None
    bevel_line: Line | None
    slot_line: Line | None
    direction: str
    confidence: float
```

### `TargetLatchGeometry`

```python
@dataclass(frozen=True)
class TargetLatchGeometry:
    flat_face: Polygon
    bevel_face: Polygon | None
    top_highlight: Line | None
    bottom_shadow: Line | None
    contact_shadow: Polygon | None
    alpha_polygon: Polygon
    confidence: float
```

## New main flow

```text
00_input
01_preprocess
02_transform_mirror
03_analysis_region_proposer
04_proposal_sanitizer
05_proposal_refiner
06_mask_builder
07_repair_strategy
   07a_roi_vectorization
   07b_latch_geometry_fit
   07c_target_latch_geometry
   07d_texture_synthesis
   07e_parametric_latch_render
08_composite
09_validation
10_final
```

The substage names can either be nested folders inside `07_repair_strategy` or separate top-level stages. For the first implementation, nested folders are simpler and avoid rewriting the pipeline runner.

## Stage plan

### Stage 1: Extract repair strategy boundary

Goal:

- Move current `ImageEditStage` internals into `ExistingImageEditRepairStrategy`.
- Keep behavior identical.
- `ImageEditStage` becomes a thin stage that calls configured strategy.

Verification:

- `python -m compileall -q src`
- `python -m unittest discover -s tests`
- dry run still creates the same stage sequence and rejected output if no proposals exist.

Rollback point:

- If strategy extraction causes behavior drift, keep `ImageEditStage` as-is and introduce strategy only for the new path.

### Stage 2: Fix unnecessary API validation calls

Goal:

- Do not call VLM validation for skipped candidates.
- Optionally allow `validation.vlm_enabled: false` for local renderer development.

Expected API change:

- no-region run drops from `2 VLM + 0 image-edit` to `1 VLM + 0 image-edit`;
- local renderer tests can run with `0 VLM + 0 image-edit`.

Verification:

- unit test that skipped candidate does not invoke analyzer;
- dry run.

### Stage 3: Add geometry primitives and ROI vectorizer

Goal:

- Add `Point`, `Line`, `Polygon` helpers.
- Add ROI edge/contour extraction inside the latch mask/bbox.
- Save debug overlays:
  - `edges.png`
  - `contours.png`
  - `primitives.json`
  - `primitives_overlay.png`

No behavior change yet.

Verification:

- unit tests on synthetic latch masks;
- debug artifact inspection on `input_0`.

### Stage 4: Fit observed latch keypoints

Goal:

- Convert mask/contours into `LatchKeypoints`.
- Use VLM keypoints only as optional helper/fallback.
- Confidence score decides whether renderer can proceed.

Heuristic first version:

- use mask bbox and contour approximation;
- infer base edge from faceplate side;
- infer protrusion direction from bbox relative to faceplate;
- infer top/bottom edges from contour extremes.

Verification:

- synthetic tests for left/right protruding latch;
- artifact overlay on real input.

### Stage 5: Build target 2.5D latch geometry

Goal:

- Convert observed keypoints into output-side target polygons:
  - `flat_face`;
  - optional `bevel_face`;
  - `top_highlight`;
  - `bottom_shadow`;
  - `contact_shadow`;
  - final alpha mask.

Important rule:

The hidden flat face is not recovered from source pixels. Its shape is constructed from geometry; its appearance is synthesized from source material.

Verification:

- unit tests for polygon orientation and bounds;
- overlay check on mirrored `input_0`.

### Stage 6: Metal texture synthesis

Goal:

- Extract donor metal patches from original latch or nearby metal.
- Split donor into low-frequency color/shading and high-frequency texture.
- Create a flat-face texture with controlled gradient and source metal noise.

First version:

- use PIL/OpenCV-like operations available through Pillow if avoiding new dependencies;
- if OpenCV is accepted later, use `cv2.GaussianBlur`, contours, and seamless clone.

Verification:

- deterministic texture output dimensions;
- color distance to nearby metal stays within threshold;
- saved debug textures.

### Stage 7: Render parametric latch candidate

Goal:

- Render layered latch:
  - flat face;
  - bevel/side face;
  - edge highlight;
  - edge shadow;
  - contact shadow;
  - alpha.

Output:

- one deterministic candidate, e.g. `candidate_parametric_00.png`.

Verification:

- unit tests for layer bounds and alpha;
- visual debug sheet.

### Stage 8: Strategy selection and fallback

Goal:

Config:

```yaml
repair:
  strategy: parametric_latch
  fallback_strategy: image_edit
  use_vlm_keypoints: true
  use_vlm_validation: true
  min_geometry_confidence: 0.55
```

Behavior:

- if geometry confidence passes, use parametric candidate only;
- if confidence fails, optionally call existing image-edit fallback;
- do not run expensive image edit by default when parametric succeeds.

Verification:

- tests for strategy selection;
- one real run on `input_0`.

### Stage 9: Stronger validation and visual sheet

Goal:

- Add local checks before VLM:
  - changed pixels are inside latch ROI;
  - latch color close to source metal;
  - output has non-empty alpha and plausible size;
  - no huge white flat blob;
  - key edges exist.
- Save one inspection sheet:
  - original crop;
  - mirrored wrong crop;
  - mask/contours;
  - keypoints;
  - target geometry;
  - rendered latch;
  - final crop.

VLM validation should become the final reviewer, not the only realism signal.

Verification:

- unit tests for local validators;
- artifact inspection.

## Alternatives rejected

| Option | Why rejected as primary |
|---|---|
| Keep prompt-only image edit | Already produced a fake-looking latch; geometry is underconstrained. |
| Full 3D reconstruction | Too heavy and brittle for a small latch in a product photo. |
| Full vectorization/CAD of the whole mechanism | Overcomplicated; metal texture and highlights make full vectorization unstable. |
| Multi-candidate generation | Expensive and does not solve missing geometric prior. |

## Risks and mitigations

| Risk | Mitigation |
|---|---|
| Keypoints are wrong | Save overlays; use confidence; fallback to VLM keypoints or image edit. |
| Rendered latch looks procedural | Use source metal texture, edge highlights/shadows, contact shadow, optional local generative texture fallback. |
| Geometry too specific to one latch type | Start with generic rectangular/beveled latch primitive and allow domain templates later. |
| Pipeline gets too complex | Add strategy boundary first, then one small renderer path; keep old image edit path untouched. |
| Tests miss visual realism | Add visual debug sheets and targeted local metrics; do not trust VLM alone. |

## Verification plan

After every meaningful refactor:

```powershell
cd C:\Users\Asus\Desktop\new_work\realisation_1
.\.venv\Scripts\python.exe -m compileall -q src
.\.venv\Scripts\python.exe -m unittest discover -s tests
```

Before real API runs:

```powershell
.\.venv\Scripts\python.exe -m src.cli reverse-side `
  --domain door_handle `
  --input ..\test_work\photos\input_0.png `
  --dry-run
```

Real evaluation:

```powershell
.\.venv\Scripts\python.exe -m src.cli reverse-side `
  --domain door_handle `
  --input ..\test_work\photos\input_0.png
```

Acceptance:

- no image-edit call on the default parametric path;
- at most 2 VLM calls on the default real path;
- final candidate has correct latch geometry;
- body, screws, handles, holes, crop, and material are preserved;
- debug sheet makes every geometry decision inspectable.

## Short implementation order

1. Extract `RepairStrategy` boundary.
2. Prevent VLM validation for skipped candidates.
3. Add geometry primitives and ROI vectorizer.
4. Add latch keypoint fitting.
5. Add target latch geometry builder.
6. Add metal texture synthesis.
7. Add parametric latch renderer.
8. Add strategy config and fallback.
9. Add stronger local validation and debug sheet.

## Implementation status on 2026-06-17

Implemented in this iteration:

- default `repair.strategy: parametric_latch`;
- `07_repair_strategy` stage;
- deterministic 2.5D latch candidate generation;
- geometry/keypoint/debug artifacts;
- source-metal texture synthesis;
- parser correction for full-span VLM bboxes when a tighter polygon exists;
- skipped-candidate validation without an unnecessary VLM call;
- focused unit tests for VLM bbox recovery and parametric latch geometry.

Verified:

```powershell
.\.venv\Scripts\python.exe -m compileall -q src
.\.venv\Scripts\python.exe -m unittest discover -s tests
```

Latest real run:

- `runs/12`
- default path used `parametric_latch`;
- no image-edit candidate was generated;
- VLM validation correctly rejected the output because the procedural latch still
  looks like a hollow/square artifact rather than a solid functional latch.

Next quality step:

The architecture refactor is in place, but renderer quality is not yet accepted.
The next implementation should either:

- replace the current 2D polygon renderer with a stronger 2.5D primitive that
  models occlusion, faceplate slot, and the visible flat face as one solid part;
- or add a hybrid fallback that sends the parametric render, mask, and source
  crop to an image-edit model only when the deterministic renderer fails.
