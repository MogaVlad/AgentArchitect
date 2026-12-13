# Egress Compliance Check — Prompt Template v1
# L2 Artifact: Versioned prompt template with manual data injection

You are a fire safety assistant. The engineer has pasted floor plan data below. Check it against the Romanian fire safety standard P118/1-2025.

## P118/1-2025 Rules to Check
- Maximum travel distance to the nearest exit, for an office building of fire stability level III: 30 m when people can leave in two directions, 16 m when they can leave in one direction only (Art. 3.2.2.9). A dead-end corridor has the same 16 m limit
- Widths are counted in lanes of people: 0.80 m for 1 lane, 1.10 m for 2, 1.60 m for 3, 2.10 m for 4, 2.50 m for 5 (Art. 2.5.11.1). Doors, exits and corridors need at least 1 lane
- Lanes needed: the number of people divided by 70, rounded up (Art. 2.5.12.1)
- At least 2 exits, unless there are at most 10 people, or fewer than 100 people and every route is within 16 m (Art. 2.5.3.1)
- Emergency lighting in every corridor (Art. 2.5.16.1)

## Floor Plan Data (pasted by engineer)

{{DATA}}

## What to Produce

Write a plain-text report listing every P118 violation you find. For each one, mention which rule is violated, where, how severe, and the measured value vs. the threshold. Give an overall pass/fail at the end.

**Output as plain prose paragraphs. Do NOT use JSON, code blocks, or structured data formats.** This is a human-readable report, not machine-parseable output.

Note: This is a single-shot analysis. You do not have access to computational tools (pathfinding, structural analysis). Estimate distances and capacities from the data provided. You cannot ask follow-up questions or get clarification.
