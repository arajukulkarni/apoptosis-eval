# `.env` Setup for `--explain`

The `--explain` flag on `apoptosis compare` and `apoptosis evaluate` uses `src/apoptosis/result_explainer/` to call an OpenAI-compatible `/chat/completions` endpoint and append a plain-English summary of the release-gating result.

> **Security Note:** `.env` and `.env.*` (except `.env.example`) are listed in `.gitignore` and must **never** be committed to version control.

---

## 1. Create `.env` from `.env.example`

From the repository root, copy the template:

```bash
cp .env.example .env
```

`LLMConfig.from_env()` checks `os.environ` first and falls back to `.env` in the current working directory.

---

## 2. Configure Required Variables

Set these three variables in `.env` (or export them in your shell / CI environment):

| Variable | Description | Example |
|---|---|---|
| `LLM_API_KEY` | API key / bearer token for your provider | `sk-...` |
| `LLM_BASE_URL` | Base URL of the OpenAI-compatible API (without `/chat/completions`) | `https://api.openai.com/v1` |
| `LLM_MODEL` | Model identifier to send in the request payload | `gpt-4o-mini` |

---

## 3. Provider Examples

### OpenAI
```dotenv
LLM_API_KEY=sk-your-openai-key
LLM_BASE_URL=https://api.openai.com/v1
LLM_MODEL=gpt-4o-mini
```

### OpenRouter
```dotenv
LLM_API_KEY=sk-or-v1-your-openrouter-key
LLM_BASE_URL=https://openrouter.ai/api/v1
LLM_MODEL=openai/gpt-4o-mini
```

### Google AI Studio (Gemini OpenAI-Compatible Endpoint)
```dotenv
LLM_API_KEY=your-google-ai-studio-key
LLM_BASE_URL=https://generativelanguage.googleapis.com/v1beta/openai
LLM_MODEL=gemini-2.5-flash
```

### Groq
```dotenv
LLM_API_KEY=gsk_your-groq-key
LLM_BASE_URL=https://api.groq.com/openai/v1
LLM_MODEL=llama-3.3-70b-versatile
```

### Ollama (Local)
```dotenv
LLM_API_KEY=ollama
LLM_BASE_URL=http://localhost:11434/v1
LLM_MODEL=llama3.2
```

---

## 4. Verify `--explain` Output

Once `.env` is configured, run `compare` or `evaluate` with `--explain` (works with `--short`, `--long`, and `--json`):

```bash
uv run apoptosis evaluate --config evaluation_config.yaml --short --explain
uv run apoptosis evaluate --config evaluation_config.yaml --short --json --explain
```

- **Plain text:** Prints `Explanation (<model>):` followed by the generated explanation.
- **JSON (`--json`):** Includes `"explanation"` and `"explanation_model"` keys, reporting the actual model returned by the endpoint (or the configured `LLM_MODEL` if omitted by the server).
