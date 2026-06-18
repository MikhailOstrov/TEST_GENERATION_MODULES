# Research And Result Notes

Date: 2026-06-17.

## OpenRouter Models Checked

Source checked:

```text
https://openrouter.ai/api/v1/models?output_modalities=image
```

Relevant candidates from the current model list:

```text
openai/gpt-5.4-image-2
openai/gpt-5-image
openai/gpt-5-image-mini
google/gemini-3-pro-image-preview
google/gemini-3.1-flash-image-preview
google/gemini-2.5-flash-image
black-forest-labs/flux.2-pro
black-forest-labs/flux.2-max
black-forest-labs/flux.2-flex
bytedance-seed/seedream-4.5
recraft/recraft-v4.1-pro
sourceful/riverflow-v2.5-pro
```

Chosen for the actual prompt-flow test:

```text
openai/gpt-5.4-image-2
google/gemini-3-pro-image-preview
```

Why:

- both accept image + text and can return image + text;
- both are suitable for instruction-heavy image editing;
- GPT Image 2 is expected to preserve composition better;
- Gemini was already a strong baseline and sometimes follows latch shape better.

## Tested Flow

```text
input image
-> resize
-> mirror horizontally
-> VLM target latch specification
-> full-frame image regeneration from that specification
```

Modes:

```text
no_refs
with_example_refs
```

`with_example_refs` passes:

```text
input_0.png
output_0.png
output_0 latch crop
```

The reference images are used only to infer the latch correction logic.

## Results

### Run 1: input_0, GPT Image 2, no_refs

Artifacts:

```text
runs/1/input_0/debug_sheet.png
runs/1/input_0/03_analysis_no_refs/target_latch_spec.txt
```

Finding:

The VLM analysis guessed a standard sloped spring latch and explicitly rejected
the scalloped/crescent shape. The generated image followed that wrong spec.

Conclusion:

No-reference deep analysis is not enough. It can be confidently wrong.

### Run 2: input_0, with references, GPT Image 2 and Gemini

Artifacts:

```text
runs/2/input_0/debug_sheet.png
runs/2/input_0/03_analysis_with_example_refs/target_latch_spec.txt
```

Finding:

The target spec became much better. It described:

- flat camera-facing side;
- root scallops;
- rightward protrusion;
- satin silver material;
- no cuboid/deadbolt.

GPT Image 2:

- preserved the product frame better;
- still generated a blocky latch.

Gemini:

- generated a latch closer to the desired scalloped shape;
- redrew/reframed the full image heavily.

### Run 3: input_1..3, with references, GPT Image 2

Artifacts:

```text
runs/3/input_1/debug_sheet.png
runs/3/input_2/debug_sheet.png
runs/3/input_3/debug_sheet.png
```

Findings:

- `input_1`: analysis preserved rectangular latch family, but generation shifted
  the whole product and invalidated crop alignment.
- `input_2`: analysis preserved the small pale/brass latch family, but generation
  shifted/reframed the product.
- `input_3`: analysis preserved white curved latch family; generated result is
  visually closer, but still not a strict local correction.

### Run 4: input_0, GPT Image 2, critique-repair loop

Artifacts:

```text
runs/4/input_0/04_generate_with_example_refs_openai__gpt-5.4-image-2/attempts_sheet.png
```

Result:

- `max_attempts=3` ran fully.
- The validator produced useful geometry-specific feedback:
  flat visible plane, thinner free edge, root scallops, hidden rear-side bevel.
- GPT Image 2 did not converge. It continued to make the latch read as a thick
  flat plate/cuboid and did not satisfy validation.

### Run 5: input_0, Gemini Image Pro, critique-repair loop

Artifacts:

```text
runs/5/input_0/04_generate_with_example_refs_google__gemini-3-pro-image-preview/attempts_sheet.png
```

Result:

- Gemini attempt 0 produced the best latch geometry of this experiment.
- VLM validation considered the latch itself acceptable.
- Auto-validation still rejected the candidate because the full-image pixel diff
  was extremely high (`changed_channel_ratio` around `0.99`), meaning the full
  product image was redrawn rather than locally corrected.
- Later attempts did not improve; they drifted in global composition and/or
  latch geometry.

