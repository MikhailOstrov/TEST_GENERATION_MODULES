# Research: reversing door-handle mechanism viewpoint

## 2026-06-17 deep research update: latch realism failure

### Decision

We need to decide how to improve the pipeline after the latest visually failed result in `runs/17/10_final/final.png`. The failure is not primarily segmentation anymore: the edited area is local, but the latch looks like a flat pasted/generated patch instead of a real metal latch tongue. The solution must stay reusable for other images, so the next design should add a general geometric prior, not hard-code this exact photo.

### Short recommendation

Keep the existing "mirror most pixels, edit only the latch" foundation, but replace "prompt-only local inpainting" with a geometry-guided local synthesis stage:

1. Mirror the source image and preserve the full object composition.
2. Detect/localize the latch and faceplate opening semantically.
3. Build a target latch geometry spec: root point, visible face, hidden bevel, target silhouette, estimated depth, metal material, occlusion by the faceplate.
4. Generate one or more control artifacts: mask, target silhouette, edge/Canny map, depth/normal-like map, and optionally a simple synthetic render of the latch tongue.
5. Run image editing/inpainting with image references plus those controls.
6. Composite locally and validate with stricter visual checks.

In other words, the core should become:

`mirror -> localize -> plan 3D latch geometry -> build controls/references -> inpaint/render -> composite -> validate`

The important shift is from "model, please fix this masked area" to "model, here is the exact mechanical shape and orientation that must appear inside this masked area".

### What exactly failed

Current pipeline fixes three important things:

- the edit is localized;
- surrounding pixels are preserved;
- plain mirrored latch candidate is rejected.

But `runs/17/10_final/final_report.json` shows the validator accepted `candidate_01` because the VLM judged the latch as physically correct. Visually it is not: it is too white, too smooth, too flat, lacks a believable side face and bevel/curvature, and does not read as the same metal product part. So the validator checks "was the latch changed" better than "is the latch a physically plausible 3D metal piece".

Root cause: inpainting models can fill a region, but from a single RGB crop the reverse side of a small asymmetric mechanical part is underdetermined. Without an explicit prior, the model invents a plausible blob. The correct prior can come from a reference library, a synthetic/parametric render, a depth/normal/edge control image, a 3D reconstruction model, or a fine-tuned product model.

### Method comparison

| Option | Best for | Strengths | Risks | Evidence | Recommendation |
|---|---|---|---|---|---|
| Prompt-only improvement | Cheapest experiment | No new dependencies, easy through Gemini/GPT/OpenRouter | Still underconstrained; likely repeats "nice-looking wrong latch" | OpenAI and Gemini docs support image edits and image references, but not geometry guarantees | Use only as baseline |
| Reference-guided image editing | Fast practical improvement | Can show the model what a correct latch side looks like; preserves current crop better than full regeneration | May copy wrong style/lighting unless local mask and material constraints are strong | OpenAI image edits support references and masks; Gemini supports text-and-image editing | Recommended near-term |
| Control-guided inpainting | Structural correctness | Edge/depth/segmentation controls constrain silhouette and volume | Requires local model stack or provider that supports controls; more implementation work | ControlNet supports edges/depth/segmentation controls; BrushNet targets higher-quality masked inpainting | Recommended core direction |
| Parametric latch render | Mechanical plausibility | Gives an explicit 2.5D/3D target shape; cheap; general if parameters are inferred | Needs a latch primitive library and camera/lighting heuristics | OpenCV seamlessClone can blend local renders; depth/edge controls can guide diffusion | Strongest short-term path |
| Real reference library + retrieval | Robust realism | Uses real latch photos/views; no need to hallucinate part shape from text | Needs collecting/curating examples; retrieval mistakes possible | IP-Adapter/image-reference workflows are designed for image prompts | Strongly recommended |
| Novel-view / image-to-3D models | General 3D prior | Can infer multi-view/normal/depth cues from one image | Small mechanical details may be unstable; can drift product identity | TripoSR, Wonder3D, Zero123++ show single-image to 3D/multiview capability | Use as control source, not final renderer |
| Full-image generation | When exact identity is less important | Can make a globally coherent catalog image | High drift in handles, screws, text, scale, material | General image models support it, but not exact product preservation | Avoid for this assignment |
| Fine-tune / LoRA | Many repeated SKUs | Can learn product-family latch corrections | Needs dataset, time, evals; overkill for first delivery | Few-shot editing/fine-tuning exists but adds operational cost | Later, if many examples |

