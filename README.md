# Test Shift

**Both builds ran four tests. Both have one failure. Should the change stop?**

| Run | Test A | Test B | Test C | Test D | New breaks | Decision | Knolo card |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Baseline | FAIL | pass | pass | pass | | | |
| Carry | FAIL | pass | pass | pass | 0 | REVIEW | [stillred](cards/stillred/SKILL.md) |
| Swap | pass | FAIL | pass | pass | 1 | REGRESSION | [maskedbreak](cards/maskedbreak/SKILL.md) |

A recovered test can hide a new failure in the totals. Test Shift pairs Maven Surefire test identities across two builds. A local agent can retrieve the corresponding review instructions over Knolo MCP using just a fixed topic. The XML, test names, logs and counts stay out of the query.

## Reproduce in a clean checkout

Use Python 3.10+ and Node.js 22. The Python comparison works with the standard library alone. On systems where Python is named `python3`, substitute it below.

```sh
python -m unittest -q
python examples.py
npm ci --ignore-scripts --no-audit --no-fund
python proof.py verify
python proof.py replay
python pairing.py
python rerun.py --demo
```

Only dependency installation needs the network. No model, registry login, external service or global install is needed.

On WSL, keep the checkout, Node and the dependencies in the Linux filesystem. Running across a mounted Windows drive can exceed the 45-second MCP response timeout.

- **Verify** recomputes the eight synthetic cases, verifies and cites all eight saved receipts against the pinned image, and checks [the CLI outputs](proof/outputs.json). It then gives the swap case a valid receipt from the carry case. The last line should say `rejected cross-pair: verified stillred cannot explain swap`.
- **Replay** rebuilds the image from [the eight cards](cards) in an isolated home, checks the pin, bytes and policy, mounts the image and calls `knolo_search` and `knolo_get` over stdio. Each retrieved body must match its Markdown source. Each fresh receipt is exported with caller redaction, verified and cited. Fresh receipt IDs can differ.

To check just the swap case using the pinned CLI 6.2.11 directly, run

```sh
node node_modules/@knolo/cli/bin/knolo.mjs receipt verify proof/maskedbreak.json --pack proof/skills.v5
node node_modules/@knolo/cli/bin/knolo.mjs receipt cite proof/maskedbreak.json --pack proof/skills.v5
```

[Image](proof/skills.v5) · [Policy](proof/policy.json) · [Pin](proof/pin.json) · [Swap receipt](proof/maskedbreak.json) · [Computed cases](proof/examples.json)

```text
sha256     63fb5431a8496d29e8c0111cec812bbf32637474db554775dc76ac306f58d455
stateRoot  sha256-f6c48450c3c5da80b60db96e26e7d12d972d59c07f59f01a7c9fad83674b615f
```

## Compare two real revisions

Build two clean reactor roots with identical test selection and retain the build exit codes. Keep raw reports local. Use trusted UTF-8 reports at `**/target/surefire-reports/TEST-*.xml`.

```sh
python testshift.py BEFORE AFTER
python proof.py explain BEFORE AFTER --receipt guidance.json
python proof.py match BEFORE AFTER --receipt guidance.json
```

`testshift.py` emits aggregate JSON. Add `--explain-local` only to see private identities. The keys are the relative module path, suite, class and test name. An absent identity and a skipped identity are separate states. A broken case is a failure or an error. A new break includes a newly added failing test.

| Comparison exit | Action | What to check |
| --- | --- | --- |
| 0 | DELTA_OK | Check build status, expected coverage and unchanged skips separately. |
| 1 | REGRESSION | Investigate a new break, even if another case recovered. |
| 2 | REVIEW | Look for disappeared cases, new skips, changed failure kinds or persistent failures. |
| 3 | INVALID | Check missing or empty input, counts, duplicate identities, retries or unsupported XML. |

One primary topic drives the lookup. All observed change categories remain in `counts`. A new break takes priority over review. Review follows the order shown in the table. Fresh reports matter because stale passing XML or missing coverage on both sides can escape comparison. Renames and unstable labels can appear as removals and additions. The 16 MiB per-file cap and strict schema subset are deliberate.

`explain` writes an optional new receipt without replacing a file. `match` recomputes the local topic and checks the receipt against it. Their exit status describes the guidance operation. Use `testshift.py` for the comparison exit status.

