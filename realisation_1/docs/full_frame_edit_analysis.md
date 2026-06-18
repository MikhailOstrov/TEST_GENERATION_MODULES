# Full-Frame Edit Analysis

Runs:

```text
runs/22
runs/23
```

Purpose: test whether a full-frame image-edit prompt can fix the mirrored latch
tongue better than crop-local editing.

## Run 22

Input:

```text
../test_work/photos/input_0.png
```

Reference:

```text
../test_work/photos/output_0.png
```

Variants:

```text
00_no_reference
01_with_output0_reference
```

Artifacts:

```text
runs/22/debug_sheet.png
runs/22/04_latch_crops/mirrored.png
runs/22/04_latch_crops/no_reference.png
runs/22/04_latch_crops/with_output0_reference.png
```

Observation:

- The model understood the semantic direction better than crop-local editing.
- It converted the mirrored curved latch into a more plausible rectangular
  protruding latch.
- The result is still physically generic/blocky and does not match the exact
  target latch shape from `output_0.png`.
- The whole image was redrawn. `changed_channel_ratio` is about `0.97`, so this
  is not a local retouch.

## Run 23

Variant:

```text
masked_full_frame_with_reference
```

Artifacts:

```text
runs/23/debug_sheet.png
runs/23/04_latch_crops/masked_full_frame_with_reference.png
```

Observation:

- The full-size mask did not make Gemini/OpenRouter behave like strict
  inpainting.
- The whole frame was still redrawn, with `changed_channel_ratio` about `0.97`.
- The latch shape became closer to a solid protruding block, but gained wrong
  extra cuts and still looks like generated geometry.

## Verdict

Full-frame prompting is useful as a semantic probe: it shows that the model can
understand "this latch side is wrong" better when it sees the full mechanism.

It is not good enough as the production method because:

- it redraws the entire product;
- it does not preserve transparent/product-photo pixels;
- the latch shape remains generic;
- masks are not honored strictly enough by the current OpenRouter/Gemini path.

Best use:

```text
full-frame prompt -> visual/reference probe only
slot-aware CAD/2.5D renderer -> production geometry
strict inpainting model -> optional seam/material cleanup
```
