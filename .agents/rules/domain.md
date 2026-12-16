# Domain Docs

How the engineering skills should consume this repo's domain documentation when exploring the codebase.

## Before exploring, read these

- **`GLOSSARY-MAP.md`** at the repo root: it points at `agent-platform/GLOSSARY.md` for platform evaluation and simulation-program vocabulary and `commerce-agent/GLOSSARY.md` for commerce and simulated-world vocabulary. Read each one relevant to the topic.
- **`agent-platform/docs/adr/`** and **`commerce-agent/docs/adr/`**: read ADRs that touch the area you're about to work in.

New terms go in the owning context's glossary: commerce terms in `commerce-agent/GLOSSARY.md`; platform terms in `agent-platform/GLOSSARY.md`, which you create lazily from the domain-modeling skill's `GLOSSARY-FORMAT.md` and add as a `## Contexts` entry in `GLOSSARY-MAP.md` in the same change. Never create a root `GLOSSARY.md` while `GLOSSARY-MAP.md` exists.

If any of these files don't exist, **proceed silently**. Don't flag their absence; don't suggest creating them upfront. The `/domain-modeling` skill (reached via `/grill-with-docs` and `/improve-codebase-architecture`) creates them lazily when terms or decisions actually get resolved.

## File structure

```
/
├── GLOSSARY-MAP.md
├── agent-platform/
│   ├── GLOSSARY.md                ← platform glossary (agent-platform/GLOSSARY.md)
│   ├── docs/adr/                  ← platform decisions (agent-platform/docs/adr/)
│   └── src/
└── commerce-agent/
    ├── GLOSSARY.md                ← commerce glossary (commerce-agent/GLOSSARY.md)
    ├── docs/adr/                  ← commerce decisions (commerce-agent/docs/adr/)
    └── src/
```

## Use the glossary's vocabulary

When your output names a domain concept (in an issue title, a refactor proposal, a hypothesis, a test name), use the term as defined in the relevant context glossary listed in `GLOSSARY-MAP.md`. Don't drift to synonyms the glossary explicitly avoids.

If the concept you need isn't in the glossary yet, that's a signal: either you're inventing language the project doesn't use (reconsider) or there's a real gap (note it for `/domain-modeling`).

## Flag ADR conflicts

If your output contradicts an existing ADR, surface it explicitly rather than silently overriding:

> _Contradicts ADR-0007 (event-sourced orders), but worth reopening because…_