### Better prompt strategy

The user's intuition is right: asking the model to "first complete the latch and imagine it from different sides" is more promising than just "replace latch". But I would split that into two stages so it becomes inspectable and reusable:

Stage A, VLM geometry planner:

```text
Analyze the latch tongue as a 3D mechanical part. Describe:
- which side is visible now;
- which side should be visible after reversing the product side;
- where the root enters the faceplate;
- what silhouette the target latch should have;
- which surfaces must be flat, curved, bevelled, occluded, or shadowed;
- material and brushing direction.
Return JSON only.
```

Stage B, image edit prompt:

```text
Replace only the masked latch tongue. Preserve every unmasked pixel, the faceplate, screw holes, handle, lock body, crop, lighting, and brushed metal material.

The new latch must be a solid satin/brushed metal latch tongue emerging from the existing faceplate opening. It must match the target geometry spec and reference images: the flat side faces the viewer/right side, the bevel/curved strike surface is on the opposite/hidden side, the root is partially occluded by the faceplate slot, and the piece has real thickness with side faces, soft contact shadows, and the same grey metal tone as the original.

Do not paste the mirrored crop. Do not draw a white plastic block. Do not change the surrounding door hardware.
```

This is better than the current prompt, but still not enough by itself. It should be paired with at least one visual reference and one structural control artifact.

### Proposed next implementation architecture

Add these stages/modules without discarding the existing pipeline:

1. `geometry/latch_spec.py`
   - Input: mirrored image, original image, latch mask/bbox, optional reference examples.
   - Output: `LatchTargetSpec` with root point, bbox, faceplate plane, protrusion direction, visible surface type, expected silhouette, material notes.

2. `controls/latch_control_builder.py`
   - Builds binary mask, alpha falloff mask, target silhouette, edge map, simple depth/normal-like map.
   - For a first version, this can be a 2.5D shaded rounded-rectangle/wedge primitive generated with PIL/OpenCV.
   - Later, it can use Blender for a proper mesh render.

3. `references/latch_reference_pack.py`
   - Maintains a small folder of latch references grouped by type: flat side visible, beveled side visible, rounded tongue, rectangular tongue, satin metal, chrome metal.
   - A VLM chooses the closest reference group for the current latch.

4. `providers/image_edit_strategy.py`
   - Interface for providers:
     - OpenRouter/Gemini/OpenAI reference edit;
     - local ComfyUI/SDXL/FLUX with ControlNet/IP-Adapter/BrushNet;
     - deterministic parametric render composite fallback.

5. `validation/latch_realism_validator.py`
   - Go beyond VLM yes/no.
   - Check: color delta to nearby metal, edge continuity, specular highlight plausibility, root alignment with faceplate slot, side-face presence, not too white/flat, not over-large, changed pixels contained in expanded latch ROI.
   - Always save visual report: crop before, target control, generated crop, final crop, diff.

### Practical experiment plan

Experiment 1: prompt + reference only

- Use current mirrored crop and exact mask.
- Add two reference images: original latch crop and desired latch-side reference from `output_0.png` or external examples.
- Add the two-stage geometry planner prompt.
- Cost: low.
- Expected result: maybe better material and silhouette, but still not guaranteed.

Experiment 2: synthetic latch control + model edit

- Generate a simple target latch silhouette/depth/edge image from inferred bbox.
- Feed it as an extra reference/control image and explicitly tell the editor to match it.
- Cost: low-medium.
- Expected result: much better shape consistency.

Experiment 3: parametric render composite fallback

