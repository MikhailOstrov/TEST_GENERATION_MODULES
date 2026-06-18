---
name: safe-refactor
description: "Use when restructuring, renaming, extracting, moving, simplifying, or de-duplicating code while preserving behavior. Applies to cleanup, modularization, dependency inversion, abstraction repair, large migrations broken into steps, and any refactor where behavior must stay stable."
---

# Safe Refactor

Use this skill to change structure without silently changing behavior. Refactoring is a sequence of small, behavior-preserving transformations with verification between meaningful steps.

## Skill Composition

Use this skill standalone for small isolated refactors. For larger or cross-cutting work, run it inside `code-improvement-loop`, then close with `review-gate`.

## Operating Rules

- Separate behavior changes from refactors. If behavior must change, name that as a feature or bug fix first.
- Work in the smallest useful slice.
- Challenge the refactor before doing it: why this structural change, why now, and why not a smaller local fix?
- Prefer existing project patterns and helpers over new abstractions.
- Preserve public contracts unless the user explicitly requested a breaking change.
- Do not edit protected contract or architecture artifacts unless the project rules allow it.
- Stop when verification becomes uncertain; do not continue refactoring on hope.

## Preflight

1. State the behavior that must remain unchanged.
2. Identify the smallest boundary to refactor: function, class, module, package, workflow, or API.
3. Compare the refactor with no change, a local patch, moving code, extracting a helper, or introducing a boundary.
4. Read callers, callees, tests, and configuration needed to understand that boundary.
5. Check the working tree so unrelated user changes are not overwritten.
6. Select verification: existing tests, focused commands, type checks, golden fixtures, manual reasoning, or characterization tests.

## Refactor Ladder

Use the lowest-risk step that solves the current problem:

1. Rename for clarity.
2. Inline misleading wrappers.
3. Extract a local helper only after duplication or complexity is visible.
4. Move code without changing logic.
5. Introduce an adapter or boundary only when callers need decoupling.
6. Use branch-by-abstraction for large replacements.
7. Use strangler-style migration when replacing a subsystem gradually.

After each meaningful step:

- run focused verification when practical;
- inspect the diff for accidental behavior changes;
- keep or revert the step based on evidence.

## Wrong Abstraction Protocol

When an abstraction has become harder to use than the duplicated code it replaced:

1. Stop adding parameters, flags, conditionals, or special cases.
2. Inline or split the abstraction at the call sites that need different behavior.
3. Reintroduce duplication temporarily if that reveals the true shape of the problem.
4. Re-extract only after the new common behavior is obvious.

## Large Refactors

For large changes, produce a staged plan:

```text
Refactor Plan:
- Behavior contract:
- Boundary:
- Alternatives rejected:
- Step 1:
- Step 2:
- Verification after each step:
- Rollback point:
```

Prefer completing one safe stage over beginning many overlapping stages.

## Stop Conditions

Stop and ask for direction, or switch to a planning mode, when:

- a public contract needs to change;
- verification cannot distinguish refactor from behavior change;
- the refactor requires touching protected files;
- unrelated cleanup is tempting but not necessary;
- the change crosses ownership or package boundaries without a clear seam.

## Final Report

```text
Refactor Summary:
- Structural changes:
- Behavior preserved by:
- Verification:
- Remaining risk:
```
