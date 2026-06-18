---
name: deep-research-brief
description: "Use for deep research into current tools, libraries, standards, GitHub projects, papers, vendors, practices, or recommendations. Trigger when the user asks to research, look up, compare, find the best options, verify the latest state, cite sources, or produce a structured recommendation from external evidence."
---

# Deep Research Brief

Use this skill to turn external evidence into a decision-ready brief. Prioritize primary sources, current information, and clear recommendations over link dumps.

## Skill Composition

Use this skill standalone for research requests. Use it as an evidence module inside `idea-pressure-test`, `system-fit-check`, or `code-improvement-loop` when external facts could change the decision.

## Operating Rules

- Browse or otherwise verify when the user asks for current, latest, best, recommended, or source-cited information.
- Prefer primary sources: official docs, repositories, specs, papers, release notes, issue trackers, and vendor docs.
- Use secondary sources only to discover leads or understand reception.
- Record dates for unstable facts.
- Compare sources against each other before recommending.
- Do not over-quote. Summarize and link.
- Separate facts, inference, and recommendation.

## Research Workflow

1. Define the decision:
   - What does the user need to decide or do after the research?
   - What constraints matter?
   - What would disqualify an option?
2. Build a source plan:
   - official documentation;
   - GitHub repositories and release activity;
   - standards/specs;
   - academic papers or benchmarks;
   - credible implementation reports;
   - known alternatives.
3. Gather evidence:
   - current status and maintenance;
   - adoption signals;
   - capabilities and limitations;
   - integration cost;
   - security or licensing concerns;
   - operational risks.
4. Grade evidence quality.
5. Synthesize into a short recommendation.
6. Save an artifact when the user asks for a file or when the research will be reused.

## Evidence Grades

- **A**: primary source, current, directly relevant, independently checkable.
- **B**: primary source but incomplete, older, or indirectly relevant.
- **C**: secondary source with useful leads but possible bias.
- **D**: anecdotal, marketing-heavy, stale, or unverified.

Prefer recommendations supported by A/B evidence.

## Comparison Table

Use this structure for options:

| Option | Best For | Strengths | Risks | Evidence | Recommendation |
|---|---|---|---|---|---|
| | | | | | |

## Output Contract

```text
Research Brief:
- Decision:
- Recommendation:
- Top options:
- Evidence:
- Risks / unknowns:
- Next step:

Sources:
- Title - URL - why it matters - date checked.
```

If the topic is high-stakes, unstable, or could lead to substantial cost, explicitly state what was verified and what remains uncertain.