- Render a metal latch tongue primitive directly into the target bbox.
- Match color from surrounding metal and faceplate shadows.
- Blend with feathering plus Poisson/seamless clone.
- Cost: low once implemented.
- Expected result: less "AI fake", more mechanically coherent, although photorealism may need tuning.

Experiment 4: local ComfyUI/FLUX/SDXL control workflow

- Use SAM/GroundingDINO mask, ControlNet Canny/depth, IP-Adapter reference, inpainting model.
- Keep random candidate count at 1-2; spend effort on controls, not brute-force candidates.
- Cost: higher setup, lower per-run if local GPU works.
- Expected result: best control if local dependencies are acceptable.

Experiment 5: 3D/novel-view as a guide

- Try TripoSR / Wonder3D / Zero123++ to get a multi-view/normal/depth approximation.
- Do not use generated 3D output as final image; use it to create a latch control map or reference.
- Cost: medium-high.
- Expected result: useful for hard cases, but likely unstable on small latch details.

### Recommended order

1. Implement `LatchTargetSpec` + visual debug sheet first. Without this, we cannot tell if failures come from localization, geometry, generation, or compositing.
2. Add synthetic control images for the latch target shape. This directly attacks the current failure.
3. Add reference pack support. The model needs examples of "flat side visible" vs "beveled side visible".
4. Improve prompts to use the two-stage planner/editor flow.
5. Add a deterministic parametric composite fallback. This gives us a non-generative candidate when model edits are unreliable.
6. Only then test local ControlNet/IP-Adapter/BrushNet or FLUX workflows.

### Evidence and sources checked on 2026-06-17

- OpenAI Image generation/editing docs - https://platform.openai.com/docs/guides/image-generation - Evidence A. Supports editing existing images, using images as references, and editing masked parts.
- Google Gemini image generation/editing docs - https://ai.google.dev/gemini-api/docs/image-generation - Evidence A. Supports text-and-image-to-image editing; useful for reference-guided edits.
- OpenRouter images and PDFs docs - https://openrouter.ai/docs/features/images-and-pdfs - Evidence A. OpenRouter can route multimodal image inputs, but provider/model capabilities differ; it is not by itself a geometry-control solution.
- ControlNet paper - https://arxiv.org/abs/2302.05543 - Evidence A. Supports spatial conditioning with edges, depth, segmentation, etc.; directly relevant for constraining the latch shape.
- IP-Adapter paper - https://arxiv.org/abs/2308.06721 - Evidence A. Image prompt adapter; relevant for latch reference images and material/identity preservation.
- BrushNet paper - https://arxiv.org/abs/2403.06976 - Evidence A. Inpainting architecture focused on coherent masked-image information; relevant for better masked replacement.
- Grounding DINO paper - https://arxiv.org/abs/2303.05499 - Evidence A. Open-set object detection from category names/referring expressions; useful for locating latch/faceplate parts without hard-coded coordinates.
- SAM 2 paper - https://arxiv.org/abs/2408.00714 - Evidence A. Promptable segmentation in images/videos; useful for refining latch masks once a box/point is found.
- Depth Anything V2 paper - https://arxiv.org/abs/2406.09414 - Evidence A. Monocular depth estimation; useful for depth/control maps, not for final synthesis alone.
- TripoSR paper - https://arxiv.org/abs/2403.02151 - Evidence B for this task. Single-image 3D reconstruction is promising, but small mechanical latch details are a hard case.
- Wonder3D paper - https://arxiv.org/abs/2310.15008 - Evidence B for this task. Can produce multiview normals/colors from one image, but may not preserve exact product detail.
- Zero123++ paper - https://arxiv.org/abs/2310.15110 - Evidence B for this task. Useful for 3D-consistent multi-view references, but should be treated as a guide.
- OpenCV seamless cloning docs - https://docs.opencv.org/4.x/df/da0/group__photo__clone.html - Evidence A. Useful for deterministic local blending/compositing of rendered or reference latch patches.

### Bottom line

The next quality jump will not come from generating many candidates. It should come from reducing the model's freedom. Give it a mechanically correct latch target through geometry controls and references, then use generation only for photorealistic material/lighting integration.

