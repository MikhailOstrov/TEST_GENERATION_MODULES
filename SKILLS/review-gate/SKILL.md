---
name: review-gate
description: "Use for final or requested code review of local changes, PR diffs, or implementation plans before declaring work complete. Focus on correctness, regressions, security, contract violations, missing verification, and project-specific invariants; especially after non-trivial edits, refactors, backend/API/database/auth/runtime changes, or when the user asks for a review."
---

# Review Gate

Use this skill as a correctness-first engineering review. Lead with risks and actionable findings. Do not spend attention on style nits unless they create a concrete behavior, security, maintainability, or contract risk.

## Skill Composition

Use this skill directly when the user asks for review. Also use it as the final risk gate after `code-improvement-loop` or `safe-refactor`.

## Operating Rules

- Read the relevant project instructions before reviewing.
- Review the actual diff or artifact, not the author's intent.
- For plans and architecture proposals, review whether the framing and alternatives are strong enough before implementation.
- For code diffs, focus on concrete risks; do not demand broad redesign unless the current change creates a credible issue.
- Preserve existing user changes; do not propose reverting unrelated work.
- Ground each finding in a file, line, behavior, contract, or missing verification path.
- Verify claims with focused commands when practical. If you cannot run checks, state the residual risk.
- Prefer fewer high-confidence findings over broad speculative critique.
- If no issues are found, say that clearly and name any remaining test gaps.

## Workflow

1. Identify the review target: current working tree, staged diff, PR diff, specific files, or implementation plan.
2. Read local guidance: root instructions, nested package instructions, architecture docs, contracts, or task notes relevant to the touched area.
3. Build a risk map before reading line-by-line:
   - framing risk: whether the change solves the right problem;
   - correctness and edge cases;
   - security and tenant boundaries;
   - public contracts and API compatibility;
   - database, migration, or data-loss risk;
   - concurrency, idempotency, durability, and retry behavior;
   - observability, error handling, and operational behavior;
   - missing or weak verification.
4. For design or plan reviews, check alternatives considered and whether a simpler path was rejected for a defensible reason.
5. Inspect changed code and the surrounding caller/callee paths needed to prove or disprove each risk.
6. Check tests, type checks, migrations, docs, and generated artifacts only when they are relevant to behavior.
7. Classify findings by severity.
8. Produce a concise findings-first report.

## Severity Rubric

- **Blocker**: likely production breakage, security boundary failure, data corruption, migration breakage, or contract violation.
- **High**: plausible user-visible regression, broken edge case, unsafe retry/idempotency behavior, or missing required validation.
- **Medium**: maintainability or test gap with a credible path to future bugs.
- **Low**: minor issue worth mentioning only when it is directly tied to the requested review.

## Project-Invariant Pass

When the repository defines local invariants, explicitly review against them. For Mary v3, check:

- `org_id` and RLS expectations on data access.
- Scope derived from trusted auth context, not user/tool arguments.
- Tool-handler as the security choke point.
- Idempotency keys for side effects.
- Temporal workflow/activity durability boundaries.
- Live vs pinned configuration semantics.
- Protected contract, SQL, property, architecture, and research files.
- Canonical shared helpers before introducing replacements.

## Output Contract

```text
Verdict: CLEAN | NEEDS_WORK

Findings:
- [severity] path:line - Concrete issue, why it matters, and the smallest credible fix.

Open Questions:
- Only include questions that affect correctness or risk.

Verification:
- Checks run, checks not run, and residual risk.
```

If the user asked to review and fix, implement only the fixes needed for accepted findings, then run the review gate again on the resulting diff.
