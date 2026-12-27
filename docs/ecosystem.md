# Using profiles to speed up ten open source projects

**We confirmed time gains in 6 of 10 projects.** Jinja had the largest drop at 34.08%. No project reduced peak RSS by 3%. Four candidates were rejected. We installed and measured every project and tested a patch for every cause identified.

## Results

The scale column shows individual times for the original. Arrows show 4× medians from seven separate paired runs. Changes are relative to the original. Negative values mean improvement. The last numeric column counts pairs where the patch ran faster.

| Project | Target function | 1× / 2× / 4× / 8× (ms) | Before → after (ms) | Time | Peak RSS | Pairs | Decision |
|---|---|---:|---:|---:|---:|---:|---|
| [attrs](../findings/attrs/) | `asdict` | 85 / 140 / 247 / 466 | 253.9 → 212.0 | -16.50% | -0.68% | 6/7 | Confirmed |
| [fast-deep-equal](../findings/fast-deep-equal/) | `equal` | 83 / 135 / 265 / 478 | 291.4 → 276.9 | -5.00% | -0.06% | 5/7 | Confirmed |
| [fast-json-stringify](../findings/fast-json-stringify/) | `asString` | 91 / 136 / 222 / 368 | 304.2 → 289.9 | -4.71% | -0.41% | 4/7 | Rejected |
| [h11](../findings/h11/) | `_process_event` | 74 / 121 / 209 / 411 | 193.1 → 194.4 | +0.67% | -0.03% | 3/7 | Rejected |
| [itsdangerous](../findings/itsdangerous/) | `want_bytes` | 127 / 239 / 477 / 863 | 466.8 → 523.3 | +12.12% | +0.13% | 3/7 | Rejected |
| [jinja](../findings/jinja/) | `getattr` | 131 / 206 / 422 / 865 | 363.8 → 239.8 | -34.08% | -0.08% | 7/7 | Confirmed |
| [jmespath.py](../findings/jmespath.py/) | `visit` | 108 / 194 / 380 / 729 | 434.0 → 341.8 | -21.23% | +0.07% | 7/7 | Confirmed |
| [markupsafe](../findings/markupsafe/) | `format_field` | 95 / 143 / 294 / 550 | 270.2 → 264.2 | -2.23% | -1.03% | 5/7 | Rejected |
| [parso](../findings/parso/) | `_add_token` | 133 / 207 / 409 / 726 | 337.8 → 301.2 | -10.81% | -0.46% | 7/7 | Confirmed |
| [tinydb](../findings/tinydb/) | `<lambda>` | 60 / 74 / 139 / 254 | 130.5 → 121.2 | -7.17% | -0.32% | 6/7 | Confirmed |

## How we measured

We fixed projects, versions, inputs and the acceptance rule in the [preregistration](ecosystem-plan.md). We chose libraries with hundreds or thousands of GitHub stars that permit modification and have their own tests. We defined a single use case for each. The selection was nonrandom. We cannot generalize the result to other projects or data distributions.

On one Namespace 8×16 machine we installed each project in its own container. We used cProfile for function self time on Python 3.12.16 and V8 for sample counts on Node.js 22.24.0. V8 attributed some Fast JSON Stringify calls to the caller, so we disabled inlining in an extra profile to isolate the function. Timing used the normal runtime. We searched open and closed GitHub issues and pull requests using performance terms in titles and separately the relevant function name. Search results may be incomplete.

With eight times the input, times grew by factors of about 4.0–6.8. Given fixed startup overhead and individual measurement noise there is no clear sign of superlinear growth. JMESPath tests were also running during the first scale sweep. We took decision measurements sequentially after all tests finished. To count identical calls we grouped arguments in a separate run for attrs and ItsDangerous. Other counts came from profiles, source and fixed inputs. For example, TinyDB tested each document against 25 distinct conditions. The 600 thousand calls were not repetitions of one query.

Before and after each candidate change we ran the full pytest suite for Python and npm test for Node.js. The same 14 Parso tests failed in both versions. The other nine projects had no failures. Standard output and error digests matched on two separate inputs and every timed run. This check does not cover every side effect or input.

We measured elapsed time and peak RSS including process startup and output writing with [Tavu’s measurement code](../tavu_core/measure.py) and C helper. Across seven pairs we alternated which version ran first each round. The experiment required a median time **or** memory drop of at least 3%, improvement in at least five pairs on the winning metric and no more than a 5% rise in the other. Tavu’s usual selection rule requires both metrics to fall. This experiment left that rule unchanged.

## Common causes and rejected trials

- Jinja and Parso caught exceptions for ordinary lookup misses. Dictionary lookup with a default helped both. Jinja’s first attempt could compare the key twice, so we switched to a single lookup.
- TinyDB, JMESPath and fast-deep-equal had an unnecessary step in frequent function calls. Skipping a forwarding function, generic argument unpacking and recursion for equal values respectively worked.
- Type-specific shortcuts gave mixed results. attrs won. MarkupSafe time fell 2.23%. An extra type check increased ItsDangerous time by 12.12%. The first h11 candidate produced four new mypy errors. The version passing type checks slowed down 0.67%.
- In Fast JSON Stringify passing short strings to the built-in JSON function saved 4.71% at the median but ran faster in only four pairs.

## Delivery and limits

Table links lead to English handoff packages. The [schema and reproduction instructions](../scripts/ecosystem/README.md) and raw paired runs allow independent decision checks. Six packages contain patches. We reran the TinyDB package in a clean container. It ran faster in all seven pairs. This extra run did not count toward the decision.

Gains apply to the pinned versions. For example, the [attrs change](https://github.com/python-attrs/attrs/pull/1463) already includes a similar improvement. There are overlapping proposals for [JMESPath](https://github.com/jmespath/jmespath.py/pull/362) and [fast-deep-equal](https://github.com/epoberezkin/fast-deep-equal/pull/158) too. Six results do not imply six new contributions.
