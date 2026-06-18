# Prompt Lab Analysis

Runs:

```text
runs/24
runs/25
runs/26
```

Combined crop sheet:

```text
runs/prompt_lab_latch_crop_sheet.png
```

## What Was Tested

### Input 0 Sweep

`input_0` has the known target example `output_0`, so it was used for prompt
comparison:

```text
runs/24/input_0/debug_sheet.png
```

Prompts:

```text
strict_reference_shape
preserve_silhouette_surface_turn
two_stage_blueprint_reference
```

The reference was no longer the whole `output_0`; the experiment passed a
tight crop of the correct latch:

```text
runs/24/00_reference/reference_latch_crop.png
```

A VLM description was generated from that crop:

```text
runs/24/00_reference/reference_latch_spec.txt
```

### Other Inputs

Additional checks:

```text
runs/24/input_1/debug_sheet.png
runs/24/input_2/debug_sheet.png
runs/25/input_3/debug_sheet.png
runs/26/input_3/debug_sheet.png
```

## Findings

### Prompting Does Matter

The earlier prompt was too generic. It asked for a physically plausible reverse
side latch, so the model generated a plausible but wrong rectangular/deadbolt
style part.

`two_stage_blueprint_reference` is much better on `input_0`: it describes the
target latch as a thin spring-latch tongue with top/bottom crescent cutouts,
a broad front face, and a narrow rounded free-end bevel. This produced the
closest generated shape so far.

### The Best Prompt Pattern

Best-performing structure:

```text
1. Send a tight crop reference of the correct latch shape.
2. Ask a VLM/text pass to describe the latch geometry.
3. Feed that description into the image edit prompt as a blueprint.
4. Explicitly state orientation:
   root stays in the same faceplate slot;
   protrusion direction stays unchanged;
   broad flatter face must face the camera;
   narrow bevel belongs on the free outer tip;
   crescent cutouts stay near the root.
5. Add hard negatives:
   no deadbolt;
   no cuboid brick;
   no oversized block;
   no extra grooves/cuts;
   no copied surrounding lock.
```

### What Still Fails

Even with better prompting, Gemini/OpenRouter still redraws nearly the whole
frame. The full-image diff stays very high, around `0.95-0.97` changed channel
ratio. That means the model may solve the latch shape, but it is not preserving
the product image as a strict retouch.

The prompt also does not generalize perfectly:

- On `input_0`, `two_stage_blueprint_reference` is good.
- On `input_1`, preserve-family prompting gives a plausible rectangular bolt,
  but the whole image is still regenerated.
- On `input_2`, the model mostly preserves a small pale latch, but this is a
  weak/small-object case.
- On `input_3`, strict reference prompting overpowers the actual white curved
  latch and turns it into a metallic block. Preserve-silhouette prompting also
  drifts toward a cuboid.

## Updated Verdict

The problem is partly prompt-related: better prompts can fix the shape on the
main example.

But prompting alone is not enough for the final tool:

- it cannot guarantee pixel preservation;
- it cannot reliably respect the mask;
- it can change latch family on other inputs;
- it can still hallucinate cuboid/deadbolt shapes.

Recommended use:

```text
Use two_stage_blueprint_reference as the best generative fallback/probe.
Do not use it as the production final compositor.
Use slot-aware 2.5D/CAD for geometry, then optionally use controlled inpainting
only for texture/seams.
```
