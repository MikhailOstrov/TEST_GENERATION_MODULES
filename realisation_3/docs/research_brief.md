# Research Brief

Date checked: 2026-06-17.

## Decision

Find a path that can correct the mirrored latch tongue while preserving product
composition and image quality.

## Current Evidence

OpenRouter supports image generation through Chat Completions / Responses and
lets us discover image-output models through `output_modalities=image`. For
Gemini-style models the docs show `modalities: ["image", "text"]`; image size
and aspect ratio can be passed through `image_config`.

Google's Gemini image docs matter because `output_0` is reported to be Gemini
generated. Gemini 3 image models are described as strong for complex,
multi-turn image creation and modification. They support high-resolution output,
thinking mode, and multiple reference images. The docs also recommend iterative
refinement, step-by-step instructions, and narrative prompts instead of keyword
lists.

OpenAI's image docs are useful as a contrast case: image edits and masks are
available, but the docs explicitly say GPT Image mask following is
prompt-guided and not exact. This supports the same practical conclusion we saw
locally: text/masks help, but exact small-part geometry needs visual guidance or
post-processing.

## Working Hypothesis

The previous prompts over-weighted the phrase "flat side". Visually, the desired
side is indeed a smooth camera-facing metal face. But as a generation
instruction, "flat" biases the model toward a rectangular slab / cuboid /
deadbolt.

Better vocabulary:

```text
thin spring-latch tongue
smooth satin-silver main face
crescent-like root cutouts
rounded outer edges
subtle thickness
curved/sloped transition into the faceplate slot
not a deadbolt, cuboid, slab, or rectangular plate
```

## Recommended Experiment Ladder

| Step | Purpose | Pass Signal | Fail Signal |
|---|---|---|---|
| Simple prompt | Baseline | Any correct orientation | Generic block/cuboid |
| Precision prompt | Test wording | Better spring-latch shape | Still slab-like |
| References | Test full/crop refs | Uses output_0 shape | Copies composition or ignores small detail |
| VLM spec | Test analysis-before-generation | Better geometric description | Spec says right thing but generator fails |
| Before/after refs | Test whether the model learns `input_0 -> output_0` transformation | Correct latch without copying composition | Copies reference pose/background |
| VLM spec | Test analysis-before-generation | Better geometric description | Spec says right thing but generator fails |
| Critique loop | Test correction convergence on previous candidate | Later attempt fixes concrete issue | Model drifts or repeats same shape |

## Important Local Finding

The earlier request used `image_config.aspect_ratio = "1:1"` even when the
mirrored input was not square. This can itself encourage full-scene reframe or
redraw. The new lab lets `aspect_ratio` be omitted via
`--image-aspect-ratio none`.

Another important local issue: `input_0.png` is RGBA with transparency, while
`output_0.png` is RGB on a white background. If the transparent input is sent
directly, visual tools and validators can interpret it as black while Gemini
returns white, creating a false "background changed" failure. The lab now
flattens transparent inputs onto white before mirroring/generation/validation.

## Sources

- OpenRouter Image Generation docs:
  https://openrouter.ai/docs/guides/overview/multimodal/image-generation
- Google Gemini image generation docs:
  https://ai.google.dev/gemini-api/docs/image-generation
- OpenAI image generation/editing docs:
  https://developers.openai.com/api/docs/guides/image-generation