## Task interpretation

Input is a product image of a door lock/handle mechanism. Target output is the same object from the opposite side/view, close to `photos/output_0.png` for `photos/input_0.png`.

The important trap is the latch tongue. A plain horizontal mirror preserves most visible pixels, but it also mirrors the latch bevel into a physically wrong orientation. Therefore the problem is not just `flip(image)`: it is "flip or change the side while preserving the object identity, then repair the physically asymmetric latch".

The requirement "not tailored to concrete pictures" means no hard-coded pixel coordinates, no manual crop for `input_0`, and no per-file Photoshop work. A valid solution should locate the object and the latch semantically or geometrically, and should work on different lock/handle styles.

## Key constraint

From a single RGB image, the true opposite side is underdetermined. Parts hidden in the input cannot be recovered by classical image processing. Any solution must either:

- use a physical/model prior, for example 3D reconstruction or parametric CAD;
- use a learned generative prior, for example Gemini, FLUX Kontext, Zero123, Wonder3D, SF3D;
- or limit generation to the small impossible part, while preserving the rest by deterministic transforms.

This is why a pure CV solution can be pixel-faithful but not physically complete, and a pure generative solution can invent unseen geometry but may drift from the original details.

## Evaluation criteria

- View direction: front plate moves to the opposite side and the object reads like the other side/view.
- Latch correctness: the latch tongue protrudes from the face plate with a physically plausible bevel/curved face, not a mirrored artifact.
- Identity preservation: handle shape, rosettes, screws, holes, lock body, material, brushed metal texture, colors, and proportions remain the same.
- Background and crop: product-photo style, clean white or transparent background, no extra objects.
- Repeatability: same pipeline works on `input_1`, `input_2`, `input_3` without file-specific constants.

## Methods considered

### 1. Plain mirror

Pipeline:

1. Crop object or use alpha/background.
2. Horizontal flip.
3. Pad/crop to desired output size.

Pros:

- Fast, deterministic, almost no dependencies.
- Preserves visible details exactly, including texture, screws, scratches, and lighting.

Cons:

- Fails the latch requirement.
- Mirrors logos/text and all asymmetric local details.
- Does not solve actual novel-view geometry, only the catalog "left/right" look.

Verdict: useful baseline only. It will likely fail the assignment because the task explicitly calls out the latch.

### 2. Mirror first, local latch repair second

This is the best practical starting point for this assignment.

Pipeline:

1. Preprocess image:
   - remove or normalize background;
   - crop to object bounding box;
   - pad to square if the image editor expects square input.
2. Flip the image horizontally.
3. Locate the latch region:
   - preferred: open-vocabulary detector such as Grounding DINO with prompts like `latch`, `door latch tongue`, `lock tongue`, then refine mask with SAM2;
   - fallback: use a vision LLM to return a bounding box around the latch;
   - simpler heuristic for this product family: latch is the protruding piece crossing the face plate, but this should be a fallback, not the main logic.
4. Inpaint or edit only that mask:
   - prompt the model to keep the object unchanged except the latch tongue;
   - ask for a physically correct latch bevel/curved face for the new side.
5. Optional validation loop:
   - ask a VLM to check whether the latch is physically plausible and whether the rest of the object changed.

Pros:

- Maximizes detail preservation because 90-98% of pixels come from the source image.
- Avoids whole-image neural drift.
- Generalizes if latch detection is semantic rather than coordinate-based.
- Easy to explain in the final report.

Cons:

- Still assumes that the desired result is mostly a left/right catalog reversal, not a completely new camera orbit.
- Latch detection may fail on unusual locks, small images, or occluded tongues.
- Local inpainting can create seams or inconsistent lighting.

Recommended tools:

- Grounding DINO for text-conditioned object boxes: https://github.com/IDEA-Research/GroundingDINO
- SAM2 for masks: https://github.com/facebookresearch/sam2
- Gemini image editing: https://ai.google.dev/gemini-api/docs/image-generation
- FLUX.1 Kontext for local/reference editing: https://huggingface.co/black-forest-labs/FLUX.1-Kontext-dev
- OpenAI image editing alternative: https://developers.openai.com/api/docs/guides/images-vision

