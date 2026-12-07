# SQL Query Repair

An original `nanoagent.plugin/v0001` task plugin for COMP 480/580, based on the supplied **NanoAgent production** plugin template and informed by the TA's **Weather Alert** plugin's pinned-reference + deterministic-verifier pattern. This is an independent repository: it does not import the other four tasks.

Choose `repair-b3-join` with `{"seed":7}` to investigate the COMP 580 optimizer's PostgreSQL B3 join. Choose `repair-sql` with `{"case":"region-revenue","seed":7}` or `overdue-count` to repair an aggregate across the original three SQLite fixtures. Both tasks accept integer seeds from 1 through 10000.

## Tools

| Contract tool | What it does | Input/output |
|---|---|---|
| `pin_sql_truth` | Execute the known-correct query against the same three fixtures before the agent starts; pin fixture rows and reference results. | `contract.py` typed input and reference output |
| `read_sql_case` | Read the relational schema, business requirement, faulty SQL and multi-fixture evaluation rules. | Typed task input and read output |
| `run_candidate_sql` | Execute a candidate read-only SELECT against three deterministic SQLite fixtures and save its executed rows, column names and SQL to `reports/result-<sha256>.json`. | Typed candidate input and save output |
| `read_b3_case` | Show the original email join, proposed ID join, complete fixture, and the order and customer IDs associated with each sampled normalized email. | Seed → case and three order ranges |
| `pin_b3_truth` | Execute both supplied joins on PostgreSQL before the agent starts. | Seed → pinned fixture and row multisets |
| `run_b3_sql` | Execute the submitted SELECT on PostgreSQL for every range and save the results with the agent's per-range assessments. | Seed, SQL and assessments → execution receipt |

Both `repair-sql` and `repair-b3-join` use the agent runner. NanoAgent pins the reference privately. The agent reads the task, runs its candidate and calls the framework's `submit` with the save tool's complete output.

All tools use MCP over stdio and `NANOAGENT_WORKSPACE` supplied by NanoAgent. B3 starts a disposable local PostgreSQL cluster from the locked dependencies and connects over a Unix socket on Linux/macOS or loopback on Windows. The host must permit this local connection and temporary files. No external database or API key is needed.

## PostgreSQL B3

The fixture retains the projection and join predicates from the COMP 580 project's `sql/benchmark_queries.sql` and `sql/optimized_queries.sql`. It uses a small slice of the seed's 10,000-order customer cycle and the duplicate IDs from `oracle/inject_corruption.sql`, with mixed-case email spellings to exercise `LOWER`. Each normalized email is an inspection aid. The query still returns **all** rows in its inclusive order range.

| Sample | Inclusive order IDs | What to inspect |
|---|---|---|
| Control | 2000–2999 | The original B3 range, including both endpoints and a seeded unique email. |
| Expanded | 101–10110 | Two orders, 10,000 IDs apart, reference a customer whose normalized email also belongs to a clone. |
| Intermediate | 1999–2999 | The sampled email belongs to two customers and neither has an order. Other orders still produce rows in this range. |

Supply one SELECT with PostgreSQL parameters `$1` and `$2` for the range bounds. For each sample, submit `preserves_rows` and the exact `missing_rows` and `extra_rows` of the **proposed** rewrite relative to the original. Each row has fields `order_id`, `customer_id`, and `full_name`. Repeat identical rows as many times as their multiplicities differ. Empty differences are empty lists.

## Layout

```text
.
├── nanoagent.yaml          # v0001 manifest: id, runtime, tools, task, permissions
├── contract.py             # typed input/output data classes; declarations only
├── .env                    # only comments/required environment-variable NAMES, never secrets
├── pyproject.toml          # independent uv project, Python 3.12+
├── uv.lock                 # pinned from supplied TA reference dependency graph
├── README.md / LICENSE / .gitignore
├── src/plugin/
│   ├── __main__.py         # MCP stdio server
│   ├── logic.py            # tools, reference and candidate creation
│   ├── datasets.py         # deterministic built-in task fixtures
│   └── storage.py          # bounded actual JSON report writer
├── verifier/
│   ├── __init__.py         # verify_input/output/task entry points
│   ├── rules.py            # independent deterministic outcome checks
│   └── checks.py           # safe saved-file, SHA-256 and verdict checks
├── tests/
│   ├── test_verifier.py    # positive, negative, missing, malformed, boundary cases
│   └── inputs/sample.json # sample task arguments
├── product/                # marketplace metadata and original SVG icon
└── ui/                     # default NanoAgent v0001 schema renderer
```

**Immutable report artifacts.** Each call to a save tool creates `reports/result-<sha256>.json` based on the exact saved bytes. Distinct inputs never overwrite one another, even when multiple tasks run in the same workspace. A temporary file is atomically renamed before the tool returns the path and hash. Never edit a report after saving it. Use the latest save tool result unchanged when calling `submit`.

