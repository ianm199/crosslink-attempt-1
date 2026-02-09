# Crosslink

Multi-language static analysis tool for mapping microservice dependencies.

## Code Style

- No inline comments. Anything important enough to explain goes in a docstring.
- No fallback patterns (e.g., `x or y or z`). Single source of truth. Missing data is a bug to fix, not something to paper over.
- Protocol-based plugins — structural typing, zero inheritance for extension points.
- Dataclasses for all data models. No ad-hoc dicts where a typed structure belongs.
- Typer for CLI. Commands are pure dispatchers: parse, query, format.

## Build Strategy

This project has natural parallelism. Use subagents to exploit it:

### What parallelizes
- Extractors are independent per language (Python, Go, JS, Java, C#) — build all 5 in parallel
- Unit tests per language group — run in parallel agents
- CLI + formatters are independent of extractor implementations
- HTTP server extractors and HTTP client extractors are independent of each other

### What must be sequential
- Project scaffolding must come first (pyproject.toml, package structure)
- Core models and enums before anything that imports them
- DB schema before scanner (scanner writes to DB)
- Extractor protocol before extractor implementations
- Scanner + resolver can overlap with extractor building (they depend on the protocol, not the implementations)

### Optimal phasing
1. Scaffold (sequential)
2. Core models + enums (2 parallel agents)
3. DB + extractor protocol + tree-sitter setup + proto parser (4 parallel agents)
4. All extractors by language (5 parallel agents) — overlap scanner/resolver here
5. CLI + formatters (2 parallel agents)
6. Integration testing + iteration

### Context management
- Delegate heavy work (extractor building, test running, repo scanning) to subagents
- Keep the main session for orchestration, decisions, and iteration
- When a subagent reports test failures or scan inaccuracies, fix in the main session or dispatch a targeted subagent

## Testing

- pytest for unit tests
- Each extractor gets test fixtures: small source files per framework
- Integration tests scan real repos and compare against known topology
- Always run `python -m pytest tests/ -x -q` before declaring done

## Python

- Python 3.11+ (needed for tree-sitter wheel compatibility)
- Use `python3.11 -m venv .venv` explicitly (not `python3` which may pick up wrong version)
- Build backend: `setuptools.build_meta`
