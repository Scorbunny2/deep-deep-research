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
SEARCH_PROVIDER=duckduckgo
```

Optional settings:

```bash
DEEPSEEK_MODEL=deepseek-v4-flash
DEEPSEEK_BASE_URL=https://api.deepseek.com
SEARCH_PROVIDER=duckduckgo          # duckduckgo or firecrawl
SEARCH_CONCURRENCY=2
SEARCH_RESULTS_PER_QUERY=8
DUCKDUCKGO_BASE_URL=https://html.duckduckgo.com/html/
FIRECRAWL_BASE_URL=https://api.firecrawl.dev
FIRECRAWL_API_VERSION=v2
FIRECRAWL_API_KEY=...               # only required when SEARCH_PROVIDER=firecrawl
CONTEXT_SIZE=128000
MAX_RESEARCH_BREADTH=8
MAX_RESEARCH_DEPTH=4
DEFAULT_RESEARCH_MODE=report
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

## Frontend

Run the FastAPI web app:

```bash
deep-research-web --host 0.0.0.0 --port 8000
```

Then open `http://127.0.0.1:8000/`. The ChatGPT-style frontend creates
research jobs with `POST /api/research/jobs` and reconnects to
`GET /api/research/jobs/{job_id}/stream`, while the backend runs the same
Manager + Specialist research pipeline used by the CLI.

## Notes

- DeepSeek is the default LLM provider. The default model is `deepseek-v4-flash`.
- Use `DEEPSEEK_MODEL=deepseek-v4-pro` if you want the stronger model.
- `OPENAI_API_KEY` can also be provided as `OPENAI_KEY` for compatibility with the TypeScript project.
- `CUSTOM_MODEL` is also honored; it takes precedence over `OPENAI_MODEL`.
- Firecrawl v2 is the default. Set `FIRECRAWL_API_VERSION=v1` if you use an older Firecrawl server.

## DeepResearch Bench

The project includes a lightweight benchmark for research-agent quality. The
built-in ResearchBench currently has 35 cases across 11 domains, plus a
12-case Hotpot-style suite for multi-hop evidence-chain research. It tracks
report grounding, citation coverage, evidence volume, source diversity, failure
recovery, Red-Blue review score, and optional LLM-as-Judge scores.

List built-in cases:

```bash
python3 -m deep_research.bench.cli list
python3 -m deep_research.bench.cli list --suite hotpot
```

Run a small smoke benchmark:

```bash
python3 -m deep_research.bench.cli run --limit 2 --breadth 2 --depth 1
```

Run the full built-in benchmark:

```bash
python3 -m deep_research.bench.cli run --breadth 2 --depth 1
```

Run the Hotpot-style multi-hop suite:

```bash
python3 -m deep_research.bench.cli run --suite hotpot --breadth 2 --depth 1
```

Run every built-in case:

```bash
python3 -m deep_research.bench.cli run --suite all --breadth 2 --depth 1
```

Enable five-dimensional LLM-as-Judge scoring:

```bash
python3 -m deep_research.bench.cli run --limit 2 --breadth 2 --depth 1 --judge
```

Outputs are written to `bench/reports/`:

```text
eval_results.jsonl
eval_report.md
drb_*.md
```

Summarize or compare experiments:

```bash
python3 -m deep_research.bench.cli summarize bench/reports/eval_results.jsonl
python3 -m deep_research.bench.cli compare baseline.jsonl candidate.jsonl
```

Preset experiments:

```bash
python3 -m deep_research.bench.cli experiment smoke
python3 -m deep_research.bench.cli experiment full
python3 -m deep_research.bench.cli experiment hotpot
python3 -m deep_research.bench.cli experiment memory_ab
python3 -m deep_research.bench.cli experiment regression
python3 -m deep_research.bench.cli experiment stress
```

`memory_ab` runs two variants by default, `memory_on` and `memory_off`, then
prints the delta and Cohen's d. For a single variant:

```bash
python3 -m deep_research.bench.cli experiment memory_ab --memory-mode off
```