**Verification.** The save tools execute the submitted SQL and bind the SQL and actual results to a content-addressed receipt. B3 runs with a SELECT-only role in a read-only transaction. NanoAgent's isolated verifier independently reconstructs the SQLite aggregates or both B3 joins from the pinned records. It checks the receipt, column names, and row multiplicities. B3 also requires the agent's decision and row differences to match the proposed join in each range. A correct repair paired with an incorrect diagnosis fails.

## Develop and run

### Prerequisites

- Python **3.12 or newer**, Git, and [uv](https://docs.astral.sh/uv/getting-started/installation/). If you're on Windows, the course requires **WSL** for the RUSH Lab installer.
- Obtain the course [NanoAgent](https://github.com/RUSH-LAB/nanoagent) repository; its **production** snapshot is the basis of this plugin, using `spec: nanoagent.plugin/v0001`.
- Network access when installing dependencies. `uv` retrieves `slimconfig` from its upstream Git repository (declared in `[tool.uv.sources]`). This is a dependency fetch, **not** an API called by the task.

### Local setup and automated tests

From this plugin's folder:

```bash
uv sync --extra dev --frozen
uv run --extra dev --frozen pytest -v
```

The tests execute the tool implementations and verifier, including PostgreSQL runs, SQLite regressions and receipt checks. Example inputs are `tests/inputs/sample.json` for SQLite and `tests/inputs/b3.json` for B3.

### Inspect the plugin with NanoAgent

Install NanoAgent's development dependencies in its own project (the supplied `nanoagent-production/nanoagent` folder), then **from this plugin's folder**, use the NanoAgent executable from that project:

```bash
# One-time, from /path/to/nanoagent-production/nanoagent:
uv sync

# Back in THIS plugin folder:
uv run --project /path/to/nanoagent-production/nanoagent nanoagent plugin inspect .
```

If your nanoagent project checkout does not expose a `nanoagent` CLI or its spec differs, use the provided production snapshot and inspect compatibility before publishing. The framework checks exact names, typed contracts, product metadata and the deterministic verifier.

### Run an agent task locally with OpenRouter (optional)

The course RUSH Lab agent uses its configured **DeepSeek V4 Flash 0731** model and the TA-provided OpenRouter allowance; **you do not need an OpenRouter key to run the task's local pytest checks**. For a direct NanoAgent CLI agent run (outside RUSH), you do need a model credential and correct model ID:

1. Set `OPENROUTER_API_KEY` in **your terminal environment**, for example `export OPENROUTER_API_KEY=...` in WSL. Never commit a key in `.env`, source code, tests or a GitHub repository.
2. Copy `tests/agent_run.example.yaml` to a local config (or edit it in a private location) and replace the `model:` placeholder with the available **provider-qualified OpenRouter model ID**. The assignment names a model but does not provide a guaranteed API identifier.
3. Run the agent and inspect `result.json`, `verdict.json`, `reference.json`, `messages.json` and the `workspace/reports/result-<sha256>.json` artifact (use the exact path returned by the save tool):

```bash
uv run --project /path/to/nanoagent-production/nanoagent nanoagent plugin agent \
  config=tests/agent_run.example.yaml home=/tmp/sql-query-repair-run
```

The example config assumes the current working directory is this plugin folder. For a second run, pick a new `home` directory. Its `max_steps` value permits reading, saving and submitting. The local model, pricing fields and limits are examples only; adjust to your actual account and the course instructions.

The example runs PostgreSQL B3 with seed 7. For a SQLite run, set `task: repair-sql` and `arguments: tests/inputs/sample.json` in the local copy.

### Publish on RUSH Lab

1. Create **one separate GitHub repository for this folder**, push the contents including the lockfile and tests, and never include credentials.
2. Register the GitHub account with the TAs and confirm access at [rush-lab.org](https://rush-lab.org).
3. Use the installation command RUSH Lab presents (Windows users: run it inside WSL).
4. Publish the tested repository through the marketplace / `rush publish` workflow supplied by RUSH. If the platform rejects it, use NanoAgent's plugin inspection output to identify the precise packaging error and republish.
5. Run the task on RUSH; save **actual** arguments, run logs, output, verdict and validation/publishing logs for your PDF report.

### Reproducibility and limitations

- Task inputs are versioned JSON. Each seed determines the fixture and the sampled emails.
- Equivalence judgments apply to the supplied rows and order bounds. The two SQLite cases run on SQLite and B3 runs on PostgreSQL. Both accept a single SELECT without comments or semicolons.
- Marketplace packaging checks alone do **not** prove verifier correctness. Use both the negative tests and actual hosted runs. Each RUSH run has its own workspace; a copied report from another workspace is not automatically trusted.
