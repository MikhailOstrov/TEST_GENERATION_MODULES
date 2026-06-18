---
name: idea-generation-flow
description: "Use when the user wants to generate more ideas, combine concepts, widen thinking, or turn a stream of inputs into product, agent, learning, or research directions."
---

# Idea Generation Flow

Use this as a short thinking prompt for yourself or with Codex.

```text
observation -> transfer -> distortion -> combination -> check
```

## Flow

1. **Observation** - catch the concrete thing that hooked attention.
   - What exactly did I notice?
   - Is it a feature, pattern, metaphor, failure mode, workflow, or status model?

2. **Transfer** - move it into another domain.
   - What if this applied to memory, learning, agent behavior, product UX, or personal growth?
   - What is the same structure under a different surface?

3. **Distortion** - bend the idea on purpose.
   - Make it smaller, larger, automatic, manual, social, private, time-based, score-based, or reversible.
   - Ask: how would this become worse, noisy, fake-progress, or annoying? Then invert the answer.

4. **Combination** - collide it with a second concept.
   - Use the formula: `X as Y`.
   - Examples: `learning as test coverage`, `memory as git history`, `Obsidian as RPG progress`, `agent as mentor`, `thinking as CI pipeline`.

5. **Check** - select only ideas that can create evidence.
   - What prediction does this idea make?
   - What would prove it useful?
   - What is the smallest version I can test?

## Codex Prompt

```text
Help me generate ideas around this topic: <topic>.

Use this flow:
1. Observation: name the concrete pattern or feature.
2. Transfer: apply it to memory, learning, agent behavior, product UX, and personal growth.
3. Distortion: make it smaller/larger/automatic/manual/social/private/time-based/score-based, then invert likely failure modes.
4. Combination: create "X as Y" analogies.
5. Check: keep only ideas with a possible evidence test.

Output:
- 20 raw ideas.
- 5 strongest ideas.
- For each strong idea: why it matters, failure mode, smallest test.
```

## Rule

Quantity first, selection second. Do not try to produce one perfect idea at the start.
