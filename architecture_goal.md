# Architecture Goal: reusable image transform + semantic repair tool

## Goal

Build a reusable foundation for image transformations where most pixels can be transformed deterministically, but physically or semantically wrong regions must be detected, repaired, composited back, and validated.

The first domain is door lock/handle mechanisms: mirror the product image to show the opposite side while fixing the latch tongue and any other direction-sensitive details.

The architecture must not be hard-coded to concrete sample images. Door handles should be a domain profile on top of a generic pipeline.

## Core principle

Do not generate the whole object unless there is no other option.

Preferred flow:

```text
input image
  -> preprocess
  -> deterministic transform
  -> semantic analysis
  -> region proposal
  -> mask building
  -> masked edit / inpaint
  -> masked composite
  -> validation
  -> final image + artifacts
```

For the door-handle task:

```text
input
  -> crop/pad/normalize
  -> horizontal mirror
  -> detect physically wrong mirrored regions
  -> force-check latch tongue
  -> build latch mask
  -> edit only the latch area
  -> composite only masked pixels
  -> compare non-mask pixels with mirrored baseline
  -> VLM validation
```

## Repository layout

```text
src/
  core/
    schemas.py
    config.py
    pipeline.py
    artifacts.py
    logging.py

  image_ops/
    io.py
    preprocess.py
    transforms.py
    masks.py
    composite.py
    metrics.py

  providers/
    openrouter_client.py
    vlm.py
    image_editor.py

  analysis/
    region_proposer.py
    mask_builder.py
    validator.py

  domains/
    base.py
    door_handle.py

  tasks/
    reverse_side.py

  cli.py

configs/
  default.yaml
  domains/
    door_handle.yaml

runs/
  .gitkeep
```

## Module responsibilities

### `core/schemas.py`

Owns typed contracts shared by all modules.

Recommended entities:

- `ImageTask`: input path, task type, domain, output directory, provider config.
- `TransformSpec`: deterministic operation such as `mirror_horizontal`.
- `RegionProposal`: normalized bbox, label, reason, confidence, source.
- `MaskSpec`: mask path, source region IDs, dilation, feather radius.
- `EditRequest`: image path, mask path, prompt, model ID, provider.
- `Candidate`: generated image path, seed/model/prompt metadata, score.
- `ValidationResult`: pass/fail, checklist, notes, metric values.
- `Artifact`: stage, module, path, type, metadata.

Coordinates should be normalized floats in `[0, 1]` for analysis output. Convert to pixels only inside image operation modules.

### `core/pipeline.py`

Runs the task as a list of stages. It should not know door-handle rules directly. It receives a `DomainProfile` and a `Task`.

Responsibilities:

- create a run directory;
- execute stages in order;
- pass structured stage outputs forward;
- save artifacts after every stage;
- collect logs and final report metadata.

### `core/artifacts.py`

Owns artifact paths and stage naming. No module should invent output paths manually.

Responsibilities:

- create run directory;
- allocate stage directories;
- write JSON metadata;
- copy or save images with consistent names;
- save prompts and raw provider responses.

### `core/logging.py`

Structured logging. Logs should be machine-readable and human-readable.

Minimum outputs per run:

- `run.log`: readable chronological log;
- `events.jsonl`: structured event stream;
- `summary.json`: final high-level run summary.

### `image_ops/io.py`

Load/save images, handle EXIF orientation, alpha, color mode conversion.

### `image_ops/preprocess.py`

Prepare image before transformation.

Potential operations:

- remove EXIF rotation;
- convert to RGB/RGBA;
- crop object bounding area if needed;
- pad to square;
- resize according to provider limits;
- preserve mapping back to original coordinates.

### `image_ops/transforms.py`

Deterministic image transforms.

Initial operation:

- `mirror_horizontal(image)`.

Future operations:

- rotate;
- perspective warp;
- crop;
- scale;
- background normalization.

### `image_ops/masks.py`

Build masks from proposals.

Inputs:

- bbox proposals;
- optional polygon masks;
- optional SAM2 masks later.

Operations:

- bbox to binary mask;
- combine masks;
- dilate;
- feather/blur edges;
- create debug overlay.

