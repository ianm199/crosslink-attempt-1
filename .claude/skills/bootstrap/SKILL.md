---
name: bootstrap
description: Bootstrap a dev tool from a conversational description using parallel agents, training data, and iterative validation. Use when the user wants to build a new CLI tool or static analysis tool from scratch.
argument-hint: [brief tool description]
allowed-tools: Read, Write, Edit, Glob, Grep, Bash, Task, AskUserQuestion
---

# /bootstrap — Dev Tool Bootstrap

You are running the bootstrap workflow. Take a tool description and build a working,
tested implementation using parallel subagents and real-world validation data.

**Rules:**
- Do NOT write any code until Phase 2 is explicitly approved by the user
- Keep this main session clean — delegate all heavy work (file writing, test running, repo scanning) to subagents via the Task tool
- Surface only results and decisions here
- When a subagent fails or returns unexpected results, diagnose in main session, then dispatch a targeted fix agent

## Phase 1: Gather Requirements

If the user provided $ARGUMENTS, use that as the starting description. Otherwise
ask them to describe the tool in 2-3 sentences.

After hearing the description, ask structured follow-up questions using AskUserQuestion.
Ask these in TWO batches (not all at once):

**Batch 1 — Scope:**

Call AskUserQuestion with exactly these 3 questions in one call:

Question 1:
  question: "Which languages should the tool analyze or support?"
  header: "Languages"
  multiSelect: true
  options:
    - label: "Python", description: "FastAPI, Flask, Django, gRPC"
    - label: "Go", description: "net/http, gorilla/mux, gin, gRPC"
    - label: "JavaScript/TypeScript", description: "Express, Fastify, NestJS, gRPC"
    - label: "Java", description: "Spring Boot, gRPC"
    - label: "C#", description: "ASP.NET Core, gRPC"

Question 2:
  question: "How should the tool store its data?"
  header: "Storage"
  multiSelect: false
  options:
    - label: "SQLite (Recommended)", description: "Single file, no setup, WAL mode for concurrent reads. Best for CLI tools."
    - label: "PostgreSQL", description: "Server-based. Better for team/cloud deployments."
    - label: "JSON files", description: "Human-readable but slower for queries."

Question 3:
  question: "What's the primary interface?"
  header: "Interface"
  multiSelect: false
  options:
    - label: "CLI with Typer+Rich (Recommended)", description: "Terminal tool with colored tables, tree views, and graph output."
    - label: "REST API", description: "HTTP server that agents/IDEs query directly."
    - label: "Library/SDK", description: "Importable Python package, no CLI."

**Batch 2 — Validation strategy:**

Call AskUserQuestion with exactly these 2 questions in one call:

Question 1:
  question: "How do you want to validate the tool works?"
  header: "Validation"
  multiSelect: true
  options:
    - label: "Real OSS repos as ground truth (Recommended)", description: "Clone real microservice repos, compare discovered topology against known-correct answers."
    - label: "Synthetic test fixtures", description: "Generate small multi-service codebases with known call patterns."
    - label: "Unit tests per component", description: "Test each extractor/parser in isolation with fixture files."

Question 2:
  question: "How many validation repos do you want?"
  header: "Repo count"
  multiSelect: false
  options:
    - label: "3 training + 2 test (Recommended)", description: "Thorough. 3 repos to build against, 2 held-out repos to confirm generalization."
    - label: "1 training + 1 test", description: "Fast. One repo to build against, one to test."
    - label: "Custom split", description: "You'll specify the exact repos and split."

Then ask conversationally (NOT via AskUserQuestion — these need free-form answers):
- "What CLI commands should it have? List them with one-line descriptions."
- "Any specific architectural decisions already made? (parsing strategy, plugin system, etc.)"
- "Do you have specific repos in mind for training data, or should I find them?"

## Phase 2: Confirm Behavior Spec

Synthesize everything into a structured plan. Present it as:

