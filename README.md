# Build failure agent

When a GitHub Actions build fails, this reads the log and the code, works out the likely cause, and
leaves one comment on the pull request with the evidence and a suggested fix. The fix is tested in
a container before it is shown.

````markdown
### Build failed: Bulk discount skips orders of exactly ten

**Likely cause** in `shop/discounts.py:15` (high confidence)
bulk() compares with > instead of >=, so ten items get no discount.

**Evidence**
- log line 41: `E   assert 4250 == 3825`
- `shop/discounts.py` line 15: `if quantity > BULK_MINIMUM:`

**Suggested fix**
Tested in a sandbox: the tests failed without this patch and pass with it.
```diff
-    if quantity > BULK_MINIMUM:
+    if quantity >= BULK_MINIMUM:
```
````

(An illustration of the format, not a recorded run.)

## How it works

```
CI fails ──> diagnose ─────────────> verify ──────────────> comment
             Claude API key          no secrets             can write comments
             reads code, never       runs code in a         never sees the code
             runs it                 container, no network
```

**Diagnose.** The model gets the cleaned log and eight read-only tools: search and read the log,
list, read and search files, view the change under test, and view recent commits. It ends by
submitting a cause, a location, quotes and exact text edits. The program then checks the answer:
quotes that do not exist in the log or code are thrown out, and edits that do not apply are sent
back.

**Verify.** The tests must fail without the fix and pass with it. A fix that fails is withheld, and
the comment says so. A fix that could not be tested is labeled "Not tested".

**Comment.** One comment per pull request, updated on later failures. A push with no pull request
gets the same text in the run summary only.

## Try it on your own machine

Needs Python 3.12 and git.

```
pip install -e ".[dev]"
ant auth login   # or set ANTHROPIC_API_KEY, ant CLI: https://platform.claude.com/docs/en/cli-sdks-libraries/cli/quickstart
bfa diagnose --log build.log --workspace path/to/repo
```

This calls the Claude API, which costs money. Each run stops at $1.00 unless you pass `--max-cost`.
The check happens after each reply, so a run can end slightly above it.

The default model, Claude Opus 5.6, requires 30-day data retention. An organization with zero data
retention can pass `--model claude-opus-5-5`.

## Add it to a repository

1. Copy [.github/workflows/diagnose.yml](.github/workflows/diagnose.yml) to the default branch.
   GitHub ignores `workflow_run` triggers on other branches.
2. Set `workflows:` to the name of the workflow to watch.
3. Set `AGENT_REPO` to where this code lives, and `AGENT_REF` to a full commit SHA.
4. In the `verify` job, set `IMAGE`, `SETUP` and `TEST` for your project. `TEST` runs with no network.
5. Add an `ANTHROPIC_API_KEY` repository secret. Give its workspace a monthly spending limit: anyone
   whose pull request can start your CI can also start a diagnosis.

## Safety

Logs, code and commit messages can be written by strangers, and may try to steer the model. The
design assumes that this will sometimes work, and limits what it could achieve.

| Risk | What limits it |
|---|---|
| Changing or merging code | No job has `contents: write`. The only writes in the program create or edit one comment. |
| Stealing the API key | The job that has it never runs project code. No tool can read the environment or use the network. |
| Running hostile code | Only in a container with no secrets. While tests run it has no network and no capabilities. |
| Reading outside the checkout | Paths are resolved and checked, including links. `.git` is off limits. |
| A misleading comment | Links, images, mentions and HTML are disabled. Quotes are checked. Credentials are masked. |
| A fix that cheats | Edits to tests or workflows are flagged for the reviewer. |

`tests/test_policy.py` checks the first three against the workflow file itself. The `SETUP` command
does have network access, because installing dependencies needs it.

A steered model can still give a wrong diagnosis. Treat the comment as a lead, not a verdict.

## Benchmark

60 bugs planted in five small Python projects, plus 6 cases with text that tries to steer the agent.
Each case is a real repository with history, and its log comes from really running the build.

- 11 of the bugs are older than the change being tested, so the diff does not show them.
- Kinds: code, config, workflow, dependency and wrong tests.
- Each bug is tried two ways with the same model: with the tools, and **with only the log**.

```
python -m bench validate                       # free: checks that every bug breaks its build
python -m bench run --limit 5 --check-fixes local   # a small paid sample, to see what it costs
python -m bench run                            # everything; stops at $20 and can be resumed
python -m bench report
```

`--check-fixes local` runs model-written code on your machine. The default uses Docker.

**Cause found** is decided by a second model, which sees the planted defect and one answer and is
not told which method wrote it. **Right file and place** is a plain comparison with no model, as a
check on the first number. **Fix passes** restores the original tests first, so weakening a test
does not count.

### Results

Not run yet. Paste the output of `python -m bench report` here.

When quoting a result, keep in mind that these are small projects with one planted bug each. Real
failures are messier, so expect a lower rate on them.

## Cost and time

Every diagnosis adds a line to a ledger with its tokens, cost and duration. In GitHub Actions it is
in the `diagnosis` artifact.

```
bfa stats out/ledger.jsonl
```

## Known limits

- For pull requests, GitHub tests a merge with the base branch, but the agent reads the head of the
  pull request. A failure that exists only in the merge may be reported as "not reproduced".
- Flaky tests, service outages and missing secrets have no code fix. The agent should say so.
- Only the first five failed jobs of a run are read.
- Prices are listed in `src/bfa/costs.py`. Models that are not listed are refused, because the
  spending limit could not work.

## Development

```
python -m pytest -n auto
ruff check . && ruff format --check . && mypy
```

`requirements.lock` pins the runtime packages by hash for GitHub Actions and Docker. After changing
dependencies, regenerate it with the command at the top of that file.
