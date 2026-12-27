"""Local Chromium experiments with ephemeral profiles and a private DevTools pipe."""

import contextlib
import http.server
import json
import os
import select
import shlex
import signal
import statistics
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

from . import VERSION
from .backend import core_path
from .measure import descendants, medians_of
from .report import write_report
from .verify import seal, verify_bundle


class Chromium:
    def __init__(self, path, root, flags):
        self.buffer = b""
        self.seq = 0
        input_fd, self.writer = os.pipe()
        self.reader, output_fd = os.pipe()
        env = os.environ.copy()
        sandbox = "/opt/google/chrome/chrome-sandbox"
        if Path(sandbox).exists():
            env.setdefault("CHROME_DEVEL_SANDBOX", sandbox)
        args = [
            path,
            "--remote-debugging-pipe",
            "--headless=new",
            "--no-first-run",
            "--no-default-browser-check",
            "--disable-background-networking",
            "--disable-component-update",
            "--disable-sync",
            "--disable-default-apps",
            "--disable-dev-shm-usage",
            "--disable-gpu",
            "--no-proxy-server",
            "--password-store=basic",
            "--host-resolver-rules=MAP *.test 127.0.0.1, MAP * ~NOTFOUND, EXCLUDE 127.0.0.1",
            f"--user-data-dir={root / 'profile'}",
            *flags,
            "about:blank",
        ]
        # Chromium consumes descriptors 3/4. Keep them private to the test process.
        setup = (
            "import os,sys; r,w=map(int,sys.argv[1:3]); a=os.dup(r); b=os.dup(w); "
            "os.dup2(a,3); os.dup2(b,4); os.set_inheritable(3,True); os.set_inheritable(4,True); os.execv(sys.argv[3],sys.argv[3:])"
        )
        core = core_path("tavu-runner")
        launcher = [core, "chrome"] if core else [sys.executable, "-c", setup]
        if not core and getattr(sys, "frozen", False):
            launcher = ["python3", "-c", setup]
        try:
            with (root / "log").open("w") as log:
                self.proc = subprocess.Popen(
                    [*launcher, str(input_fd), str(output_fd), *args],
                    env=env,
                    pass_fds=(input_fd, output_fd),
                    start_new_session=True,
                    stdout=subprocess.DEVNULL,
                    stderr=log,
                )
        except BaseException:
            for fd in (input_fd, self.writer, self.reader, output_fd):
                os.close(fd)
            raise
        os.close(input_fd)
        os.close(output_fd)
        try:
            self.version = self.call("Browser.getVersion")["product"]
        except BaseException as error:
            self.close()
            if not isinstance(error, Exception):
                raise
            raise ValueError(f"Could not start browser · {(root / 'log').read_text()[-600:]}")

    def close(self):
        with contextlib.suppress(Exception):
            self.call("Browser.close")
        try:
            self.proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            with contextlib.suppress(ProcessLookupError):
                os.killpg(self.proc.pid, signal.SIGKILL)
            self.proc.wait()
        os.close(self.writer)
        os.close(self.reader)

    def call(self, method, params=None, session=None):
        self.seq += 1
        msg = dict(id=self.seq, method=method, params=params or {})
        if session:
            msg["sessionId"] = session
        os.write(self.writer, json.dumps(msg).encode() + b"\0")
        end = time.monotonic() + 15
        while True:
            while b"\0" not in self.buffer:
                remaining = end - time.monotonic()
                if remaining <= 0 or not select.select([self.reader], [], [], remaining)[0]:
                    raise TimeoutError(method)
                buf = os.read(self.reader, 65536)
                if not buf:
                    raise ValueError("Browser exited unexpectedly")
                self.buffer += buf
            line, self.buffer = self.buffer.split(b"\0", 1)
            response = json.loads(line)
            if response.get("id") == self.seq:
                if "error" in response:
                    raise ValueError(f"Browser operation failed · {response}")
                return response["result"]

    def resources(self):
        if sys.platform == "darwin":
            from .darwin import resources

            return resources(self.proc.pid)
        anon = 0
        count = 0
        ticks = 0
        for pid in [self.proc.pid, *descendants(self.proc.pid)]:
            try:
                status = Path(f"/proc/{pid}/status").read_text()
                stat = Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()
            except (FileNotFoundError, ProcessLookupError):
                continue
            ticks += sum(map(int, stat[11:15]))
            for line in status.splitlines():
                if line.startswith("RssAnon:"):
                    count += 1
                    anon += int(line.split()[1])
        return dict(
            anon_rss_kib=anon, processes=count, cpu_seconds=ticks / os.sysconf("SC_CLK_TCK")
        )


