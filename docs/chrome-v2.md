# Tavu Tabs 0.2.1

## 0.2.1 · Rechecking site permissions

The extension accepts only exact HTTP and HTTPS origins. Hostnames containing wildcards cannot enter the allowlist. Chrome’s site permission pattern does not distinguish ports, so page inspection first compares the active document’s protocol, hostname and port with the selected origin. For example, if a tab authorized for `https://example.test` navigates to `https://example.test:8080` during inspection, the extension does not read document content. If the site list or protection setting changes or permission is revoked, an ongoing scan starts no new discards under the old preference.

Tab selection excludes incognito and unavailable tabs before parsing URLs. In a simulation protecting the six newest of a hundred eligible tabs the previous version read the URL field 194 times and current selection read it 100 times. Both produced the same 94 candidates. This measurement counts only selection-stage accesses. It measures neither speed nor RAM savings.

Tests of the 0.2.1 changes used mock tabs and document objects. The real Chrome experiment with the new query appears separately below. Earlier measurements are for 0.2.0.

## Tab selection

By default the extension reserves the six most recently used fully loaded background tabs on approved sites. Tab ID breaks ties in access time. Higher IDs get protection first. Users can adjust this count. A form on an older page, a pinned tab or audio playback does not cause a page from this reserved group to be discarded.

Each alarm inspects up to 12 candidates and discards up to four tabs from memory. The limit applies to expensive page inspections. Fetching and sorting the tab list costs more as tab count grows. The previous version could inspect all candidates until four successful discards. For example, inspecting 1,000 form pages could require 1,000 script executions in one alarm.

The Chrome query excludes active, discarded and still-loading tabs. It retains pinned and audible pages because they can be among the most recently used. The selector writes eligible candidates to the beginning of the private array it sorts. This avoids creating two additional arrays to reserve the newest tabs and filter eligible candidates.

The scan resumes using the last inspected tab’s numeric ID and access time in `chrome.storage.session`. This record includes no page content or address. If no discards are possible, scanning all 1,000 candidates in a stable order takes 84 alarms. With many protected pages this limit may delay discarding an eligible tab.

A binary search of the sorted list finds the next candidate. With 10,000 synthetic candidates sharing an access time and last inspected ID 9,997, version `a0ba9c6` read access times 9,999 times and binary search did so 13 times. Both selected tabs with IDs 9,998 and 9,999 followed by the first 10 tabs on the list. These counts apply only to cursor lookup. They do not measure changes in total browser CPU or memory use.

After content inspection the extension rechecks tab state, URL, access time and site preference. These checks cannot identify all unsaved page data. Use the extension only on reading sites selected by the user.

## Repeating the tests

```bash
node --test tests/policy.test.mjs tests/chrome_worker.test.mjs
python3 scripts/bench_tabs.py --chrome "$CHROME_FOR_TESTING" --out /tmp/tavu-tabs-24.jsonl \
  --batch 24 --trials 1 --stages 1 --seconds 135 --interval 5 --require-discard
```

Each run connects only to a local server in two separate temporary profiles. The test extension gets loopback permission. Page load generates a random initial form value to prevent a constant value from looking like a correct result after reload. The test does not log the random value. The `cursor` field indicates whether the session holds a numeric scan position.

## Initial check with Chrome 156.0.8078.4

We ran once per tab count. The table shows final process tree RssAnon totals for both profiles in MiB.

| Tabs | Seconds | Discarded | Still loaded | Rule off | Rule on |
|---|---:|---:|---:|---:|---:|
| 12 | 125 | 5 | 7 | 735.3 | 734.2 |
| 24 | 135 | 8 | 16 | 1,169.2 | 1,175.3 |

Both experiments passed form checks and reopened a discarded tab. The first used a fixed form value, the second a random one. At 85 seconds in the second experiment we verified the numeric position record in the session. These brief samples showed no clear memory savings. Other experiments used CPU concurrently, so we did not assess CPU gains. Short tests check extension behavior. They do not prove speed or memory gains over the previous version.

## Measuring return to a tab

At the end of the trial `scripts/bench_tabs.py` finds the local address of a tab discarded by the extension. It selects the same address among tabs still in memory in the original profile. This pairs returns to the same page across profiles. The random form value is checked before and after activation. Failed form protection, a tab that does not activate or a discarded comparison page invalidates the measurement.

`activation_ms` measures time from the activation call until a script verifies a visible, fully loaded document. Listening for Chrome events begins just before the call. The control page calculates duration with `performance.now()`. The result includes browser and extension communication costs. It does not measure first paint. Failed document verification invalidates the measurement. If no tab was discarded no time is recorded. Use `--require-discard` for strict verification.

