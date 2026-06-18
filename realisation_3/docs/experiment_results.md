# Experiment Results

Date: 2026-06-17.

## User-Selected Direction

Primary path under test:

```text
mirror
-> precise geometric description
-> generation from the full mirrored photo
-> optional references for latch shape only
-> full photo output
-> optional critique and regeneration from the previous candidate
```

Mask/composite is not treated as the main solution in this round.

## Architecture Fixes Found During Testing

Two important setup issues were fixed before judging the approach:

1. `image_config.aspect_ratio` was previously forced to `1:1`.
   This can encourage full-scene reframe. New runs use
   `--image-aspect-ratio none`.

2. `input_0.png` is RGBA with transparency while `output_0.png` is RGB on white.
   The lab now flattens the mirrored input onto white before generation and
   validation. This prevents false "background changed to white" failures.

## Key Runs

### runs/4: no forced square aspect ratio, but transparent baseline

Best signal:

```text
02_precision_no_flat_prompt
```

The product composition was mostly preserved, but the latch became a thick
cuboid/deadbolt. Adding crop references caused zoom/copy behavior.

### runs/5: precision candidate loop

Flow:

```text
precision prompt
-> validation feedback
-> regenerate from previous candidate
```

Attempt 1 moved toward a shaped spring-latch family, but became too concave and
decorative. Attempt 2 regressed into a thick rectangular form.

Conclusion: critique feedback helps move geometry, but it is unstable and can
oscillate between "decorative curved object" and "rectangular block."

### runs/6: VLM spec text-only

Flow:

```text
VLM sees input_0/output_0/crop
-> writes target geometry
-> generator receives only mirrored image + text
```

This avoided reference-image zoom, but the generator still produced a cuboid
latch. The VLM spec was good, so the bottleneck is not only the description.

### runs/7: white-background corrected baseline

Tested:

```text
03_full_output_ref
08_precision_candidate_loop
09_vlm_spec_text_only
```

After flattening the transparent input onto white, the model preserved the full
photo much better.

Findings:

- `03_full_output_ref`: composition preserved, but latch became puzzle-like /
  bulbous.
- `08_precision_candidate_loop`: attempt 0 had correct location/orientation but
  exaggerated geometry; attempts then oscillated between blocky and flange-like.
- `09_vlm_spec_text_only`: composition preserved best, but latch became a
  cuboid/slab again.

### runs/8: full output reference + candidate loop

Attempt 0 preserved the photo and produced a shaped latch, but it was too
bulbous/puzzle-like. Attempts 1-2 drifted into full-scene regeneration.

Conclusion: using the previous candidate as the next base is not reliably safe.
It can correct a nuance, but it can also cause the model to abandon the original
composition.

## Current Verdict

Pure full-photo generation/editing is not yet reliable enough for this exact
industrial part edit.

It can now preserve the whole product reasonably well after:

```text
white-background flattening
+ no forced 1:1 aspect ratio
+ no crop reference during generation
```

But it does not reliably preserve the exact latch family:

```text
no refs/text only -> thick cuboid/deadbolt
full output ref -> puzzle/bulbous latch
candidate loop -> oscillates and can drift
crop ref -> often zooms/copies reference crop
```

## Best Current Full-Generation Candidate

The best family of results is:

```text
runs/7/input_0/03_full_output_ref/attempt_00
runs/7/input_0/08_precision_candidate_loop/attempt_00 or attempt_01
runs/8/input_0/11_full_output_ref_candidate_loop/attempt_00
```

None is final-quality. They are useful evidence that Gemini understands the
local task, but it does not obey the exact small-part geometry.

## Recommendation

If mask/composite is excluded, the next strongest full-photo experiment is not
more references. It is prompt simplification:

```text
Base image only
+ one full output_0 reference at most
+ no crop reference
+ no VLM long spec
+ short, strict latch-only correction
+ no "flat" repetition
+ no iterative retry unless the first candidate preserved the global image
```

If final quality matters more than staying purely generative, the evidence still
points toward a hybrid solution where deterministic geometry provides the latch
silhouette and the model is used only to render material/lighting.
