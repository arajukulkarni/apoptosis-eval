# Working with Git

## Linear history and landing

- Keep history linear on every branch. Integrate with rebasing, cherry-picking, or a squash commit, then fast-forward the landing branch with `git merge --ff-only`. Never create merge commits.
- Parallel execution lands on `master` unless the user explicitly chooses another target. Worker and integration branches are staging areas, not completion destinations.
- Validate against the latest landing tip before advancing it. If it moves, rebuild and revalidate; never force-update it.
- Preserve active workers' branches and uncommitted work. Coordinate a pause before changing their integration or recovery contract. Existing merge commits require an explicit, separately coordinated repair, not an automatic history rewrite.

## Commit conventions

- Use a plain imperative subject without a Conventional Commit prefix, at most 50 characters for human-written subjects.
- Every commit must include exactly one final, separate `Jira-ref: {JIRA_ISSUE_KEY}` footer referencing a Jira Story. Never reference an Epic, and never use a placeholder instead of a real Story key.
- Before committing, use the Work Tracking skill ([`.agents/skills/work-tracking/SKILL.md`](.agents/skills/work-tracking/SKILL.md)) to identify the Jira Story the change belongs to.
- The Jira Story for any commit in this repository must be a child of the AIP-7 "AI shopping agent" Epic under PK-5824; see the skill for the required hierarchy. The commit footer must reference the Story key itself, never AIP-7.
- If the relevant Story is unclear or missing, ask the user whether to create a Story or provide the key manually before committing.