Verdict: recommended as the primary solution for the test task.

### 3. Direct image editing with Gemini / FLUX Kontext / OpenAI image models

Pipeline:

1. Send the original image to an image-editing model.
2. Prompt: "Create the same exact object from the opposite side. Preserve geometry/materials/details. Do not simply mirror pixels. Keep the latch physically correct."
3. Generate multiple candidates.
4. Use automated VLM scoring plus human choice.
5. Optionally run local inpaint if only the latch is wrong.

Pros:

- Handles hidden/unseen geometry better than classical transforms.
- Very fast to prototype.
- Flexible across image styles and object variants.
- Good fit if `output_0.png` was produced by a neural editor.

Cons:

- May change handle geometry, screw positions, brand marks, or material.
- Hard to guarantee exact detail preservation.
- API outputs can change over time and can be nondeterministic.
- Small mechanical parts are exactly where image models often hallucinate.

Best candidates:

- Gemini API "Nano Banana" image models. The official docs describe text-and-image-to-image editing, multi-turn editing, and Gemini 3 image models for complex modification tasks: https://ai.google.dev/gemini-api/docs/image-generation
- FLUX.1 Kontext. HF model card says it supports text-instructed image editing, object reference, and multi-edit consistency: https://huggingface.co/black-forest-labs/FLUX.1-Kontext-dev
- OpenAI image generation/editing through Images or Responses API: https://developers.openai.com/api/docs/guides/images-vision

Verdict: strong fallback or fast MVP. I would not rely on it alone if "geometry must match the original" is judged strictly.

### 4. Novel-view diffusion: Zero123 / SyncDreamer / Wonder3D

Pipeline:

1. Segment the object and normalize it to a centered product image.
2. Use a novel-view model with requested relative camera yaw/elevation.
3. Generate the opposite-side view.
4. Refine via image editor or inpaint.

Relevant projects:

- Zero-1-to-3 / Zero123: single image to controlled novel views and 3D, GitHub repo includes HF weights/demo links. https://github.com/cvlab-columbia/zero123
- SyncDreamer: generates multi-view-consistent images from a single image, useful when view consistency matters. https://github.com/liuyuan-pal/SyncDreamer
- Wonder3D: generates multi-view normal maps and color images, then reconstructs textured meshes. https://github.com/xxlong0/Wonder3D

Pros:

- More aligned with the phrase "turn the camera/viewpoint" than generic image editing.
- Can generate views before/after the target for consistency.

Cons:

- Often lower fidelity than modern image editors on small product details.
- Mechanical holes, screws, thin latch edges, and brushed metal texture may degrade.
- Setup is heavier; some models need large VRAM or old dependencies.
- Single-view ambiguity remains.

Verdict: useful for experiments and report, but probably not the highest-quality final route unless paired with a modern image editor.

### 5. Image-to-3D reconstruction and render: TripoSR / Stable Fast 3D / Wonder3D

Pipeline:

1. Remove background and crop object.
2. Generate a mesh from the single image.
3. Render the mesh from the opposite side.
4. Use the render as a structure/control reference for a final image edit.

Relevant projects:

- TripoSR: fast feed-forward single-image 3D reconstruction, MIT license, HF model and demo. https://github.com/VAST-AI-Research/TripoSR and https://huggingface.co/stabilityai/TripoSR
- Stable Fast 3D / SF3D: single-image textured UV-unwrapped 3D mesh with material prediction; based on TripoSR but optimized for mesh/textures. https://github.com/Stability-AI/stable-fast-3d and https://huggingface.co/stabilityai/stable-fast-3d
- Wonder3D: higher-quality multi-view normals/colors, more geometry-aware than plain image editing. https://github.com/xxlong0/Wonder3D

Pros:

- Gives explicit camera control.
- Provides a physical structural guide for final generation.
- Easy to justify as a generalized method.

