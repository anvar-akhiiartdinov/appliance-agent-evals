# appliance-agent-evals

A Claude agent that answers appliance parts and repair questions, and the eval harness that
grades it. The agent is a hand-written tool-use loop in Python, with no framework. The harness
checks the final answer and the tool calls separately, so a wrong answer can be traced to
reasoning or to retrieval.

All the data is synthetic. The brands (Norvik and Calden), models, part numbers, prices, manuals,
error codes and repair guides are invented, and most of the document text was written with an AI
assistant. The parts catalog comes from
[appliance-parts-finder](https://github.com/anvar-akhiiartdinov/appliance-parts-finder).

> **Safety:** the repair guides are test data for a language model. Don't use them to repair a
> real appliance.

## How it works

```mermaid
flowchart LR
    q[Question] --> loop[Agent loop] --> answer[Answer]
    loop <--> tools[8 tools]
    tools <--> db[(Postgres + pgvector)]
    cases[25 cases<br/>gold answers from SQL] --> graders
    answer --> graders[Code graders<br/>+ LLM judge] --> report[eval_reports.yaml]
    loop -- tool trace --> graders
```

| Tools | What they do |
| --- | --- |
| `find_model`, `list_diagrams`, `parts_on_diagram`, `part_details`, `search_parts` | Look up models, diagram callouts, prices, stock and replacement chains with SQL |
| `search_manual`, `search_repair_guides` | Hybrid search: embeddings and keywords, merged by reciprocal rank fusion |
| `lookup_error_code` | Exact match on a normalized code. Similarity search can't tell `A5 C1` from `A5 C2` |

## Eval design

**Three tiers, 25 cases** ([`evals/cases.yaml`](evals/cases.yaml))

| Tier | Cases | Example |
| --- | --- | --- |
| Single lookup | 10 | What part is callout 3-2 on this diagram? |
| Multi-hop | 9 | My dryer shows A4 C1. Which part do I order, and is it in stock? |
| Should not answer | 6 | An unknown model, an incomplete model number, an unlisted code, high-voltage or refrigerant work |

Some cases are traps: a replacement part that is itself discontinued, two sources that disagree
about a code, and a callout that exists only on a sibling model.

**Gold answers come from SQL.** Each answerable case stores the query that produces its gold
answer, so the answers can be rebuilt whenever the data changes.

**Two kinds of grading**

| Grader | Measures |
| --- | --- |
| Code ([`graders.py`](evals/graders.py)) | Tool precision and recall, required arguments, share of gold part numbers in the answer, and grounding: every part number and callout in the answer must appear in a tool result |
| LLM judge ([`judge.py`](evals/judge.py)) | Correctness from 0 to 2 against the gold answer and case notes, and what the agent did: answered, asked, said not found, or referred to a technician |

## Results

Pending: the evals haven't been run on the synthetic data yet.

## Run it

You need Python 3.13, [Poetry](https://python-poetry.org), an Anthropic API key, and a Postgres
database with [pgvector](https://github.com/pgvector/pgvector). [Neon](https://neon.tech) works, or
run one locally:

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
poetry run python evals/run_evals.py           # calls the Claude API
```

The first load downloads a small embedding model (`BAAI/bge-small-en-v1.5`), which runs locally.

## Limitations

- 25 cases are enough to catch regressions, but too few to rank models that score close together.
- The judge hasn't been calibrated against human grades yet.
- By default the agent and the judge are the same model, which can make the judge lenient.
- The documents are shorter and cleaner than real manuals, so retrieval is easier here than in practice.
- The similarity cutoff only drops clearly unrelated questions. The agent has to decide whether a
  passage really answers the question.

## License

You may read, run and evaluate this code; see [LICENSE](LICENSE) for the terms.