```bash
python3 scripts/bench_tabs.py --chrome "$CHROME_FOR_TESTING" --out /tmp/tavu-latency.jsonl \
  --batch 12 --trials 2 --stages 1 --seconds 100 --interval 5 --first baseline --require-discard
```

`--first` sets launch and activation order in the first round. The second round reverses that order. The JSONL `started_first` record shows the order. Two individual samples are insufficient for calculating distributions or percentiles.

In the [raw return measurements](../benchmarks/chrome-v2/latency.jsonl) with Chrome 156.0.8078.4, four of 12 tabs were discarded each round. Both profiles passed form checks and returned to the same page.

| Round | First profile opened | In-memory tab | Discarded tab | Extra time |
|---|---|---:|---:|---:|
| 1 | Rule off | 65.3 ms | 91.6 ms | 26.3 ms |
| 2 | Rule on | 44.4 ms | 66.3 ms | 21.9 ms |

The earlier [12-tab](../benchmarks/chrome-v2/first.jsonl) and [24-tab](../benchmarks/chrome-v2/second.jsonl) checks record form and reopening status. Neither older file measured return time.

## Page inspections per alarm

`--protected-percent` sets the percentage of all background pages containing a form. It accepts integers from 0 to 100. At the end of each stage the requested count rounds up. Forms are distributed through the sequence. Without this option only the first page gets a form, as in previous experiments. The temporary controller holds all initial form values in memory. It never overwrites them in later stages. Each sample checks that all form tabs remain loaded. At the end of the experiment it checks that each form retains its value. If a tab is reactivated the check repeats after returning.

Only the temporary extension copy adds counters to the worker script. Counts go to control page memory and are written as the `alarms` array at the end of the experiment. The original extension gets no extra permissions or telemetry. Records contain no address, tab ID, page content or form value.

- `attempts` counts script calls started for content inspection.
- `inspected` counts inspections completed with a single true or false response. This includes pages retained because a form was found.
- `discarded` counts tabs whose discard the browser confirmed.

Alarm rounds with zero pages are recorded too. `--require-inspection` requires at least one successful inspection during the experiment. Exceeding 12 calls or four discards fails the test. Do not use `--require-discard` with a fully protected workload.

```bash
python3 scripts/bench_tabs.py --chrome "$CHROME_FOR_TESTING" --out /tmp/protected-100.jsonl \
  --batch 24 --trials 1 --stages 1 --seconds 135 --interval 5 --protected-percent 100 --require-inspection
python3 scripts/bench_tabs.py --chrome "$CHROME_FOR_TESTING" --out /tmp/protected-50.jsonl \
  --batch 24 --trials 1 --stages 1 --seconds 135 --interval 5 --protected-percent 50 \
  --first tavu --require-inspection --require-discard
```

We ran one 135-second experiment with 24 tabs per percentage on Chrome 156.0.8078.4. Both experiments preserved every form value.

| Pages with forms | Inspections in alarm order | Discards in alarm order | Still loaded |
|---|---|---|---:|
| [24/24](../benchmarks/chrome-v2/protected-100.jsonl) | 0, 0, 12, 12 | 0, 0, 0, 0 | 24 |
| [12/24](../benchmarks/chrome-v2/protected-50.jsonl) | 0, 0, 8, 8 | 0, 0, 4, 4 | 16 |

In the second experiment returning to an in-memory tab took 41.1 ms and returning to a discarded tab took 78.1 ms. Final RssAnon totals differed by only 3.6 MiB between profiles. The two experiments verified inspection and discard limits. There are insufficient samples to establish lasting memory or CPU savings.

## Real Chrome query with 0.2.1

The [`7d91063` experiment](../benchmarks/chrome-v2/query.jsonl) ran in two temporary profiles with Chrome for Testing 156.0.8078.4. The 50% form command above used a duration of 125 seconds and processor limits via `taskset -c 4,5,10,11`. Four alarms inspected 0, 0, 8 and 8 pages respectively. The last two discarded four tabs each. Both profiles preserved all 12 form values after tab return.

| Profile | Loaded tabs | Final total RssAnon | CPU time | Tab return |
|---|---:|---:|---:|---:|
| Control | 24 | 1,166.7 MiB | 11.29 s | 231.6 ms |
| Tavu | 16 | 1,174.4 MiB | 11.68 s | 360.8 ms |

In this single run Tavu used 7.7 MiB more anonymous memory and tab return took 129.2 ms longer. The measurement confirmed the query could select and discard tabs. Discarding was off in the control profile. This experiment cannot establish the cost of the new query relative to the old one.

## Tab discarding and renderer processes

Two experiments ran concurrently on Chrome for Testing 156.0.8078.4 with 24 tabs and 12 forms on the same local site. We ran the 135-second 50% form command above twice. The second command added `--process-per-site`. This option applies only to the two temporary profiles in the experiment. All four browsers shared logical processors 4, 5, 10 and 11.