### Run 6: input_0, Gemini Image Pro, critique-repair loop after feedback fix

Artifacts:

```text
runs/6/input_0/04_generate_with_example_refs_google__gemini-3-pro-image-preview/attempts_sheet.png
```

Result:

- The feedback logic was changed so that if VLM accepts latch geometry but pixel
  diff is too high, the next prompt focuses on preserving global composition.
- Attempt 1 reduced pixel diff compared with the usual Gemini redraw, but broke
  the object/crop enough that validation still failed.
- Attempt 2 recovered a strong latch shape, but still changed faceplate details
  and had very high pixel diff.
- Conclusion stayed the same: the loop can identify what is wrong, but
  full-frame generation cannot reliably perform the local edit.

### Run 7: direct full output_0 reference, Gemini Image Pro

Artifacts:

```text
runs/7/comparison_sheet.png
runs/7/latch_crop_sheet.png
runs/7/03_00_direct_full_ref_google__gemini-3-pro-image-preview/prompt.txt
runs/7/03_01_plain_gemini_style_google__gemini-3-pro-image-preview/prompt.txt
```

Purpose:

```text
mirrored input_0
+ full output_0 reference
+ prompt
-> full-frame generation
```

This test intentionally skipped VLM analysis, crop references, masks, and the
repair loop.

Findings:

- `direct_full_ref` over-followed generic product-edit behavior: the scene was
  heavily redrawn and the latch became a thick rectangular block.
- `plain_gemini_style` copied the full reference composition more strongly, but
  still simplified the latch into a cuboid-like protruding block.
- Both variants had `changed_channel_ratio` around `0.997-0.999`, so neither
  behaved like a local edit.

Conclusion:

Full `output_0` reference alone is not enough. The model sees the global product
and the desired pose, but the latch is a small local detail; the prompt wording
still dominates the local geometry. In particular, repeated emphasis on "flat"
pushes Gemini toward a rectangular slab/deadbolt interpretation.

### Run 8: full before/after pair input_0 -> output_0, Gemini Image Pro

Artifacts:

```text
runs/8/comparison_sheet.png
runs/8/latch_crop_sheet.png
runs/8/03_00_pair_before_after_google__gemini-3-pro-image-preview/prompt.txt
runs/8/03_01_pair_shape_no_flat_word_google__gemini-3-pro-image-preview/prompt.txt
```

Purpose:

```text
mirrored input_0
+ full input_0 before-reference
+ full output_0 after-reference
+ prompt
-> full-frame generation
```

Findings:

- `pair_before_after` did not preserve the current composition. It copied a new
  handle/pose family and produced an invalid full product image.
- `pair_shape_no_flat_word` was the most informative direct prompt test. By
  avoiding the word "flat" and describing a "smooth main face", "crescent-like
  root cutouts", "subtle thickness", and "curved/sloped transition", Gemini
  generated a latch much closer to the desired shape.
- Even the best variant still redrew the full product and changed surrounding
  geometry, so it is not final-output safe.

Conclusion:

The problem is partly our prompt language. "Flat side" is visually correct for
the desired side of the latch, but as a generation instruction it is too coarse:
the model often resolves it as "make a flat rectangular block." Better wording
is:

```text
smooth satin-silver main face
thin spring-latch family
crescent-like root cutouts
rounded outer edges
subtle thickness
curved/sloped transition into the faceplate slot
not a deadbolt, cuboid, slab, or rectangular plate
```

However, the remaining blocker is still geometric control. The full-image
before/after reference helps the model understand the task, but it does not
force exact local shape or preserve the untouched pixels.

## Overall Verdict

The user's hypothesis is partially correct:

```text
better prompt + deep latch description improves the desired shape
```

But the final blocker is not only prompt quality:

```text
full-frame image models still redraw/reframe too much
```

Best practical use:

```text
VLM detailed latch specification -> feed into deterministic/2.5D renderer
```

Prompt-only generation can remain a research fallback, but it should not be the
main production method for a task that requires exact product-photo geometry.

The critique-repair loop is still valuable as an evaluator and prompt improver,
but the generator needs either a strict inpainting model, a local edit mask that
is actually respected, or deterministic geometry/compositing underneath it.