Cons:

- Single-image 3D often simplifies thin parts, holes, screws, latch bevel, and reflective metal.
- Mesh may be visually worse than the original photo.
- Licenses differ: TripoSR is MIT; SF3D uses Stability AI community license and is gated on HF.

Verdict: best as a control/intermediate signal, not as the final output by itself.

### 6. Depth-based 2.5D warp

Pipeline:

1. Estimate monocular depth, for example Depth Anything V2.
2. Warp image to a new view.
3. Fill disocclusions with inpainting.

Relevant project:

- Depth Anything V2: robust monocular depth, HF and GitHub support. https://github.com/DepthAnything/Depth-Anything-V2

Pros:

- More deterministic than full generation.
- Can preserve texture for small viewpoint changes.

Cons:

- Not suitable for a large left/right side reversal.
- New holes/disocclusions become large and must be hallucinated.
- Thin metal structures and transparent/white backgrounds are hard.

Verdict: not recommended for the target transformation, but useful for small camera shifts or as extra geometry input.

### 7. Parametric CAD/template fitting

Pipeline:

1. Detect main parts: face plate, lock body, handle, rosette, thumb turn, latch.
2. Fit simple primitives: boxes, cylinders, rounded rectangles.
3. Apply estimated materials.
4. Render target view in Blender.
5. Optionally use original image as texture/reference.

Pros:

- Physically consistent.
- Can correctly orient latch geometry.
- Highly controllable.

Cons:

- Considerable engineering work.
- Many door-handle designs exist, so a generic template library is needed.
- Hard to match exact texture and small manufacturing details from one photo.

Verdict: overkill for the test unless the company expects an engineering-heavy pipeline.

### 8. Fine-tuning / LoRA / custom ControlNet

Pipeline:

1. Build a dataset of paired left/right product lock images.
2. Train a conditional image-to-image model or LoRA.
3. Use segmentation/depth/edge controls for consistency.

Pros:

- Could become robust at scale with enough data.
- Best route for production if there are thousands of product images.

Cons:

- No dataset is provided.
- Too expensive for a test task.
- Risk of overfitting to a narrow product family.

Verdict: not recommended for the assignment, mention as a production future path only.

## Recommended final approach

Use a two-stage hybrid:

1. Deterministic global transform:
   - crop/normalize object;
   - horizontal mirror to preserve nearly all visible details.
2. Semantic local correction:
   - detect and mask the latch tongue;
   - edit/inpaint only the latch region using Gemini 3.1 Flash Image / Gemini 3 Pro Image, FLUX.1 Kontext, or OpenAI image editing;
   - prompt for a physically correct latch for the opposite side.
3. Validation:
   - generate 4-8 candidates;
   - use a VLM checklist to reject outputs where handle/body changed or latch remains mirrored;
   - optionally keep human final selection for the report.

This approach directly addresses the assignment's main warning. It preserves quality better than full-image generation and is more flexible than hard-coded editing.

If the evaluator expects a true 3D camera orbit rather than catalog-side reversal, add a fallback:

1. Run SF3D or TripoSR to get a rough opposite-side render.
2. Feed original image plus rough render into Gemini/FLUX as references.
3. Ask the editor to match the original object's details while following the render's pose.

## Prompt draft for local latch repair

Use this after mirroring and masking only the latch area:

```text
Edit only the masked latch tongue area. Keep every unmasked pixel unchanged.
The image shows a door lock mechanism after horizontal side reversal.
Replace the latch tongue with a physically correct door latch for this new side:
it must protrude through the face plate, keep the same size, material, lighting,
and gray/metal finish, but the bevel/curved face must be oriented as on a real
non-mirrored latch. Do not change the handle, screws, face plate, lock body,
background, crop, or any other detail.
```

## Prompt draft for full-image fallback

