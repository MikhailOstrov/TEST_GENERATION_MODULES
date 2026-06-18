---
name: code-improvement-loop
description: "Use for deep code quality improvements that need structured analysis before edits: architecture cleanup, reliability improvements, performance work, messy modules, cross-cutting concerns, technical debt, unclear failure modes, or multi-step implementation plans."
---

# Code Improvement Loop

Use this skill when the problem is larger than a local patch. Treat improvement work as a small engineering harness: define the task, select context, plan, implement, verify, and capture reusable learning.

## Skill Composition

- Use `system-fit-check` first when the change may become a durable workflow, skill, hook, runtime behavior, bridge behavior, eval, memory, or documentation rule.
- Use `deep-research-brief` as an evidence phase when current tools, papers, repositories, standards, or competing architectures could change the plan.
- Use `safe-refactor` inside this loop when the chosen implementation is structural and behavior must stay stable.
- Use `review-gate` before declaring non-trivial work complete.

## Operating Rules

- Start from the user's concrete outcome, not a generic cleanup instinct.
- Keep context deliberate; more files are not automatically better.
- Explain the system before changing it when the task is architectural, cross-cutting, or unclear.
- Map contracts before changing implementations.
- Widen before deepening: compare the local patch, structural change, no-change path, and relevant existing patterns before choosing.
- Prefer reversible steps with verification after meaningful changes.
- Keep unrelated refactors out of the diff.
- Capture any new recurring rule as a future skill, hook, ADR, or local doc update.

## Workflow

### 1. Frame the Outcome

Write a short outcome statement:

```text
Outcome:
- User-visible or developer-visible problem:
- Done when:
- Non-goals:
```

### 2. Explain the System

Build a compact map before editing:

- entrypoints and user-visible flows;
- main modules and ownership boundaries;
- data flow and failure flow;
- tests, fixtures, generated files, and docs;
- unclear areas and assumptions.

For agent/runtime/architecture work, compare the local shape with relevant neighboring systems, known patterns, or current tools when that could change the implementation choice. Do not research reflexively; research when the decision depends on current external evidence.

### 3. Map Contracts

Identify affected contracts before editing:

- public APIs and schemas;
- database tables, migrations, and data invariants;
- background jobs, workflows, queues, and retries;
- auth, permissions, and tenant boundaries;
- UI flows and state transitions;
- tests, evals, fixtures, generated files, and docs.

### 4. Set the Context Budget

Read enough to make the change safely:

- changed area;
- direct callers and callees;
- local tests and fixtures;
- relevant architecture or package instructions.

Avoid loading broad unrelated context unless a real dependency appears.

### 5. Widen Before Deepening

Before committing to a plan, compare options:

| Option | Upside | Risk | Evidence Needed |
|---|---|---|---|
| Local patch | | | |
| Structural change | | | |
| Existing helper/pattern/tool | | | |
| No change / defer | | | |

Delete rows that do not apply. Name the selected option and why the rejected options are weaker.

### 6. Build a Risk Register

Use this compact table:

| Risk | Evidence Needed | Mitigation |
|---|---|---|
| Correctness | | |
| Security / permissions | | |
| Data / migrations | | |
| Concurrency / retries | | |
| API / contracts | | |
| Verification gap | | |

Delete rows that do not apply.

### 7. Plan Small Steps

Plan only the next useful sequence:

1. smallest implementation step;
2. verification for that step;
3. next step only if verification passes.

If the plan is longer than five steps, split the task.

### 8. Implement

- Follow existing style, helpers, and package boundaries.
- Add abstractions only when they remove real complexity or match an established local pattern.
- Prefer typed boundaries and explicit data shapes.
- Keep comments rare and useful.

### 9. Verify

Run the most relevant checks available:

- focused unit/integration tests;
- type checking and linting;
- migration checks;
- API/schema validation;
- manual walkthrough for user-facing flows;
- review gate for the final diff.

If checks cannot run, explain why and state the residual risk.

### 10. Capture Learning

At the end, note whether the work revealed:

- a repeated failure mode;
- a missing project rule;
- a candidate hook/script;
- a future ADR;
- a useful test/eval gap.

## Output Contract

```text
Improvement Brief:
- Outcome:
- System map:
- Contracts touched:
- Alternatives considered:
- Risks:
- Plan:
- Verification:
- Reusable learning:
```
