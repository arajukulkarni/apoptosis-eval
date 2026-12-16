# Justfile Conventions

## Recipe organization

- Make `help` the first recipe so the default guidance is visible when listing tasks.
- Implement `help` with `@just --list` so the list remains concise.
- Give public recipes short descriptions that explain their purpose.

## Shell behavior

- Avoid a global `set shell` override. Keep shell selection local to recipes that need it.
- For multi-line shell recipes, use a recipe-level Bash shebang and enable strict mode with `set -euo pipefail`.
- Use a different interpreter only when the recipe specifically requires it, and keep its behavior explicit.
- Keep simple single-command recipes as simple commands instead of adding unnecessary shell wrappers.

## Recipe design

- Use recipes as readable task entry points that delegate to project scripts or standard tools.
- Quote paths and arguments where needed, and pass user-supplied arguments using Just's interpolation facilities rather than unsafe string construction.
- Do not hide destructive behavior. Name and document recipes so their effects are clear.