```text
Using the reference image, create a clean product photo of the exact same door
lock and handle mechanism from the opposite side, like the camera has moved
around the vertical face plate to the other side. Preserve the exact handle
shape, rosettes, thumb turn, lock body proportions, screw count, holes, brushed
metal material, colors, and scale. Do not redesign the object. Do not simply
mirror the latch tongue: the latch must be physically correct for the new side,
with the bevel/curved face oriented as it would be on the real mechanism.
White or transparent product-photo background, no extra parts.
```

## Suggested repository structure

```text
.
├── README.md
├── report.md
├── requirements.txt
├── src/
│   ├── preprocess.py        # crop, background normalization, square padding
│   ├── mirror.py            # deterministic horizontal reversal
│   ├── locate_latch.py      # GroundingDINO/VLM box + SAM2 mask
│   ├── edit_latch.py        # Gemini/FLUX/OpenAI masked edit
│   ├── validate.py          # VLM checklist + scoring
│   └── pipeline.py          # CLI orchestration
├── inputs/
├── outputs/
└── experiments/
    ├── mirror_only/
    ├── full_gemini/
    ├── flux_kontext/
    ├── zero123_or_wonder3d/
    └── sf3d_or_triposr/
```

## Experiments to include in final report

1. Mirror only:
   - expected failure: wrong latch.
   - value: proves why naive approach is insufficient.
2. Full Gemini/FLUX edit:
   - expected mixed result: good pose, possible detail drift.
   - value: shows neural route.
3. Mirror + local latch edit:
   - expected best detail preservation.
   - value: main solution.
4. TripoSR/SF3D or Wonder3D:
   - expected rough geometry, weak small details.
   - value: demonstrates 3D/generalization research.

## OpenRouter availability research

Checked on 2026-06-16 through OpenRouter documentation and the live Models API.

OpenRouter supports image generation through the Chat Completions and Responses APIs. For image output, the request must set `modalities`, for example:

```json
{
  "model": "google/gemini-3-pro-image-preview",
  "messages": [
    {
      "role": "user",
      "content": [
        { "type": "text", "text": "Edit the image..." },
        { "type": "image_url", "image_url": { "url": "data:image/png;base64,..." } }
      ]
    }
  ],
  "modalities": ["image", "text"],
  "image_config": {
    "aspect_ratio": "1:1",
    "image_size": "2K"
  }
}
```

The current `output_modalities=image` model list returned these relevant models:

| Model ID | Name | Input | Output | Why it matters |
| --- | --- | --- | --- | --- |
| `google/gemini-3-pro-image-preview` | Nano Banana Pro / Gemini 3 Pro Image Preview | image+text | image+text | Best OpenRouter candidate for the task. OpenRouter describes it as supporting localized edits, lighting/focus changes, camera transformations, identity preservation, multi-image blending, and 2K/4K output. |
| `google/gemini-3.1-flash-image-preview` | Nano Banana 2 / Gemini 3.1 Flash Image Preview | image+text | image+text | Best speed/quality tradeoff. OpenRouter describes it as Pro-level visual quality at Flash speed, with image generation and iterative edits. |
| `google/gemini-2.5-flash-image` | Nano Banana / Gemini 2.5 Flash Image | image+text | image+text | Cheaper baseline. OpenRouter describes it as generally available, with contextual understanding, image generation, edits, and multi-turn conversations. |
| `openai/gpt-5.4-image-2` | GPT-5.4 Image 2 | image+text+file | image+text | Strong high-end OpenAI candidate. OpenRouter describes it as GPT-5.4 plus GPT Image 2 for multimodal workflows and visual generation. |
| `openai/gpt-5-image` | GPT-5 Image | image+text+file | image+text | Strong image editing candidate. OpenRouter describes it as combining GPT-5 with GPT Image capabilities, including detailed image editing. |
| `openai/gpt-5-image-mini` | GPT-5 Image Mini | image+text+file | image+text | Cheaper OpenAI image candidate; useful for candidate generation or comparison runs. |
| `openrouter/auto` | Auto Router | multimodal | text+image | Not ideal for deterministic experiments because routing can change; useful for quick exploration only. |

