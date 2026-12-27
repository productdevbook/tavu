# Ecosystem packages

The [results](../../docs/ecosystem.md) and [preregistration](../../docs/ecosystem-plan.md) can list projects in different orders. Use [projects.txt](projects.txt) for project identity and version. Each line gives the repository, full Git commit and license. For Parso the source archive’s LICENSE also covers files under the PSF license alongside MIT.

## Running untrusted code

Use a fresh container only on Namespace, without credentials or host connections. For each project, copy only native/runner.c, the Python files in tavu_core, scripts/ecosystem and the relevant findings directory from Tavu into an empty /bench directory, preserving paths. Do not send Git history or personal settings. The experiment used the following Docker images.

- Python `python:3.12-bookworm@sha256:1881c05f01b230414fa4b1fc23f0ac4890a34d1ebdfddbf8e06324dc0bf02ff3`
- JavaScript `node:22-bookworm@sha256:9e8b1147e80ab337b0f2f41bfac690fea276ca07260da6131096cee403152d63`

In the container, run a command such as `bash scripts/ecosystem/reproduce.sh tinydb` from /bench. The script downloads the source archive, installs the project, records a profile and four workload sizes, and runs tests. If a patch exists, it applies it to a second copy, repeats the tests and writes paired runs as JSON. Test details are in before.log and after.log. Results may vary because some direct and transitive dependency versions are unpinned. We do not retain rejected candidate code. To repeat a trial, apply the change described in cause to a separate copy.

## finding.json schema

Each project directory requires README.md and a JSON object. Only confirmed findings include fix.patch. The following fields are required.

| Field | Type and meaning |
|---|---|
| project, commit | Repository name and 40-digit Git ID, both strings |
| file, function | Source path and profiled function name. For generated JS the path points to the template |
| cause, limits, reproduce | Cause and attempted change, limits on interpretation and container command, all nonempty strings |
| status | confirmed means verified, rejected means tried and rejected, unfixed means cause found but untested, none means no cause found |
| evidence.hotspots | 1–3 objects with file, function, line and either calls and self_ms for Python or samples and sample_percent for V8 |
| evidence.scale | Four measurements of the original in order at 1×, 2×, 4× and 8× |
| evidence.repetition, evidence.upstream | Text summaries of repetition counts and the search for prior work |
| evidence.checks | Matching stdout SHA-256 digests for two independent inputs checked for equality, in preregistration order |
| before, after | Seven measurements each, paired by index. The first pair starts with the original |
| tests | Full test results as before and after strings |

In each measurement, seconds and cpu_seconds are positive numbers in seconds and peak_kib is a positive number in KiB. stdout and stderr are hexadecimal SHA-256 strings. For unpatched, untested cases, before, after and checks are empty arrays and tests.after is null. Optional evidence.failures lists failed test IDs, discarded records the excluded first trial and why it was excluded, and replay records an independent repeat. The last two include before, after and checks. Neither affects the decision.

`python3 scripts/check_findings.py` checks packages and decisions without running external code. It does not verify file provenance.
