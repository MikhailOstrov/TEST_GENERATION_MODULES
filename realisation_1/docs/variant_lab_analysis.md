# Variant Lab Analysis

Run:

```text
runs/variant_lab_20260617_155602
```

Purpose: compare solution families on `input_0..3` while keeping localization
fixed with manual benchmark boxes. This isolates latch rendering quality from
VLM/detector quality.

## Tested Local Variants

Each input has a `debug_sheet.png`:

```text
runs/variant_lab_20260617_155602/input_0/debug_sheet.png
runs/variant_lab_20260617_155602/input_1/debug_sheet.png
runs/variant_lab_20260617_155602/input_2/debug_sheet.png
runs/variant_lab_20260617_155602/input_3/debug_sheet.png
```

Variants:

```text
00_plain_mirror_baseline
01_reference_warp
02_vector_planes
03_cad_proxy
04_cad_proxy_notched
```

## Observations

### Prompt/Image-Edit Path

Evidence:

```text
runs/18
runs/19
runs/21
```

Result: rejected.

The model does generate pixels, but does not reliably generate physically
correct latch geometry. With `output_0.png` as shape reference (`runs/21`), it
moved away from a plain mirror, but produced a blocky, implausible latch.

Verdict: not enough as the core solution. It may still be useful later as a
seam-cleanup stage after deterministic geometry.

### Reference Warp

Result: poor.

It can only work when the target image has the same latch family, viewpoint,
and visible side as the reference. On `input_1` and `input_2` it is clearly the
wrong object family. On `input_0` and `input_3` it still copies too much crop
composition and creates framed/pasted artifacts.

Verdict: useful as a debug/reference source, not as a universal production
method.

### 2D Vector Planes

Result: geometrically controllable but visually too flat.

The method proves that explicit geometry is predictable and cheap. It fails
because the current renderer lacks believable bevels, contact shadow, material
projection, and slot-aware placement.

Verdict: useful as a scaffold and debug overlay. Needs a better material/shadow
model before it can be final.

### 2.5D / CAD Proxy

Result: best direction, but prototype is still synthetic.

Strengths:

- explicit orientation;
- explicit front/side/bevel planes;
- no dependency on prompt interpretation;
- can switch profiles for `curved_spring_latch`, `rectangular_bolt`, and
  `small_rectangular_latch`;
- material can be sampled from the current product.

Weaknesses in the prototype:

- proportions are too generic;
- mask/bbox must be slot-aware, not just latch-box-aware;
- material still reads like flat paint/plastic on some inputs;
- seam/shadow needs a final cleanup pass.

Verdict: strongest foundation. This is the path to continue.

### Full 3D / Image-to-3D

This is plausible for creating reusable latch templates, but risky as a direct
per-image patch generator:

- the latch is a small partial object, not an isolated object;
- image-to-3D models tend to generate full objects, not precise visible patch
  geometry;
- alignment back into the lock slot is still our responsibility;
- texture/material still needs projection from the product image.

Verdict: useful only as an offline template generator. The production runtime
should still use explicit 2.5D/CAD placement and rendering.

Relevant model families:

- TripoSR reconstructs a 3D asset from a single image and is lightweight enough
  for experiments, but the input must be an isolated object.
  Source: https://github.com/VAST-AI-Research/TripoSR
- Stable Fast 3D generates a textured UV-unwrapped mesh from a single object
  image; this is more useful for making reusable latch templates than for
  editing a tiny embedded latch region directly.
  Source: https://huggingface.co/stabilityai/stable-fast-3d
- TRELLIS supports image-conditioned 3D asset generation and local 3D editing,
  but it expects a heavier Linux/CUDA setup and still needs precise 2D
  re-projection into our photo.
  Source: https://github.com/microsoft/TRELLIS

## Model-Based Options To Test Separately

These require a separate GPU/diffusion setup or provider integration:

- PowerPaint: shape-guided object inpainting and ControlNet integration.
  Source: https://github.com/open-mmlab/PowerPaint
- BrushNet: plug-and-play diffusion inpainting with dense masked-image control.
  Source: https://github.com/TencentARC/BrushNet
- FLUX.1 Fill: strong inpainting/outpainting, but the model card warns about
  prompt mismatch, color shifts, and edge artifacts.
  Source: https://huggingface.co/black-forest-labs/FLUX.1-Fill-dev
- AnyDoor-like object insertion: interesting for reference object placement,
  but likely overkill and still needs exact alignment/masking.
  Source: https://damo-vilab.github.io/AnyDoor-Page/

The next AI test should not be another plain Gemini edit. It should be:

```text
CAD/shape guide + mask + inpainting model with Canny/Depth/shape control
```

## Recommended Direction

Continue with a slot-aware 2.5D/CAD renderer:

```text
VLM/detector finds latch slot and latch type
-> keypoints: slot root, protrusion direction, visible front plane, side plane
-> render explicit latch mesh/proxy
-> project sampled metal/plastic texture
-> add contact shadow
-> composite through precise mask
-> optional inpainting only for seams
```

Why:

- prompt-only generation already failed;
- reference warp is not flexible enough;
- vector/CAD is the only path where wrong orientation can be made impossible;
- all four inputs show different latch/material families, so the solution needs
  a profile/classifier, not one fixed reference image.

## Immediate Next Implementation Plan

1. Replace manual benchmark boxes with VLM/detector keypoints:
   `slot_root`, `latch_tip`, `faceplate_edge`, `latch_type`.
2. Implement `LatchProfile`:
   `curved_spring_latch`, `rectangular_bolt`, `small_rectangular_latch`.
3. Improve CAD proxy:
   rounded bevels, notches only for curved latch, perspective-aware side plane.
4. Improve material:
   sample from original latch/faceplate, brushed direction estimate, color
   matching per plane.
5. Add seam cleanup:
   deterministic blur/shadow first, controlled inpainting only if available.