Important negative result: OpenRouter image generation docs mention `black-forest-labs/flux.2-pro`, `black-forest-labs/flux.2-flex`, Sourceful, and Recraft examples, but the live Models API query available here did not return Flux/Recraft/Sourceful entries by ID/name and did not include them in `output_modalities=image`. For reproducible implementation, rely on the model IDs above unless the account/UI later shows more providers.

Recommended OpenRouter route for this assignment:

1. Use local deterministic mirror and mask generation.
2. Use `google/gemini-3-pro-image-preview` first for masked latch repair or full-image fallback.
3. If cost/speed matters, use `google/gemini-3.1-flash-image-preview`.
4. Compare with `openai/gpt-5-image` or `openai/gpt-5.4-image-2` on 2-3 images.
5. Use a text-only vision model on OpenRouter for validation, not for generation. Good candidates are `google/gemini-3.1-pro-preview`, `openai/gpt-5.4`, `anthropic/claude-sonnet-4.6`, or a cheaper Qwen VL model. The validator should answer a strict checklist: "is the latch physically correct?", "did the handle/body change?", "is this just a mirrored latch?", "are screw holes/materials preserved?"

OpenRouter-specific prompt for latch repair:

```text
You are editing a product photo of a door lock mechanism. Edit only the masked
latch tongue area. Keep the rest of the image exactly unchanged.

The image has already been horizontally reversed to show the mechanism from the
opposite side. Replace the latch tongue so it is physically correct for this
new side: same size, same gray/metal material, same lighting, same position
through the face plate, but the bevel/curved face must be oriented like a real
non-mirrored door latch. Do not change the handle, lock body, screws, face
plate, thumb turn, background, crop, or any unmasked detail.
```

## Source list

- OpenRouter multimodal overview: https://openrouter.ai/docs/guides/overview/multimodal/overview
- OpenRouter image generation docs: https://openrouter.ai/docs/guides/overview/multimodal/image-generation
- OpenRouter Models API: https://openrouter.ai/api/v1/models
- OpenRouter Nano Banana: https://openrouter.ai/google/gemini-2.5-flash-image
- OpenRouter Nano Banana 2: https://openrouter.ai/google/gemini-3.1-flash-image-preview
- OpenRouter Nano Banana Pro: https://openrouter.ai/google/gemini-3-pro-image-preview
- OpenRouter GPT-5 Image: https://openrouter.ai/openai/gpt-5-image
- OpenRouter GPT-5 Image Mini: https://openrouter.ai/openai/gpt-5-image-mini
- OpenRouter GPT-5.4 Image 2: https://openrouter.ai/openai/gpt-5.4-image-2
- Gemini image generation/editing docs: https://ai.google.dev/gemini-api/docs/image-generation
- OpenAI images and vision docs: https://developers.openai.com/api/docs/guides/images-vision
- FLUX.1 Kontext official page: https://bfl.ai/models/flux-kontext
- FLUX.1 Kontext HF model card: https://huggingface.co/black-forest-labs/FLUX.1-Kontext-dev
- Zero123 GitHub: https://github.com/cvlab-columbia/zero123
- Zero-1-to-3 paper: https://arxiv.org/abs/2303.11328
- SyncDreamer GitHub: https://github.com/liuyuan-pal/SyncDreamer
- SyncDreamer paper: https://arxiv.org/abs/2309.03453
- Wonder3D GitHub: https://github.com/xxlong0/Wonder3D
- Wonder3D paper: https://arxiv.org/abs/2310.15008
- TripoSR GitHub: https://github.com/VAST-AI-Research/TripoSR
- TripoSR HF model card: https://huggingface.co/stabilityai/TripoSR
- Stable Fast 3D GitHub: https://github.com/Stability-AI/stable-fast-3d
- Stable Fast 3D HF model card: https://huggingface.co/stabilityai/stable-fast-3d
- SAM2 GitHub: https://github.com/facebookresearch/sam2
- Grounding DINO GitHub: https://github.com/IDEA-Research/GroundingDINO
- Depth Anything V2 GitHub: https://github.com/DepthAnything/Depth-Anything-V2