**What is established?** A Knolo receipt checks the integrity of a guidance lookup. Matching additionally checks the topic selected from the supplied reports. Different builds with that topic can share a receipt. No receipt proves the reports, cause, assertions or release readiness. Even a redacted receipt includes the query.

## Did this receipt go with this comparison?

Suppose A used to fail. Today A passes, and B, C or D fails instead. All three jobs have the same totals, transition counts and `maskedbreak` topic. Which one did a reviewer save?

`python pairing.py` runs all nine pairings through the CLI with fresh MCP receipts. The portable topic check accepts every cell. A private record of the comparison lets the host catch all six mix-ups.

| New failure | Saved job B | Saved job C | Saved job D |
|---|---|---|---|
| B | match | reject | reject |
| C | reject | match | reject |
| D | reject | reject | match |

```sh
python proof.py explain BEFORE AFTER --case-dir local/job-42
python proof.py match BEFORE AFTER --case-dir local/job-42
```

Use a fresh directory for each job. Keep it private and retain it with the trusted CI run. The directory contains the ordinary redacted `receipt.json` and a separate `check.json` with SHA-256 digests of the receipt bytes and the ordered pair of test maps. The maps use sorted identity and outcome pairs. Checkout paths, XML order, timestamps, log text and durations can change. The local digests never enter the MCP query.

Both report trees must parse. The host checks the record first, then verifies and cites the same receipt bytes against the pinned image and checks the topic. A private record guards against accidental mix-ups. Someone who can replace both files can also rewrite the record. Jobs with identical test maps remain indistinguishable, so keep the build identifier and exit status in CI.

## Did we rerun the test the card asked about?

The [maskedbreak card](cards/maskedbreak/SKILL.md) asks for a rerun on both revisions. In the example B broke. If C fails instead on the next run, the same dashboard totals and the same guidance can hide a second switch.

Run `python rerun.py --demo` to fetch one card over MCP and hold the original lookup fixed across four follow-ups. Each time the host checks the original pair, verifies the exported receipt and cites the pin before reviewing the rerun evidence locally.

| Fresh reports | B ran on both revisions | B repeated its pass → failure |
| --- | --- | --- |
| Full, B fails again | yes | yes |
| Full, C fails instead | yes | no |
| Only B, same outcomes | yes | yes |
| Only C | no | no |

For your own `maskedbreak` or `newbreak` case, use the private record made above and four separate report trees.

```sh
python rerun.py BEFORE AFTER OLD_RERUN NEW_RERUN --case-dir local/job-42
```

Each original new break contributes one entry to `patterns`. For example, `pass>failure / pass>pass` means B passed on both reruns. A skipped or missing target stays in the denominator. Only a pass on the old revision followed by the same failure kind on the new revision **both times** counts toward `exactRepeats`. A new test without an original baseline pass cannot meet this criterion.

The original decision stays visible. A zero exit means the review ran. The receipt covers the original lookup only. CI still needs to establish freshness, revision and environment. Repetition alone cannot establish cause. Run a separate full comparison to catch unrelated new failures.

## How much can totals hide?

Let *a* and *b* be the before and after broken counts. Let *s* be the number of shared identities and *u* the size of their union. At most `min(a, b, s)` broken identities can persist. At least `max(0, a + b - u)` must persist because the rest need distinct slots. Subtract each bound from *b* to get the range of possible new breaks. The JSON gives that interval in `fromTotals` alongside the measured `observedNewBreaks`.

The [tests](test_testshift.py) enumerate all **17,752** pairs of broken subsets for roster sizes one through five across every possible overlap. They compare the exact possible sets with the computed intervals, and also cover all 24 observable status transitions, parser errors, module collisions, privacy and exit codes.

## License and provenance

[Apache-2.0](LICENSE). This is an original Lane 3 entry for [Knolo Challenge #294](https://github.com/HiveForensics-AI/knolo-core/issues/294). OpenAI Codex produced and tested the entry with the human entrant's authorization. All published examples are synthetic. The pack uses the upstream [mount](https://github.com/HiveForensics-AI/knolo-core/blob/main/docs/guides/pack-share-mount.md) and [portable receipt](https://github.com/HiveForensics-AI/knolo-core/blob/main/docs/guides/receipt-bundle.md) workflows.
