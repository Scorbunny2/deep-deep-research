# Python Deep Research

This is a compact Python refactor of [`dzhng/deep-research`](https://github.com/dzhng/deep-research).
It keeps the original idea small and readable:

1. Generate targeted search queries.
2. Search and scrape pages with Firecrawl.
3. Extract dense learnings and follow-up questions.
4. Recurse with lower breadth/depth.
5. Write a final Markdown report or short answer.

## Structure

```text
deep_research/
  cli.py                 Command-line entry point.
  core.py                Compatibility API for direct Python imports.
  agents/                Manager + Specialist research pipeline.
  memory/                SQLite/FTS/vector memory, compression, and CLI helpers.
  review/                Red-Blue adversarial review and JSON fallback parsing.
  search.py              Firecrawl search adapter.
  llm.py                 DeepSeek/OpenAI-compatible chat client.
```

The orchestration lives in `agents/manager.py`. Specialist agents stay small:
query planning, web search, evidence extraction, gap analysis, report writing,
and lightweight critique each have their own module.

Memory code is split by responsibility: `store.py` handles persistence
operations, `schema.py` owns SQLite setup, `fts.py` owns search query escaping,
`embeddings.py` owns the local vector index, and `compressor.py` prepares compact
context for long research runs.

## Setup

```bash
python -m venv .venv
source .venv/bin/activate
pip install -e .
cp .env.example .env
```

Fill in `.env`:

```bash
DEEPSEEK_API_KEY=...
FIRECRAWL_API_KEY=...
```

Optional settings:

```bash
DEEPSEEK_MODEL=deepseek-v4-flash
DEEPSEEK_BASE_URL=https://api.deepseek.com
FIRECRAWL_BASE_URL=https://api.firecrawl.dev
FIRECRAWL_API_VERSION=v2
FIRECRAWL_CONCURRENCY=2
CONTEXT_SIZE=128000
```

## Run

Interactive:

```bash
deep-research
```

Non-interactive:

```bash
deep-research "Compare LangGraph and CrewAI for production research agents" \
  --breadth 4 \
  --depth 2 \
  --mode report \
  --output report.md
```

For a concise answer:

```bash
deep-research "Which model won the latest Deep Research Bench?" --mode answer
```

## Notes

- DeepSeek is the default LLM provider. The default model is `deepseek-v4-flash`.
- Use `DEEPSEEK_MODEL=deepseek-v4-pro` if you want the stronger model.
- `OPENAI_API_KEY` can also be provided as `OPENAI_KEY` for compatibility with the TypeScript project.
- `CUSTOM_MODEL` is also honored; it takes precedence over `OPENAI_MODEL`.
- Firecrawl v2 is the default. Set `FIRECRAWL_API_VERSION=v1` if you use an older Firecrawl server.