### `image_ops/composite.py`

Composite edited candidate back into the deterministic baseline.

Important rule:

The baseline is authoritative outside the mask. Even if the image model edits the whole crop/image, only masked pixels should be used in the final image.

### `image_ops/metrics.py`

Compute non-generative quality checks.

Initial metrics:

- pixel difference outside mask between final image and baseline;
- changed area percentage;
- bounding box/crop consistency;
- image size consistency.

### `providers/openrouter_client.py`

Thin OpenRouter API wrapper.

Responsibilities:

- send text+image messages;
- request image output with `modalities: ["image", "text"]`;
- call text-only VLM models;
- save raw request/response metadata;
- expose provider errors in structured form.

### `providers/vlm.py`

High-level VLM functions.

Examples:

- analyze image and return JSON region proposals;
- validate candidate against a checklist;
- compare baseline vs candidate.

### `providers/image_editor.py`

High-level image editing/generation functions.

Examples:

- masked repair request;
- full-image fallback request;
- candidate generation loop.

### `analysis/region_proposer.py`

Asks the domain profile what to look for, then calls VLM or detectors.

Output must be strict JSON parsed into `RegionProposal`.

For door handles, it should ask:

- which regions become physically wrong after mirror;
- where the latch tongue is;
- whether text/logo/markings exist;
- whether any asymmetric mechanical protrusions exist.

### `analysis/mask_builder.py`

Converts proposals into masks using `image_ops/masks.py`.

Future extension:

- use GroundingDINO/SAM2 for precise masks;
- fall back to bbox+feather if segmentation is unavailable.

### `analysis/validator.py`

Combines VLM validation and pixel metrics.

It should reject candidates when:

- non-mask pixels changed too much;
- latch is still mirrored or physically wrong;
- handle/body/screws changed;
- new invented parts appear;
- output no longer matches product-photo style.

### `domains/base.py`

Defines `DomainProfile`.

Suggested interface:

```python
class DomainProfile:
    name: str

    def analysis_prompt(self, task) -> str:
        ...

    def mandatory_region_queries(self) -> list[str]:
        ...

    def edit_prompt(self, region, task) -> str:
        ...

    def validation_prompt(self, task) -> str:
        ...

    def preserve_list(self) -> list[str]:
        ...
```

### `domains/door_handle.py`

Door-handle-specific rules.

Mandatory region queries:

- `door latch tongue`;
- `beveled latch face`;
- `visible text or logo`;
- `directional mechanical protrusion`.

Preserve list:

- handle shape;
- rosettes;
- thumb turn;
- lock body;
- face plate;
- screws;
- screw holes;
- visible holes/slots;
- metal texture and color;
- product-photo crop/background.

### `tasks/reverse_side.py`

Defines the concrete task:

```text
Show the same product from the opposite side while preserving identity.
Use mirror as deterministic baseline, then repair physically impossible mirrored regions.
```

## Artifact and logging discipline

Every run must create a timestamped run directory:

```text
runs/
  2026-06-16_193000_reverse_side_input_0/
    manifest.json
    run.log
    events.jsonl
    summary.json

    00_input/
      input.png
      metadata.json

    01_preprocess/
      image.png
      metadata.json

    02_transform_mirror/
      image.png
      metadata.json

    03_analysis_region_proposer/
      proposals.json
      prompt.txt
      raw_response.json
      overlay.png

    04_mask_builder/
      mask.png
      mask_overlay.png
      metadata.json

    05_image_edit/
      request.json
      prompt.txt
      raw_response.json
      candidate_00.png
      candidate_01.png

    06_composite/
      final_candidate_00.png
      final_candidate_01.png
      diff_outside_mask_00.png
      metadata.json

    07_validation/
      validation.json
      prompt.txt
      raw_response.json

    08_final/
      final.png
      final_report.json
```

Rules:

- Stage names use two-digit prefixes in execution order.
- Stage names include module role, for example `03_analysis_region_proposer`.
- Each image-producing stage saves both the image and `metadata.json`.
- Provider calls save `prompt.txt`, `request.json` if safe, and `raw_response.json`.
- Debug overlays are mandatory for region proposals and masks.
- Final output must be reproducible from `manifest.json` plus saved prompts/configs as much as provider determinism allows.

