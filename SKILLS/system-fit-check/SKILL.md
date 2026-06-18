---
name: system-fit-check
description: "Use before non-trivial code, design, workflow, automation, skill, hook, MCP/tool, agent, or documentation changes to decide where the change belongs in a Codex-compatible system. Helps answer whether something should live in code, AGENTS instructions, a skill, a hook, a subagent, an ADR, docs, or an external tool."
---

# System Fit Check

Use this skill as a short checkpoint before making durable changes. The goal is to keep work understandable to future agents and compatible with the surrounding system.

## Skill Composition

Use this skill before durable changes, then route to the smallest correct surface: `idea-pressure-test` for unclear direction, `code-improvement-loop` for execution, `safe-refactor` for structural behavior-preserving work, `deep-research-brief` for unstable external evidence, or documentation when no code belongs.

## Operating Rules

- Keep this check lightweight unless the change is architectural.
- Do not block tiny edits with ceremony.
- Prefer the narrowest durable surface that future agents can discover.
- Avoid turning unstable judgment into rigid automation too early.
- If the repository has explicit architecture principles, treat them as compatibility constraints.

## Codex Fit Question

For non-trivial work, ask:

> Как бы это легло в Codex?
>
> How would this land in Codex?

Answer briefly:

- Would this improve the way Codex works in this repo, or only add local noise?
- Should this become a reusable skill, runtime feature, bridge behavior, documentation, memory, eval, hook, or one-off action?
- What would make the change inspectable and easy to verify later?
- What is the smallest implementation that preserves future flexibility?

## Surface Decision

Choose the home for the change:

| Surface | Use When |
|---|---|
| Code | Behavior belongs in the product/runtime and can be tested. |
| Tests/evals | Expected behavior needs executable proof. |
| `AGENTS.md` or local instructions | Durable, broad project rule needed by every agent. |
| Skill | Repeated workflow, checklist, or domain procedure. |
| Hook/script | Deterministic enforcement is stable and worth automating. |
| Subagent | Read-heavy independent analysis or review. |
| ADR | Architectural decision, tradeoff, or change to protected canon. |
| Docs | Human-facing explanation or operational runbook. |
| External tool | Specialized capability is better maintained outside the repo. |

## Check Questions

1. Will another agent understand this from the repo context alone?
2. Is the change discoverable at the moment it is needed?
3. Is the instruction too broad for a skill or too specific for global project guidance?
4. Can the behavior be verified deterministically?
5. Does the change preserve local architecture and security invariants?
6. Does it add a new abstraction before the need is proven?
7. Is there a smaller reversible step?
8. If this becomes a skill, is its trigger description precise enough?
9. If this becomes a hook/script, has the workflow stabilized?
10. What should future Codex instances do differently because of this?

## Project-Invariant Pass

When working in Mary v3, explicitly check:

- agent = DB row, not container-per-user/chat;
- `org_id` and RLS on tenant data;
- scope from trusted auth context, not tool args;
- tool-handler as the security choke point;
- idempotency for side effects;
- Temporal durability for runs and tools;
- live vs pinned config semantics;
- Services Plane separated from agent runtime;
- protected architecture, research, contract, and test surfaces.

## Output Contract

For non-trivial work, produce this before editing:

```text
System-fit note:
- Surface:
- Compatibility:
- Verification:
- Risk:
- Reusable artifact:
```

Keep the note under ten lines unless the user asked for architecture planning.