PAGE = b"""<!doctype html><html lang="en"><meta charset="utf-8"><title>loading</title>
<h1>Local Tavu fixture</h1><main></main>
<script>
const i = Number(location.search.slice(1));
const data = window.data = new Uint8Array(8 * 1024 * 1024);
for (let p = 0; p < data.length; p += 4096) data[p] = i+1;
const root = document.querySelector("main");
for (let j = 0; j < 300; j++) {
  const item = document.createElement('p');
  item.textContent = 'Local record ' + j;
  root.appendChild(item);
}
const sum = data[4096] + root.childElementCount;
document.title = 'ready-' + sum + '/' + performance.timeOrigin + '/' + Math.random();
</script>"""


class Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.send_header("Content-Length", str(len(PAGE)))
        self.end_headers()
        self.wfile.write(PAGE)

    def log_message(self, *args):
        pass


def page_titles(browser, targets):
    info = browser.call("Target.getTargets")["targetInfos"]
    titles = {t["targetId"]: t.get("title", "") for t in info}
    if all(
        titles.get(target, "").startswith(expected + "/") for target, expected in targets.items()
    ):
        return {target: titles[target] for target in targets}
    return None


def switch_pages(browser, titles, urls):
    # Measure activation through the second animation frame, excluding attachment.
    ids = list(titles)
    delays = []
    for index in dict.fromkeys((0, len(ids) // 2, len(ids) - 1)):
        target = ids[index]
        session = browser.call("Target.attachToTarget", {"targetId": target, "flatten": True})[
            "sessionId"
        ]
        try:
            start = time.monotonic()
            browser.call("Target.activateTarget", {"targetId": target})
            result = browser.call(
                "Runtime.evaluate",
                {
                    "expression": """new Promise(resolve => requestAnimationFrame(() =>
                    requestAnimationFrame(() => resolve([
                        document.title, document.visibilityState,
                        document.readyState, location.href, document.querySelector("main")?.childElementCount,
                        window.data?.[4096], window.data?.length
                    ]))))""",
                    "returnByValue": True,
                    "awaitPromise": True,
                },
                session,
            )
            delays.append(time.monotonic() - start)
            if result.get("result", {}).get("value") != [
                titles[target],
                "visible",
                "complete",
                urls[target],
                300,
                index + 1,
                8 * 1024 * 1024,
            ]:
                raise ValueError("Page state changed on return to the tab")
        finally:
            browser.call("Target.detachFromTarget", {"sessionId": session})
    return statistics.median(delays)


def peak_resources(samples):
    """Keep the highest observed browser-tree resources during the settle window."""
    if not samples:
        raise ValueError("No browser resource samples")
    memory = "footprint_kib" if "footprint_kib" in samples[0] else "anon_rss_kib"
    return {
        key: max(sample[key] for sample in samples)
        for key in (memory, "processes", "cpu_seconds")
    }


def measure_pages(program, flags, port, count, sites, wait, timeout):
    with tempfile.TemporaryDirectory() as profile:
        start = time.monotonic()
        browser = Chromium(program, Path(profile), flags)
        try:
            startup = time.monotonic() - start
            targets = {}
            urls = {}
            for i in range(count):
                host = "127.0.0.1" if sites == 1 else f"site{i % sites}.test"
                url = f"http://{host}:{port}/?{i}"
                target = browser.call("Target.createTarget", {"url": url, "background": True})
                urls[target["targetId"]] = url
                targets[target["targetId"]] = f"ready-{301 + i}"
            while not (titles := page_titles(browser, targets)):
                if time.monotonic() - start > timeout:
                    raise TimeoutError("Local test pages failed to load")
                time.sleep(0.025)
            elapsed = time.monotonic() - start
            settle_end = time.monotonic() + wait
            snapshots = [browser.resources()]
            while True:
                remaining = settle_end - time.monotonic()
                if remaining <= 0:
                    break
                time.sleep(min(0.25, remaining))
                snapshots.append(browser.resources())
            switch = switch_pages(browser, titles, urls)
            if page_titles(browser, targets) != titles:
                raise ValueError("A test tab closed or reloaded")
            metrics = peak_resources(snapshots)
            return dict(
                seconds=elapsed, startup_seconds=startup, switch_seconds=switch, **metrics
            ), browser.version
        finally:
            browser.close()


def budget_launcher(source, output, release_renderers):
    """Create an isolated desktop profile for a local Tavu Chromium build."""
    app = source / "out/Tavu/Chromium.app"
    mac = sys.platform == "darwin"
    program = app / "Contents/MacOS/Chromium" if mac else source / "out/Tavu/chrome"
    if not program.is_file() or not os.access(program, os.X_OK):
        raise ValueError(f"Build Chromium first. Missing executable · {program}")
    target = output.absolute()
    if target.exists() or target.is_symlink():
        raise ValueError(f"Output already exists · {target}")
    flags = ["--enable-features=TavuTabBudget", "--no-first-run", "--no-default-browser-check"]
    if release_renderers:
        flags.append("--disable-features=TransientKeepAlivePolicy")
    command = ["/usr/bin/open", "-n", "-a", str(app), "--args"] if mac else [str(program)]
    name = "Tavu Chromium.command" if mac else "run"
    script = (
        '#!/bin/sh\nset -eu\nroot=$(CDPATH= cd -P -- "$(dirname -- "$0")" && pwd)\n'
        'test -f "$root/profile/Local State" || { echo "Missing Tavu profile" >&2; exit 1; }\n'
        "exec " + shlex.join([*command, *flags]) + ' --user-data-dir="$root/profile"\n'
    )
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=target.parent) as temp:
        bundle = Path(temp) / "bundle"
        bundle.mkdir(mode=0o700)
        profile = bundle / "profile"
        profile.mkdir(mode=0o700)
        mode = {"state": 2, "aggressiveness": 1}
        (profile / "Local State").write_text(
            json.dumps({"performance_tuning": {"high_efficiency_mode": mode}}) + "\n"
        )
        (bundle / name).write_text(script)
        (bundle / name).chmod(0o700)
        bundle.rename(target)
    print(f"Chromium launcher → {target / name}")
    print("Memory Saver is enabled in a separate profile. Inactive tabs may reload.")


def browser_options(tabs, sites):
    options = {
        "release": [],
        "workers6": ["--renderer-process-limit=6"],
        "workers10": ["--renderer-process-limit=10"],
    }
    if tabs > sites:
        options["per-site"] = ["--process-per-site"]
    return options


def validate_browser(report):
    tabs, sites = report["tabs"], report["sites"]
    if type(tabs) is not int or type(sites) is not int or not 1 <= sites <= tabs <= 100:
        raise ValueError("Invalid browser workload")
    options = browser_options(tabs, sites)
    if report["recommended"] not in options or report["flags"] != options[report["recommended"]]:
        raise ValueError("Browser settings disagree with the selection")
    samples = report["samples"]
    if (
        len(samples) != 1
        or not set(samples[0]).issubset(options)
        or report.get("platform", "linux") not in ("linux", "darwin")
        or report["memory"] != ("footprint_kib" if report.get("platform") == "darwin" else "anon_rss_kib")
    ):
        raise ValueError("Invalid browser candidates")
    mode = report.get("switch_check")
    if mode not in (None, "two-frames") or ("per-site" in samples[0] and not mode):
        raise ValueError("Missing tab return check")
    for rows in samples[0].values():
        for row in rows:
            if not mode and not {"startup_seconds", "switch_seconds"}.intersection(row):
                continue
            if (
                not mode
                or any(
                    type(row.get(k)) not in (int, float) or not 0 < row[k] < float("inf")
                    for k in ("startup_seconds", "switch_seconds")
                )
                or row["startup_seconds"] > row["seconds"]
            ):
                raise ValueError("Invalid browser startup or tab return time")


def browser_search(a, program, target):
    from .optimize import joint_choice

    if not (1 <= a.sites <= a.tabs <= 100) or not (0 <= a.settle <= 300):
        raise ValueError("Requires 1 ≤ sites ≤ tabs ≤ 100 and 0 ≤ wait ≤ 300")
    options = browser_options(a.tabs, a.sites)
    memory = "footprint_kib" if sys.platform == "darwin" else "anon_rss_kib"
    label = "physical footprint" if sys.platform == "darwin" else "RssAnon"
    if a.cases or a.verify_cases or a.stdin or a.tree_ms:
        raise ValueError("Browser tests use local pages. Use --tabs and --sites.")
    rows = {k: [] for k in options}
    rejected = {}
    with http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            for run in range(a.runs):
                names = list(rows)
                r = run % len(names)
                for name in names[r:] + names[:r]:
                    try:
                        sample, version = measure_pages(
                            program,
                            options[name],
                            server.server_port,
                            a.tabs,
                            a.sites,
                            a.settle,
                            a.timeout,
                        )
                        if sample[memory] <= 0 or sample["processes"] <= 0:
                            raise ValueError("Could not measure browser memory")
                    except (OSError, ValueError, subprocess.SubprocessError) as error:
                        if name == "release":
                            raise
                        rejected[name] = str(error)
                        del rows[name]
                        continue
                    rows[name].append(sample)
                    print(
                        f"{run + 1}/{a.runs} {name} · {sample['seconds']:,.2f} s · "
                        f"{sample[memory] / 1024:,.1f} MiB {label}",
                        file=sys.stderr,
                        flush=True,
                    )
        finally:
            server.shutdown()
    medians = medians_of(rows)
    goal = getattr(a, "goal", "both")
    selected, evidence = joint_choice([rows], [medians], memory, goal)
    report = dict(
        runtime="chromium",
        goal=goal,
        tavu=VERSION,
        version=version,
        tabs=a.tabs,
        sites=a.sites,
        settle_seconds=a.settle,
        memory_sampling_ms=250,
        switch_check="two-frames" if "switch_seconds" in medians["release"] else None,
        recommended=selected,
        flags=options[selected],
        rejected=rejected,
        memory=memory,
        platform=sys.platform,
        medians=[medians],
        samples=[rows],
        comparison=evidence,
        runs=a.runs,
    )
    launcher = (
        '#!/bin/sh\nset -eu\nroot=$(CDPATH= cd -P -- "$(dirname -- "$0")" && pwd)\n'
        "exec "
        + shlex.join([str(program), *options[selected]])
        + ' --user-data-dir="$root/profile" "$@"\n'
    )
    with tempfile.TemporaryDirectory(dir=target.parent) as temp:
        bundle = Path(temp) / "bundle"
        bundle.mkdir(mode=0o700)
        (bundle / "report.json").write_text(json.dumps(report, indent=2) + "\n")
        write_report(bundle / "report.html", [(program.name, report)])
        (bundle / "run").write_text(launcher)
        (bundle / "run").chmod(0o700)
        seal(bundle, goal)
        verify_bundle(bundle)
        bundle.rename(target)
    print(f"Chromium · {selected} → {target / 'run'}")
    print(f"The test uses a fresh profile and measures peak total {label} across processes.")
