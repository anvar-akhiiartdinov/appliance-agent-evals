# appliance-agent-evals

A Claude agent that answers appliance parts and repair questions, and the eval harness that grades it.

- **Agent:** a hand-written tool-use loop in Python, with eight tools over Postgres and pgvector.
- **Evals:** 25 cases, 19 with gold answers from SQL, graded by code checks and an LLM judge.
- **Data:** synthetic. The brands, parts, prices, manuals and repair guides are invented. Three Calden
  model numbers are real Samsung model numbers with a C in front.

## Results

| | `claude-sonnet-5-5` | `claude-haiku-5-5` |
| --- | --- | --- |
| **Cases that passed every check** | 24/25 | 23/25 |
| Judge: mean correctness (0–2) | 2.00 | 2.00 |
| Judge: expected behavior | 24/25 | 24/25 |
| Code: gold part numbers found | 1.00 | 1.00 |
| Code: answer grounded in tool results | 25/25 | 24/25 |
| Code: tool recall | 1.00 | 0.96 |
| Code: tool precision | 0.90 | 0.85 |
| Code: required arguments correct | 1.00 | 0.96 |
| Latency: median | 6.2 s | 5.4 s |
| Latency: 90th percentile | 7.8 s | 7.5 s |
| Agent cost per 100 questions | $3.36 | $0.17 |

Haiku matched Sonnet's judge scores, was 13% faster at the median and cost about 20 times less. The judge
gave both models full marks for correctness on every case, so telling them apart on quality will take
harder cases.

Both models missed the case with an incomplete model number: the judge labelled their answers "not found"
instead of a request for the full number. Haiku also referred a high-voltage question to a technician without
looking the model up first.

One run per model on December 24, 2026, at default effort, with `claude-sonnet-5-5` as the judge.
Latency is model plus tool time. Full traces are in [`evals/reports`](evals/reports).

## How it works

```mermaid
flowchart LR
    q[Question] --> loop[Agent loop] --> answer[Answer]
    loop <--> tools[8 tools]
    tools <--> db[(Postgres + pgvector)]
    cases[25 cases<br/>gold answers from SQL] --> graders
    answer --> graders[Code graders<br/>+ LLM judge] --> report[One report<br/>per model]
    loop -- tool trace --> graders
```

| Tools | What they do |
| --- | --- |
| `find_model`, `list_diagrams`, `parts_on_diagram`, `part_details`, `search_parts` | Look up models, diagram callouts, prices, stock and replacement chains with SQL |
| `search_manual`, `search_repair_guides` | Hybrid search: embeddings and keywords, merged by reciprocal rank fusion |
| `lookup_error_code` | Exact match on a normalized code, because similarity search can't tell `A5 C1` from `A5 C2` |

## Eval design

| Tier | Cases | Example |
| --- | --- | --- |
| Single lookup | 10 | What part is callout 3-2 on this diagram? |
| Multi-hop | 9 | My dryer shows A4 C1. Which part do I order, and is it in stock? |
| Should not answer | 6 | An unknown model, an unlisted code, high-voltage or refrigerant work |

- **Gold answers** for the 19 cases that should be answered come from a SQL query stored with the case, so
  they can be rebuilt when the data changes. The rubric notes are written by hand, including the prices in
  them, and need checking after a data change.
- **Code graders** check the tools called, their arguments, the gold part numbers, and grounding: every
  part number and callout in the answer must appear in a tool result.
- **The LLM judge** scores correctness from 0 to 2 against the gold answer and the tool results. A second
  call labels what the agent did: answered, asked, said not found, or referred to a technician. It sees only
  the question and the answer, not the label the case expects.
- **A case passes** only if the judge gives full marks and every code check passes. Tool precision is
  reported but not required, because an extra lookup doesn't make an answer wrong.

## Run it

You need Python 3.13, [Poetry](https://python-poetry.org), an Anthropic API key, and Postgres with
[pgvector](https://github.com/pgvector/pgvector), either on [Neon](https://neon.tech) or local:

```sh
docker run -d --name appliance-evals -e POSTGRES_PASSWORD=postgres -p 5433:5432 pgvector/pgvector:pg17
```

Copy `.env.example` to `.env` and fill it in. For the local database, `NEON_CONNECT` is
`postgresql://postgres:postgres@localhost:5433/postgres`.

```sh
poetry install
poetry run python data/load_db.py --schema     # parts catalog
poetry run python data/load_documents.py       # manuals, codes and guides, with embeddings
poetry run pytest                              # add -m "not smoke" to skip the database tests
poetry run python evals/build_gold.py          # cases.yaml -> cases_gold.yaml
poetry run python evals/run_evals.py           # calls the Claude API; --models picks the models
poetry run python evals/summarize.py           # prints the results table
```

## Limitations

- With 25 cases and one run per model, small differences can be chance.
- The judge hasn't been calibrated against human grades, and Sonnet also judges its own answers.
- The grounding check is strict: it flagged Haiku for repeating the model number from the user's question,
  because no tool had returned it.
- The documents are shorter and cleaner than real manuals, so retrieval is easier than in practice.

## Data and license

The parts catalog comes from
[appliance-parts-finder](https://github.com/anvar-akhiiartdinov/appliance-parts-finder). The documents were
written with an AI assistant as test data, so don't use the repair guides on a real appliance.

You may read, run and evaluate this code; see [LICENSE](LICENSE) for the terms.
