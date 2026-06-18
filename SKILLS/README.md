# Skills Library

This directory is the canonical Markdown operating layer for reusable agent workflows in this vault.

`Agent Workflows Insights` can hold short principles and observations. Operational routing, checklists, stop conditions, and output contracts belong here, inside skill files.

To make a skill auto-discoverable by Codex later, move or copy the individual skill folder into `.agents/skills/` and add runner-specific metadata only if that environment requires it. Keep this directory as the curated Markdown source while the workflow is still evolving.

## Skill Index

| Skill | Role | Use When | Primary Output |
|---|---|---|---|
| `idea-pressure-test` | Root thinking mode | Stress-testing a product, architecture, business, research, or technical idea before implementation. | Verdict, assumptions, failure modes, alternatives, next evidence. |
| `idea-generation-flow` | Divergent thinking mode | Generating many ideas from observations, references, products, conversations, or research fragments. | Raw ideas, strongest candidates, failure modes, smallest tests. |
| `code-improvement-loop` | Root execution mode | Improving messy, risky, cross-cutting, or multi-step code areas after the direction is chosen. | Improvement brief, plan, verification, reusable learning. |
| `system-fit-check` | Preflight gate | Deciding where a non-trivial change belongs: code, skill, docs, hook, memory, runtime, bridge, eval, or one-off. | Short fit note: surface, compatibility, verification, risk. |
| `deep-research-brief` | Evidence module | Researching tools, standards, repos, papers, vendors, or current best practices. | Source-cited synthesis and recommendation. |
| `safe-refactor` | Structural discipline | Restructuring while behavior must remain stable. Often nested inside `code-improvement-loop`. | Behavior contract, staged refactor, verification notes. |
| `review-gate` | Final risk gate | Reviewing local changes, PR diffs, plans, or final work before declaring done. | Findings-first review with verdict and verification gaps. |

## Routing Rules

| User Intent / Mental Mode | Route |
|---|---|
| "сгенерируй идеи", "как придумать больше вариантов", "разгони тему", divergent exploration | `idea-generation-flow` |
| `/office-hours`, "прожарь идею", vague product/architecture direction | `idea-pressure-test` |
| "Как бы это легло в Codex?", durable workflow or agent behavior change | `system-fit-check` |
| `/goal`, `/loop`, "доведи до результата", multi-step implementation | `code-improvement-loop` |
| Architecture cleanup, module boundaries, long-term system shape | `system-fit-check` -> `code-improvement-loop` |
| Refactor, cleanup, move, extract, simplify while preserving behavior | `safe-refactor`, usually inside `code-improvement-loop` |
| Review, final check, PR/readiness check | `review-gate` |
| "research", "latest", "best", tools/papers/repos/standards, or external evidence may change the decision | `deep-research-brief` |

Do not keep a separate "thinking mode" note for these routes. The skill files are the source of truth.

## Skill Composition

The skills are not all equal peers:

- `idea-pressure-test` decides whether an idea is worth pursuing and what evidence is missing.
- `code-improvement-loop` executes selected work end to end.
- `system-fit-check` is a short preflight before durable changes.
- `deep-research-brief` is an evidence phase used standalone or inside idea/architecture work.
- `safe-refactor` is a behavior-preserving method used when the implementation step is structural.
- `review-gate` is the closeout pass for non-trivial work and the review mode when asked directly.

Typical chains:

```text
Vague idea:
idea-pressure-test -> deep-research-brief if evidence is missing -> next evidence or code-improvement-loop

Architecture change:
system-fit-check -> code-improvement-loop -> safe-refactor when structure changes -> review-gate

Implementation task:
system-fit-check if durable -> code-improvement-loop -> review-gate

Research task:
deep-research-brief -> idea-pressure-test if a decision is still unclear -> capture note
```

## Shared Thinking Protocol

Use this protocol inside complex skills:

1. **Frame**: restate the real outcome, not just the requested mechanism.
2. **Widen**: inspect the current system, alternatives, adjacent patterns, existing tools, and external references when they can change the decision.
3. **Challenge**: ask "why this path, and why not the obvious alternatives?"
4. **Choose**: pick the smallest strong next step and name the rejected options.
5. **Deepen**: focus on the selected path with enough context to execute safely.
6. **Verify**: prove the result with tests, checks, source evidence, screenshots, logs, or review.
7. **Capture**: save reusable learning as a skill, doc, memory, eval, hook, ADR, or note when it will matter again.

Main rule:

> Widen before deepening. The agent should first expand the solution space, then narrow to a concrete action.

## Research Gate

Use research when the decision depends on current or external evidence:

- tools, libraries, vendors, standards, papers, repositories, benchmarks, or best practices;
- competing architectures such as Deep Agents, Hermes-style agents, durable workflow systems, memory layers, and tool routers;
- recommendations that could cost meaningful time, money, or architectural commitment;
- claims that may be stale or unstable.

Do not browse for every local task. For stable repo facts, inspect the repo first. For unstable external facts, prefer primary sources and record what was checked.

## Skill Quality Bar

A good skill should include:

- a precise trigger description;
- operating rules;
- workflow steps;
- pressure questions or risk checks;
- stop conditions for uncertainty or high-impact ambiguity;
- an output contract;
- verification expectations;
- guidance on when to widen with external research;
- guidance on how it composes with other skills.

## Shared Rules

- Read the nearest applicable project instructions before acting.
- Treat `SKILL.md` files as operational instructions, not passive notes.
- Keep skills focused; compose them instead of merging unrelated workflows into one large skill.
- Prefer deterministic checks and cited evidence over vibe.
- Preserve protected files and existing user changes unless explicitly asked otherwise.
- When a workflow becomes stable and repetitive, move it from prose into scripts or hooks only if that improves reliability.
