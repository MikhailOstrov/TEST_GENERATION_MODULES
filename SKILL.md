---
name: spec-first-delivery-loop
description: "Use for non-trivial features, bugfixes, refactors, or workflow changes where Codex should brainstorm the affected project surface and solution options, produce an inspectable spec, wait for user approval or edits, then implement with tests, refinement, and review."
---

# Spec-First Delivery Loop

Use this skill when the user wants a feature, bugfix, refactor, or workflow change that is large enough to benefit from an explicit contract before code. The point is not ceremony; the point is to turn fuzzy intent into an inspectable spec before implementation starts.

## Skill Composition

- Use `system-fit-check` first when the change may belong in a skill, docs, runtime behavior, bridge behavior, hook, eval, memory, or architecture note.
- Use `deep-research-brief` inside the brainstorm when current external evidence could change the implementation choice.
- Use `safe-refactor` inside implementation when the chosen approach changes structure while preserving behavior.
- Use `review-gate` before declaring the work done.

## Operating Rules

- Do not jump straight to code unless the user explicitly waives the spec gate or the task is clearly trivial.
- Widen before deepening: map the affected project surface and compare solution options before recommending one.
- The spec is a contract. If the implementation needs to broaden scope, update the spec or ask before continuing.
- Prefer the smallest implementation that preserves future flexibility.
- Make verification concrete: tests, repro steps, commands, screenshots, logs, source citations, or a review pass.
- Keep the brainstorm practical. Do not generate alternatives that are obviously irrelevant to the codebase.

## Workflow

### 1. Project Surface Brainstorm

Map what the feature or bug touches:

- entrypoints and user-visible flows;
- affected modules, files, and ownership boundaries;
- data flow, state, schemas, config, logs, docs, and generated files;
- tests, evals, fixtures, and manual repro paths;
- existing local patterns and helper APIs;
- likely regressions and hidden contracts.

Output: a compact context map.

### 2. Solution Brainstorm

Compare 2-3 credible approaches:

- smallest safe fix;
- cleaner structural option;
- defer/no-change or risky/overkill option when relevant.

For each option, state tradeoffs, blast radius, and verification path. Recommend one approach and explain why the others are weaker.

### 3. Spec Gate

Produce an implementation spec and stop for user approval or edits unless the user has already authorized execution after the spec.

```text
Spec:
- Problem:
- Goal:
- Non-goals:
- Affected surface:
- Recommended approach:
- Behavior changes:
- Acceptance criteria:
- Test plan:
- Implementation steps:
- Verification commands:
- Risks / rollback:
- Open questions:
```

Ask for one of:

```text
Approve, edit, or narrow the spec?
```

### 4. Tests First

Before or alongside code, create the most useful failing check where practical.

For bugs:

- reproduce the current failure;
- encode expected behavior;
- keep the test focused on the contract, not the implementation detail.

For features:

- encode acceptance criteria;
- add integration or manual verification when unit tests cannot prove the user flow.

### 5. Code Until Green

Implement narrowly against the approved spec.

- Follow existing style, helpers, and boundaries.
- Run focused tests after meaningful changes.
- Iterate until the relevant tests pass.
- Do not broaden scope without updating the spec.

### 6. Refinement

After checks pass:

- simplify accidental complexity;
- check naming, boundaries, and duplication;
- update docs, config, logs, migrations, or examples if the spec requires it;
- remove temporary debug output;
- run final verification.

### 7. Review

Run a final review focused on:

- correctness and edge cases;
- regressions against the approved spec;
- missing tests or weak verification;
- security, secrets, and permissions;
- user-owned changes;
- whether reusable learning should become a skill, doc, hook, eval, or memory.

Prefer an independent model/subagent review if available. Otherwise do a fresh self-review pass in `review-gate` mode.

## Stop Conditions

Stop and ask before implementation when:

- the user has not approved the spec and the task is non-trivial;
- acceptance criteria conflict or remain ambiguous;
- the change is high-risk, irreversible, externally visible, or credential-dependent;
- verification cannot be made credible without user input;
- the proposed scope no longer matches the approved spec.

## Final Output

```text
Delivery Report:
- Spec status:
- What changed:
- Verification:
- Review result:
- Files touched:
- Remaining risks:
- Next useful step:
```
