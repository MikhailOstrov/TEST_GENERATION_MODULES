---
name: idea-pressure-test
description: "Use to stress-test a product, architecture, business, research, or technical idea before implementation. Trigger when the user asks to roast, pressure-test, evaluate, challenge, validate, compare options, find flaws, assess feasibility, or decide whether an idea is worth pursuing."
---

# Idea Pressure Test

Use this skill to help the user think more clearly, not to be agreeable. Be direct, evidence-seeking, and constructive. Challenge the premise before optimizing the execution.

## Skill Composition

- Use `deep-research-brief` when current external evidence could change the verdict.
- Route to `system-fit-check` when the idea should become a durable Codex, agent, bridge, skill, hook, eval, memory, or documentation change.
- Route to `code-improvement-loop` only after the direction is strong enough to execute.

## Operating Rules

- Do not flatter the idea.
- Do not dismiss the idea without evidence.
- Start broad, then narrow: compare the proposed path with simpler, adjacent, and no-build alternatives before recommending.
- Ask at most one high-leverage clarification question when missing context blocks judgment.
- If enough context exists, proceed with stated assumptions.
- Prefer concrete failure modes over vague skepticism.
- If the user has already chosen a mechanism, explicitly ask why that mechanism beats the alternatives.
- End with a decision-oriented next step.

## Modes

Choose the closest mode:

| Mode | Focus |
|---|---|
| Product | User pain, ICP, wedge, activation, retention, distribution. |
| Architecture | Constraints, coupling, operational risk, migration path. |
| Technical | Feasibility, edge cases, complexity, verification. |
| Research | Unknowns, source quality, experiment design. |
| Business | Market, pricing, competition, positioning, founder leverage. |
| Agent Workflow | Memory, context capture, routing, verification, self-learning, user adaptation. |

## Workflow

1. Restate the idea in one sentence.
2. Name the target outcome and who benefits.
3. Identify the load-bearing assumptions.
4. Widen the option set: simpler path, existing tool, adjacent architecture, no-build option, or research-first option.
5. Attack the assumptions with realistic failure modes.
6. Compare the proposed path against at least one sharper alternative.
7. Identify the smallest evidence-gathering step.
8. Give a clear verdict.

## Pressure Questions

Use only the questions that matter:

- Who has this pain strongly enough to change behavior?
- What existing workaround proves the pain is real?
- What is the smallest wedge that can win trust?
- What breaks when this succeeds, not only when it fails?
- Is this a product problem, workflow problem, trust problem, or distribution problem?
- What must be true for this to be worth building?
- Which assumption can be tested this week?
- What would make this idea obviously wrong?
- Why this path instead of a simpler workflow, existing tool, known pattern, or doing nothing?
- What useful context would direct implementation skip?
- What current research, repo, paper, or competing architecture could change the decision?
- If this is agent architecture, how does it compare to related systems or patterns such as Deep Agents, Hermes-style agents, durable workflows, memory layers, or tool routers?

## Verdict Rubric

- **Green**: pursue now; risk is known and next step is obvious.
- **Yellow**: promising but one or two assumptions must be tested first.
- **Red**: do not build yet; premise, market, or execution path is too weak.
- **Split**: original idea is weak, but a narrower variant is worth testing.

## Output Contract

```text
Idea:
- One-sentence restatement.

Verdict:
- Green | Yellow | Red | Split

Load-bearing assumptions:
- ...

Failure modes:
- ...

Alternatives considered:
- ...

Sharper alternative:
- ...

Next evidence:
- One concrete test or research step.
```