## `manifest.json`

Top-level run manifest should include:

```json
{
  "task_id": "reverse_side_input_0",
  "domain": "door_handle",
  "input_path": "test_work/photos/input_0.png",
  "created_at": "2026-06-16T19:30:00+03:00",
  "config_path": "configs/domains/door_handle.yaml",
  "stages": [
    "00_input",
    "01_preprocess",
    "02_transform_mirror",
    "03_analysis_region_proposer",
    "04_mask_builder",
    "05_image_edit",
    "06_composite",
    "07_validation",
    "08_final"
  ],
  "providers": {
    "image_editor": "openrouter/google/gemini-3-pro-image-preview",
    "vlm": "openrouter/google/gemini-3.1-pro-preview"
  }
}
```

## `events.jsonl`

Each event should be one JSON object per line:

```json
{"stage":"02_transform_mirror","event":"start","time":"..."}
{"stage":"02_transform_mirror","event":"artifact_saved","path":"02_transform_mirror/image.png","time":"..."}
{"stage":"02_transform_mirror","event":"end","duration_ms":123,"time":"..."}
```

## MVP implementation order

1. Create schemas and artifact manager.
2. Implement image IO, preprocess placeholder, horizontal mirror.
3. Implement run directory and logging.
4. Implement door-handle domain profile prompts.
5. Implement OpenRouter text+image VLM call for region proposals.
6. Implement bbox-to-mask with dilation/feather and overlay.
7. Implement OpenRouter image edit call.
8. Implement mask-only composite.
9. Implement validation:
   - pixel diff outside mask;
   - VLM checklist.
10. Add CLI:
    - `python -m src.cli reverse-side --domain door_handle --input test_work/photos/input_0.png`.

## First working milestone

The first milestone does not need SAM2/GroundingDINO.

It should work with:

- VLM bbox proposals;
- bbox masks with feathering;
- OpenRouter Gemini/OpenAI image editing;
- masked composite;
- artifact/log saving.

Then add precise segmentation as a second milestone.

## Door-handle task defaults

Image editor model:

- primary: `google/gemini-3-pro-image-preview`;
- fast: `google/gemini-3.1-flash-image-preview`;
- comparison: `openai/gpt-5-image` or `openai/gpt-5.4-image-2`.

VLM model:

- primary: `google/gemini-3.1-pro-preview` or similar strong vision model;
- cheap validation fallback: Qwen VL model.

Default strategy:

```text
mirror whole image
repair only detected/mandatory asymmetric regions
reject if non-mask pixels changed
```

## Future domain examples

The same foundation can support:

- product images with mirrored logos/text;
- shoes or clothing where labels/fasteners need correction;
- furniture/product catalog side reversal;
- automotive parts with asymmetric connectors;
- tools or appliances with direction-sensitive buttons/labels.

Each future domain should add only:

- analysis prompts;
- mandatory region queries;
- edit prompts;
- validation checklist;
- preserve list.

## Architecture completion checklist

Use this checklist before starting implementation or before adding a new domain:

- The pipeline is domain-agnostic and receives domain behavior through `DomainProfile`.
- The first supported task is expressed as `tasks/reverse_side.py`, not embedded directly into core modules.
- Door-handle behavior is isolated in `domains/door_handle.py`.
- Every stage has a stable numeric prefix and module-role name.
- Every stage writes outputs into its own run subdirectory.
- Every image-producing stage writes an image plus `metadata.json`.
- Every provider call writes prompt, request metadata, raw response, and parsed result when available.
- Region proposal and mask stages write debug overlays.
- The baseline image remains authoritative outside generated masks.
- Validation includes both VLM checklist and pixel-diff checks outside masks.
- `core/artifacts.py` owns artifact paths; individual modules do not invent ad hoc filenames.
- `manifest.json`, `run.log`, `events.jsonl`, and `summary.json` are mandatory for each run.
- New object categories can be added by defining prompts, mandatory regions, edit prompts, validation prompts, and preserve lists.
