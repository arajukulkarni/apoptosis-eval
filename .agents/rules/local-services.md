# Local Development Services

The developer owns the local service processes (`just dev-stack`, `just dev-commerce`, `just dev-registry`, `just serve`) and their ports (`8001` for `commerce` in development mode with the embedded Playground UI at `http://127.0.0.1:8001/_dev/ui`, and `8766` for `tool-registry`).

## Default rule: use the developer's running stack

1. **Probe before using live services:** Check `http://127.0.0.1:8766/health` and `http://127.0.0.1:8001/health` to see if the developer already has `just dev-stack` running.
2. **Rely on live reload:** During normal development, edit files in place and let the developer's running `dev-stack` hot-reload them.
3. **Ask the developer to start it when needed:** Conversation cases with fully simulated tools and snapshot-backed first-decision cases run in-process with `just evaluate SUITE_DIR [--case ID...]`, without a Commerce HTTP host or registry service. Only non-simulated passthrough requires `just dev-registry` (`TOOL_REGISTRY_URL`). Configured model gateways are still required for model execution. Ask the developer to start a needed service rather than starting it yourself unless controlled startup has been approved.
4. **Separate program resolution from service startup:** Simulated worlds resolve selected program files or cached/generated programs before becoming available. Program writing and `world.generate` may require a configured model gateway even when every tool is simulated. Inspect program origins and paths in the world before attributing creation latency or a `program_failed` error to a missing registry service. Fix behavior through simulation instructions or a maintained program file; follow the simulation skill for cache recovery.

## Exception: when live reload is not enough or gets in the way

Take direct control of the service processes only when live reload cannot pick up a change or gets in the way (for example: process-startup/lifespan wiring, supervisor/reload changes, environment/config changes read only at boot, or low-level fixes that require controlled process restarts):

1. **Ask the developer to stop their stack first:** Check whether ports `8001` or `8766` are active (`lsof -i :8001 -i :8766`). If the developer is running the stack, ask them to stop it before you start any service process. Never kill the developer's running processes without asking.
2. **Clean up and hand control back when finished:** As soon as your verification is done, stop every process you started and verify that ports `8001` and `8766` are free (`lsof -i :8001 -i :8766`) so the developer can immediately run `just dev-stack` without port conflicts.

## Jumbo frontend

- The developer also owns the Jumbo website frontend development server (`pnpm nx dev jumbo-web` in `context/jumbo-ecommerce`, normally at `localhost:3000`). Ask the developer to start or restart it when needed; never kill it yourself.
- Do not run Nx tests, builds, `prepare`, or other tasks that regenerate the shared `.nuxt` build while the dev server is running, because they can terminate the live server.
- Do not duplicate frontend setup documentation here; link the optional frontend section in `commerce-agent/docs/tutorials/getting-started.md` when useful.
