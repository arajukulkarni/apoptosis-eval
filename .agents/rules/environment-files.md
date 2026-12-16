# Environment Files

## Protect local environment files

- Never read, inspect, print, copy into prompts, or otherwise place the contents of a real `.env` file into LLM context. This applies to every `.env` filename variant, including `.env.local` and files in nested directories.
- Do not use tools or commands that could expose `.env` values in output, logs, diffs, or generated context. File paths may be listed, but contents must not be displayed.
- Applications and deterministic local scripts may read `.env` files when needed. This is not permission for an LLM to inspect their contents. Prefer the runtime's built-in dotenv loader; use a small script or programmatic reader only when that is simpler.

## Keep `.env.example` authoritative

- Every local dotenv file should have an adjacent authoritative example named by appending `.example` to the full filename: `.env.example` for `.env`, `.env.local.example` for `.env.local`, and so on. The example contains the variable names in the intended order, with comments documenting each setting. It is the schema and source of truth, not a copy of secret values.
- Put new variables in the example first and use `REDACTED` as the value. Run `python3 scripts/sync_env.py path/to/.env.example` (or pass the adjacent dotenv file) to synchronize the pair. The sync utility preserves values for variables already present in the dotenv file, adds new variables with the example value, and removes variables absent from the example. Example comments and ordering are applied to the dotenv file.
- Bare keys without `=` are unset and receive the example value during synchronization.
- Review and edit the example to add or remove variables and update their comments or order. Do not add real credentials to it. Never manually copy values from a dotenv file into its example.
- The sync utility does not display values. Do not replace it with commands that print `.env` contents. If a local `.env` has no adjacent example yet, create the schema from a trusted source or ask the owner to supply it; do not inspect `.env` to reconstruct the schema.
