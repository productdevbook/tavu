"""Local Chromium experiments with ephemeral profiles and a private DevTools pipe."""

import contextlib
import http.server
import json
import os
import select
import shlex
import signal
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
            raise ValueError(f"Tarayıcı başlatılamadı — {(root / 'log').read_text()[-600:]}")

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
                    raise ValueError("Tarayıcı beklenmedik biçimde kapandı")
                self.buffer += buf
            line, self.buffer = self.buffer.split(b"\0", 1)
            response = json.loads(line)
            if response.get("id") == self.seq:
                if "error" in response:
                    raise ValueError(f"Tarayıcı işlem hatası — {response}")
                return response["result"]

    def resources(self):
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


PAGE = b"""<!doctype html><meta charset="utf-8"><title>loading</title>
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
document.title = 'ready-' + sum;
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


def ready(browser, targets):
    info = browser.call("Target.getTargets")["targetInfos"]
    titles = {t["targetId"]: t.get("title") for t in info}
    return all(titles.get(target) == expected for target, expected in targets.items())


def peak_resources(samples):
    """Keep the highest observed browser-tree resources during the settle window."""
    if not samples:
        raise ValueError("Tarayıcı kaynak örneği yok")
    return {
        key: max(sample[key] for sample in samples)
        for key in ("anon_rss_kib", "processes", "cpu_seconds")
    }


def measure_pages(program, flags, port, count, sites, wait, timeout):
    with tempfile.TemporaryDirectory() as profile:
        start = time.monotonic()
        browser = Chromium(program, Path(profile), flags)
        try:
            targets = {}
            for i in range(count):
                host = "127.0.0.1" if sites == 1 else f"site{i % sites}.test"
                url = f"http://{host}:{port}/?{i}"
                target = browser.call("Target.createTarget", {"url": url, "background": True})
                targets[target["targetId"]] = f"ready-{301 + i}"
            while not ready(browser, targets):
                if time.monotonic() - start > timeout:
                    raise TimeoutError("Yerel test sayfaları yüklenemedi")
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
            if not ready(browser, targets):
                raise ValueError("Test sekmelerinden biri kapandı veya yeniden yüklendi")
            metrics = peak_resources(snapshots)
            return dict(seconds=elapsed, **metrics), browser.version
        finally:
            browser.close()


def browser_search(a, program, target):
    from .optimize import joint_choice

    if not (1 <= a.sites <= a.tabs <= 100) or not (0 <= a.settle <= 300):
        raise ValueError("1 ≤ site sayısı ≤ sekme sayısı ≤ 100 ve 0 ≤ bekleme ≤ 300 gerekli")
    options = {
        "release": [],
        "workers6": ["--renderer-process-limit=6"],
        "workers10": ["--renderer-process-limit=10"],
    }
    if a.cases or a.verify_cases or a.stdin or a.tree_ms:
        raise ValueError("Tarayıcı testi yerel sayfalarla çalışır. --tabs ve --sites kullanın.")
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
                        if sample["anon_rss_kib"] <= 0 or sample["processes"] <= 0:
                            raise ValueError("Tarayıcı belleği ölçülemedi")
                    except (OSError, ValueError, subprocess.SubprocessError) as error:
                        if name == "release":
                            raise
                        rejected[name] = str(error)
                        del rows[name]
                        continue
                    rows[name].append(sample)
                    print(
                        f"{run + 1}/{a.runs} {name} · {sample['seconds']:.2f} s · "
                        f"{sample['anon_rss_kib'] / 1024:.1f} MiB RssAnon",
                        file=sys.stderr,
                        flush=True,
                    )
        finally:
            server.shutdown()
    medians = medians_of(rows)
    goal = getattr(a, "goal", "both")
    selected, evidence = joint_choice([rows], [medians], "anon_rss_kib", goal)
    report = dict(
        runtime="chromium",
        goal=goal,
        tavu=VERSION,
        version=version,
        tabs=a.tabs,
        sites=a.sites,
        settle_seconds=a.settle,
        memory_sampling_ms=250,
        recommended=selected,
        flags=options[selected],
        rejected=rejected,
        memory="anon_rss_kib",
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
    print("Yeni profil kullanılacak. Bellek ölçüsü süreçlerin tepe RssAnon toplamıdır.")