`renderers` counts all renderer processes reported by Chrome and `measured_renderers` counts those with readable Linux RssAnon. `renderer_anon_kib` sums their RssAnon. `initial_renderers_gone` counts processes present in the first sample but absent from the current list. Process IDs are not logged. The experiment does not measure which process owns each tab.

The samples below are from 80 and 135 seconds.

| Experiment | Profile | Renderers | Total renderer RssAnon (MiB) | Total RssAnon across processes (MiB) |
|---|---|---:|---:|---:|
| [Default](../benchmarks/chrome-v2/renderer-default.jsonl) | Control | 29 → 29 | 1,026.8 → 998.2 | 1,198.6 → 1,178.4 |
| [Default](../benchmarks/chrome-v2/renderer-default.jsonl) | Tavu | 29 → 29 | 1,028.1 → 1,006.5 | 1,199.8 → 1,186.7 |
| [Process per site](../benchmarks/chrome-v2/renderer-shared.jsonl) | Control | 6 → 6 | 475.9 → 467.8 | 640.0 → 640.8 |
| [Process per site](../benchmarks/chrome-v2/renderer-shared.jsonl) | Tavu | 6 → 6 | 474.4 → 475.4 | 639.2 → 649.1 |

In both experiments Tavu discarded eight tabs and preserved all 12 form values. From 80 seconds to the final sample no further renderers from the first sample disappeared. Under both settings Tavu’s final total was about 8 MiB higher than the control. Most of the difference was in renderers.

The process-per-site option reduced memory in both profiles even before the first discard. We cannot attribute that difference to Tavu. Increasing process sharing did not suffice to explain the small difference after discarding. Which memory regions remained allocated and whether a longer wait would release them are unknown. This single-site workload supports no conclusions about different sites.

## Inspection profile without discarding

Earlier control profiles also loaded the same extension and test controller. An empty site list disabled the alarm. `--scan-control` adds a third temporary profile. It performs real permission and page checks. In place of the final discard call it increments `would_discard` and applies the same four-candidate limit. This counter does not guarantee browser acceptance of a discard. A discarded tab in either control profile fails the test.

We recorded [raw data for three profiles](../benchmarks/chrome-v2/scan-control.jsonl) using Chrome for Testing 156.0.8078.4. All three profiles shared four logical processors and had the same 24 local tabs and 12 forms.

```bash
taskset -c 4,5,10,11 python3 scripts/bench_tabs.py --chrome "$CHROME_FOR_TESTING" \
  --out /tmp/scan-control.jsonl --batch 24 --trials 1 --stages 1 --seconds 135 \
  --interval 5 --protected-percent 50 --first tavu --require-inspection --require-discard --scan-control
```

Each memory column shows the median of three RssAnon totals in the indicated time window.

| Profile | 65–75 s (MiB) | 125–135 s (MiB) | Inspections | Discards | Return (ms) |
|---|---:|---:|---:|---:|---:|
| Empty site list | 1,192.2 | 1,170.1 | 0 | 0 | 271.1 |
| Inspection only | 1,189.8 | 1,182.9 | 16 | 0 | 362.4 |
| Inspection and discard | 1,189.7 | 1,176.3 | 16 | 8 | 3,305.7 |

Both active profiles inspected 16 pages. The inspection-only profile recorded eight possible discards. Tavu actually discarded eight tabs. All three profiles preserved all 12 form values. In the last window Tavu used 6.6 MiB less anonymous memory than inspection alone and 6.2 MiB more than the empty site list. This measurement combines costs of code running on inspected pages and the background worker.

All three profiles had the extension installed, so we did not measure the memory cost of installation alone. After a discard the same candidates may not be selected in later alarms. System load was high and tab return was measured once per profile in sequence. There are too few repetitions to generalize Tavu’s 3.3-second return time or memory differences to other workloads.

## Permission queries within one alarm

The worker reuses the response from a successful `chrome.permissions.contains` call only during that alarm for the same protocol, host and port. Denials also remain valid for that round. If the query fails the worker skips that tab and asks again for the next one. Revoking permission or changing a local setting interrupts the scan. Responses are never written to disk.

Every document undergoes its own origin, visibility, form and ARIA checks. The worker rereads tab state and preferences before discarding. In a test protecting half of 24 synthetic tabs from one origin, it inspected the first eight pages and discarded four tabs. Version `dd7cb89` made eight permission queries while the current worker made one. The next alarm queried permission again. This comparison counts only API calls. The real Chrome experiment with three profiles preceded this change.

## Next steps

Repeat the three-stage 12, 24 and 36 tab test with alternating browser launch order. When comparing 0.1.0 and 0.2.0 vary the proportion of protected pages and measure inspections per alarm, CPU time, pages remaining in memory and tab return latency together. Exclude private user profiles from this experiment.
