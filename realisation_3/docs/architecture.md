# Architecture

## Goal

Build a reproducible lab for testing latch-correction strategies without
touching `realisation_1` or `realisation_2`.

## Modules

```text
latch_lab/config.py          static input specs and run config
latch_lab/image_utils.py     image IO, crops, diffs, guide generation
latch_lab/openrouter_client.py OpenRouter request/response adapter
latch_lab/prompts.py         prompt ladder and validation prompts
latch_lab/pipeline.py        orchestration, logging, strategy execution
latch_lab/cli.py             command-line entrypoint
```

## Design Choices

- Strategies are data-driven objects, not hard-coded branches scattered through
  the runner.
- Every API call stores prompt, raw response, outputs, metadata, and visual
  debug sheets.
- The generator never gets silent hidden state; each reference image is captioned
  in prompt order.
- The validator inspects the full image plus latch crop and returns structured
  JSON.
- Numeric run directories are used for stable comparison.

## Current Strategy

The active route is not mask/composite. It tests whether the image model can
perform full-photo editing when we control:

- the geometric language;
- the exact reference set and image order;
- whether a VLM writes the target latch description first;
- whether a critique loop edits the previous candidate or restarts from the
  mirrored baseline;
- whether `image_config.aspect_ratio` is omitted instead of forcing a square.

## Non-Goals

- No production compositing as the main answer.
- No CAD/3D reconstruction yet.
- No paid multi-candidate explosion by default.
- No mutation of older realisation folders.