```
## Behavior Spec: [Tool Name]

### CLI Commands
- command — description (flags: --flag1, --flag2)

### Data Model
- Table/structure → key fields

### Components (build order)
1. Foundation: scaffolding, models, storage
2. Core: [parsing, extraction, resolution — whatever applies]
3. Interface: CLI, formatters, output formats
4. Validation: tests, integration

### Extractors / Plugins (if applicable)
- List of what gets built
- Which are independent (can parallelize)

### Training Data
- Repo 1: [name] — [why] — [expected output]
- Repo 2: ...
- Synthetic: [what you'll generate]

### Test Data (held out)
- Repo: [name] — [why]
- Synthetic: [what you'll generate]

### Build Plan
- Phase 1 (sequential): ...
- Phase 2 (N parallel agents): ...
- Phase 3 (N parallel agents): ...
- ...
```

End with: "Does this look right? Say 'go' to start building, or tell me what to change."

Wait for explicit approval. If the user says "go", proceed to Phase 3.

## Phase 3: Scaffold (Sequential)

Use ONE subagent (Task tool, subagent_type: "general-purpose") to:
1. Create pyproject.toml with all dependencies
2. Create package structure (all __init__.py files)
3. Create core models and enums
4. Set up the venv and install dependencies
5. Verify imports work

This must complete before anything else. The subagent should report back the
file structure and confirm all imports resolve.

## Phase 4: Foundation (Parallel)

Launch 3-4 subagents in parallel (all in a single message with multiple Task tool calls):

- **Agent A**: Storage layer (DB schema, CRUD operations, smoke tests)
- **Agent B**: Plugin/extractor protocol + registry + loading mechanism
- **Agent C**: Parsing setup (tree-sitter grammars, language registry, or whatever the tool's parsing strategy is)
- **Agent D**: Any protocol/schema parser (e.g., proto file parser for gRPC tools)

Each agent should write its code AND its unit tests. When all return, run
the full test suite to confirm no conflicts.

## Phase 5: Implementation (Maximum Parallelism)

This is where the biggest parallelism win happens. Launch one subagent per
independent work unit. For a multi-language tool, that's typically one agent
per language.

**Important overlap**: The integration layer (scanner, resolver, pipeline) depends
on the plugin PROTOCOL, not the implementations. Start building it as soon as
Phase 4 completes — don't wait for all implementation agents to finish.

Launch in a single message:
- **Agent per language/framework**: Each builds extractors + unit tests
- **Integration agent**: Builds the scanner/pipeline + resolver (overlaps with above)

When implementation agents return, run full test suite.

## Phase 6: Interface (Parallel)

Launch 2 subagents:
- **Agent A**: CLI commands (all of them, using Typer or whatever was chosen)
- **Agent B**: Output formatters (text tables, tree view, graph formats)

Run smoke test: can you invoke every CLI command without errors?

## Phase 7: Training Validation

This is the critical feedback loop. For each training repo:

1. Clone it (or use if already local)
2. Run the tool against it
3. Compare output against expected ground truth
4. Report: what matched, what's missing, what's false positive

Present results as a table:
```
| Repo | Expected Edges | Found | Missing | False Positives | Accuracy |
```

If accuracy < 100% on the primary training repo:
- Diagnose each mismatch (what pattern was missed? what caused the false positive?)
- Dispatch targeted fix agents for each issue
- Re-run validation after fixes
- Repeat until the primary training repo is fully correct

Common issues to watch for (dispatch fix agents for these):
- Missing: proto files not found → check --proto-dir / proto search paths
- Missing: client call patterns not detected → check chained calls, variable tracking
- Missing: inheritance chains → check multi-hop class resolution
- False positive: test files included → check exclude patterns
- False positive: framework setup calls detected → check method blacklists
- False positive: async method suffixes prevent resolution → check suffix stripping

## Phase 8: Test Generalization

Only after training validation passes, run on held-out test repos.

Report results the same way. Do NOT iterate on test repo failures by overfitting
to them — instead, identify if the failure reveals a general pattern that should
have been caught in training.

If the test repo uses patterns not in training (e.g., different HTTP framework),
that's expected and can be noted as a known limitation.

## Phase 9: Final Output

Present the demo-ready output:
1. Run `[tool] topology --format tree` (or equivalent) and display the result
2. Run `[tool] cycles` and display the result
3. Show test counts: `pytest tests/ -q`
4. Summarize: services scanned, entrypoints found, calls found, links resolved, edges discovered

End with a summary:
```
Built [tool name]:
- X extractors across Y languages
- Z unit tests passing
- Training: A/B expected edges (X% accuracy)
- Test: C/D expected edges (X% accuracy)
- Total subagents dispatched: N
```
