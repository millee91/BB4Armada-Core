#!/usr/bin/env python3
"""Public folder-build updater. Runtime versions are separate from user data."""
import fcntl
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import stat
import subprocess
import sys
import tarfile
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request

REPO = "millee91/BB4Armada"
API = "https://api.github.com/repos/" + REPO
TAG_RE = re.compile(r"bloodborne-armada-(\d{8})-(\d+)(?:-a(\d+))?\Z")
ARCHIVE = "bloodborne-linux-arm64.tar.gz"
CHECKSUMS = "SHA256SUMS"
ARCHIVE_ROOT = "bloodborne-linux-arm64"
PERSISTENT = {"game", "aot", "data", "tune.env", "launch.log", ".bb-updates"}
def has_graphical_session():
    if os.environ.get("WAYLAND_DISPLAY") or os.environ.get("DISPLAY"):
        return True
    runtime = os.environ.get("XDG_RUNTIME_DIR")
    if runtime:
        for socket in sorted(Path(runtime).glob("wayland-*")):
            if socket.is_socket():
                os.environ["WAYLAND_DISPLAY"] = socket.name
                return True
    return False


def ui_backends():
    if not has_graphical_session():
        return []
    order = ("kdialog", "zenity") if os.environ.get("KDE_FULL_SESSION") or "KDE" in os.environ.get("XDG_CURRENT_DESKTOP", "").upper() else ("zenity", "kdialog")
    return [name for name in order if shutil.which(name)]


GUI = bool(ui_backends())
LOG_PATH = None


def log_event(message):
    if LOG_PATH is not None:
        try:
            with LOG_PATH.open("a", encoding="utf-8") as out:
                out.write(time.strftime("%Y-%m-%d %H:%M:%S") + " " + message.replace(chr(10), " ") + chr(10))
        except OSError:
            pass


def ui_environment():
    blocked = {"LD_LIBRARY_PATH", "LD_PRELOAD", "QT_PLUGIN_PATH",
               "QT_QPA_PLATFORM_PLUGIN_PATH", "BB_THD_TOKEN",
               "BB_SHADNET_PASSWORD", "BB_SHADNET_TOKEN", "BB_UPDATE_TOKEN"}
    return {k: v for k, v in os.environ.items() if k not in blocked}


def dialog(kind, message):
    """Return True/False for a choice, or None when no dialog could be shown."""
    for backend in ui_backends():
        if backend == "kdialog":
            option = {"question": "--yesno", "error": "--error", "info": "--msgbox"}[kind]
            cmd = [backend, "--title", "BB4Armada updater", option, message]
        else:
            option = {"question": "--question", "error": "--error", "info": "--info"}[kind]
            cmd = [backend, option, "--title=BB4Armada updater", "--no-markup", "--text=" + message]
        try:
            result = subprocess.run(cmd, env=ui_environment(), stdout=subprocess.DEVNULL,
                                    stderr=subprocess.PIPE, text=True)
        except OSError as exc:
            log_event("Dialog " + backend + " failed: " + str(exc))
            continue
        if result.returncode == 0:
            return True
        diagnostic = (result.stderr or "").lower()
        if result.returncode == 1 and not any(s in diagnostic for s in
                ("cannot open display", "could not connect to display", "could not load the qt platform", "failed to initialize", "no display")):
            return False
        log_event("Dialog " + backend + " failed with exit " + str(result.returncode))
    return None


def version(tag):
    m = TAG_RE.fullmatch(tag or "")
    return tuple(int(x or 1) for x in m.groups()) if m else None


def stamp(path):
    try:
        tag = (path / "release-tag.txt").read_text().strip()
        return tag if version(tag) else None
    except OSError:
        return None


def atomic_write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    fd, name = tempfile.mkstemp(dir=path.parent, prefix=".tmp-")
    try:
        with os.fdopen(fd, "w") as out:
            out.write(data)
            out.flush()
            os.fsync(out.fileno())
        os.replace(name, path)
    finally:
        if os.path.exists(name):
            os.unlink(name)


def read_state(path):
    try:
        obj = json.loads(path.read_text())
        if isinstance(obj, dict):
            return obj
    except (OSError, ValueError):
        pass
    return {}


def say(message, error=False, dialog=False):
    log_event(message)
    print(message, file=sys.stderr if error else sys.stdout, flush=True)
    if GUI and dialog:
        show_dialog("error" if error else "info", message)


# Separate name keeps the public say() argument compatible.
show_dialog = dialog


def question(message):
    if GUI:
        return show_dialog("question", message)
    if sys.stdin.isatty():
        return input(message + " [y/N] ").strip().lower() in {"y", "yes", "j", "ja"}
    return None


class SafeRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        dest = urllib.parse.urlsplit(newurl)
        if dest.scheme != "https" or not dest.hostname or not (
            dest.hostname == "github.com" or dest.hostname.endswith(".github.com")
            or dest.hostname.endswith(".githubusercontent.com")
        ):
            raise ValueError("Unexpected GitHub download redirect")
        redirect = super().redirect_request(req, fp, code, msg, headers, newurl)
        if redirect:
            redirect.remove_header("Authorization")
        return redirect


OPENER = urllib.request.build_opener(SafeRedirect())


def request(url, asset=False, timeout=8):
    if not (url.startswith(API + "/") or (asset and url.startswith("https://github.com/" + REPO + "/releases/download/"))):
        raise ValueError("Unexpected GitHub API URL")
    req = urllib.request.Request(url, headers={
        "Accept": "application/octet-stream" if asset else "application/vnd.github+json",
        "User-Agent": "BB4Armada-updater",
        "X-GitHub-Api-Version": "2022-11-28",
    })
    return OPENER.open(req, timeout=timeout)


def get_json(url):
    with request(url) as res:
        return json.load(res)


def latest_release():
    # All Bloodborne builds here are prereleases; /releases/latest would miss them.
    for page in range(1, 4):
        rows = get_json(API + "/releases?per_page=100&page=" + str(page))
        if not isinstance(rows, list):
            raise ValueError("Unexpected GitHub releases response")
        candidates = []
        for r in rows:
            tag = r.get("tag_name")
            v = version(tag)
            if not v or r.get("draft") or not r.get("published_at"):
                continue
            assets = {a.get("name"): a for a in r.get("assets", []) if a.get("state") == "uploaded"}
            if ARCHIVE not in assets or CHECKSUMS not in assets:
                continue
            if not all(isinstance(assets[n].get("id"), int) for n in (ARCHIVE, CHECKSUMS)):
                continue
            candidates.append((v, tag, assets))
        if candidates:
            return max(candidates, key=lambda x: x[0])
        if len(rows) < 100:
            break
    return None


def download(asset, path, progress=None):
    total = int(asset.get("size") or 0)
    count = 0
    digest = hashlib.sha256()
    url = asset.get("browser_download_url", "")
    prefix = "https://github.com/" + REPO + "/releases/download/"
    if not url.startswith(prefix):
        raise ValueError("Unexpected public asset URL")
    with request(url, asset=True, timeout=60) as res:
        if res.headers.get("Content-Type", "").startswith("application/json"):
            raise ValueError("GitHub returned asset metadata instead of a download")
        with path.open("xb") as out:
            while True:
                block = res.read(1024 * 1024)
                if not block:
                    break
                count += len(block)
                if total and count > total:
                    raise ValueError("Download exceeded the expected asset size")
                if not total and count > 4 * 1024**3:
                    raise ValueError("Unexpected download size")
                out.write(block)
                digest.update(block)
                if progress and total:
                    progress(min(95, int(count / total * 95)))
    if total and total != count:
        raise ValueError("Incomplete download")
    return digest.hexdigest()


def expected_hash(path):
    lines = path.read_text().splitlines()
    matches = []
    for line in lines:
        m = re.fullmatch(r"([0-9a-fA-F]{64}) [ *]" + re.escape(ARCHIVE), line)
        if m:
            matches.append(m[1].lower())
    if len(matches) != 1:
        raise ValueError("Missing or ambiguous runtime checksum")
    return matches[0]


def validate_runtime(path, tag):
    if stamp(path) != tag:
        raise ValueError("Release stamp does not match the selected release")
    for rel in ("updater.py", "bloodborne.sh", "app/bin/bb-probe",
                "app/bin/gpu/libbbgpu.so", "app/bin/gpu/libbbnet20.so", "app/bin/cpu/libbbcpu.so"):
        f = path / rel
        if not f.is_file() or f.stat().st_size == 0:
            raise ValueError("Missing runtime file: " + rel)
    for rel in ("bloodborne.sh", "app/bin/bb-probe"):
        if not os.access(path / rel, os.X_OK):
            raise ValueError("Runtime file is not executable: " + rel)
    with (path / "app/bin/bb-probe").open("rb") as f:
        header = f.read(20)
    if header[:6] != b"\x7fELF\x02\x01" or int.from_bytes(header[18:20], "little") != 183:
        raise ValueError("Not a Linux ARM64 runtime")


def extract_runtime(archive, dest, tag):
    # This release has a single root directory and regular files only.
    # Refuse symlinks, hardlinks, special files, traversal, and packaged user data.
    expanded = 0
    seen = set()
    with tarfile.open(archive, "r:gz") as tar:
        for member in tar:
            raw = member.name
            p = PurePosixPath(raw)
            if p.is_absolute() or ".." in p.parts or "\\" in raw or not p.parts or p.parts[0] != ARCHIVE_ROOT:
                raise ValueError("Unsafe archive path")
            parts = p.parts[1:]
            if not parts:
                if not member.isdir():
                    raise ValueError("Invalid archive root")
                continue
            if parts in seen:
                raise ValueError("Duplicate archive entry")
            seen.add(parts)
            if parts[0] in PERSISTENT:
                if len(parts) != 1 or not member.isdir() or parts[0] not in {"game","aot","data"}:
                    raise ValueError("Release unexpectedly contains persistent user files")
                continue
            target = dest.joinpath(*parts)
            if member.isdir():
                target.mkdir(parents=True, exist_ok=True)
            elif member.isfile():
                expanded += member.size
                if expanded > 8 * 1024**3:
                    raise ValueError("Runtime archive is too large")
                target.parent.mkdir(parents=True, exist_ok=True)
                with tar.extractfile(member) as src, target.open("xb") as out:
                    shutil.copyfileobj(src, out, length=1024 * 1024)
                target.chmod(member.mode & 0o777)
            else:
                raise ValueError("Unsupported archive member type")
    validate_runtime(dest, tag)


class Progress:
    def __enter__(self):
        self.proc = None
        if GUI and shutil.which("zenity"):
            self.proc = subprocess.Popen(
                ["zenity", "--progress", "--title=BB4Armada updater",
                 "--text=Downloading and verifying the new ARM64 runtime...",
                 "--percentage=0", "--auto-close", "--no-cancel"],
                env=ui_environment(), stdin=subprocess.PIPE, text=True, stdout=subprocess.DEVNULL)
        return self

    def write(self, pct):
        if self.proc and self.proc.poll() is None:
            try:
                self.proc.stdin.write(str(pct) + "\n")
                self.proc.stdin.flush()
            except (BrokenPipeError, OSError):
                pass

    def __exit__(self, *exc):
        if self.proc:
            self.write(100)
            try:
                self.proc.wait(timeout=2)
            except subprocess.TimeoutExpired:
                self.proc.terminate()
                self.proc.wait()
            try:
                self.proc.stdin.close()
            except (BrokenPipeError, OSError):
                pass


class Installation:
    def __init__(self, root):
        self.root = root
        self.base = root / ".bb-updates"
        self.base.mkdir(mode=0o700, exist_ok=True)
        self.versions = self.base / "versions"
        self.versions.mkdir(mode=0o700, exist_ok=True)
        self.state_path = self.base / "state.json"
        self.state = read_state(self.state_path)

    def save(self):
        atomic_write(self.state_path, json.dumps(self.state) + "\n")

    def runtime(self, tag):
        if version(tag):
            p = self.versions / tag
            if p.is_dir() and not p.is_symlink() and (p / ".ready").is_file() and stamp(p) == tag:
                return p
        return self.root

    def active(self):
        return self.runtime(self.state.get("active"))

    def install(self, release):
        _, tag, assets = release
        destination = self.versions / tag
        if self.runtime(tag) != self.root:
            validate_runtime(destination, tag)
        else:
            if destination.exists() or destination.is_symlink():
                raise ValueError("An incomplete version directory exists; refusing to overwrite it")
            with tempfile.TemporaryDirectory(prefix=".download-", dir=self.base) as tmp, Progress() as progress:
                tmp = Path(tmp)
                archive, sums = tmp / ARCHIVE, tmp / CHECKSUMS
                download(assets[CHECKSUMS], sums)
                expected = expected_hash(sums)
                if download(assets[ARCHIVE], archive, progress.write) != expected:
                    raise ValueError("SHA256 verification failed")
                stage = tmp / "runtime"
                stage.mkdir()
                extract_runtime(archive, stage, tag)
                for name in ("game", "aot", "data"):
                    (self.root / name).mkdir(exist_ok=True)
                    (stage / name).symlink_to(self.root / name, target_is_directory=True)
                for name in ("tune.env", "launch.log"):
                    (stage / name).symlink_to(self.root / name)
                (stage / ".ready").touch()
                os.rename(stage, destination)
        previous = self.active()
        self.state.update(active=tag, previous=None if previous == self.root else stamp(previous),
                          skipped=None, declined=None)
        self.save()
        # Delete only obsolete updater-managed runtime copies; never the root installation or data.
        keep = {self.state.get("active"), self.state.get("previous")}
        for p in self.versions.iterdir():
            if version(p.name) and p.name not in keep and self.runtime(p.name) != self.root:
                try:
                    shutil.rmtree(p)
                except OSError:
                    pass

    def rollback(self):
        previous = self.state.get("previous")
        current = self.active()
        if "previous" not in self.state or current == self.root:
            raise ValueError("No previous managed version to restore")
        old = self.runtime(previous)
        if previous is not None and old == self.root:
            raise ValueError("Previous runtime no longer exists")
        self.state.update(active=previous, previous=None, skipped=stamp(current))
        self.save()
        return old


def handle_update(install, manual=False, check_only=False):
    release = latest_release()
    current = stamp(install.active())
    log_event("Check current=" + str(current) + " latest=" + str(release[1] if release else None))
    if not release or (version(current) and release[0] <= version(current)):
        if manual or check_only:
            say("Already up to date" + (": " + current if current else "."), dialog=True)
        return
    _, tag, _ = release
    if check_only:
        say("Update available: " + tag, dialog=True)
        return
    if not manual:
        if tag == install.state.get("skipped"):
            return
        answer = question("A new BB4Armada build is available.\n" + tag + "\nInstall before playing?")
        if answer is False:
            log_event("Update declined: " + tag)
            return
        if answer is None:
            say("No graphical update prompt is available; installing the verified update automatically.")
    install.install(release)
    say("Update installed: " + tag, dialog=GUI)


def main():
    global LOG_PATH
    args = sys.argv[1:]
    root = Path(os.environ.get("BB_UPDATE_ROOT", str(Path(__file__).resolve().parent))).resolve()
    install = Installation(root)
    LOG_PATH = install.base / "updater.log"
    log_event("Launch root=" + str(root) + " ui=" + ",".join(ui_backends()))
    manual_flags = {"--update-login", "--check-update", "--update", "--rollback"}
    modes = [a for a in args if a in manual_flags]
    if len(modes) > 1:
        raise ValueError("Specify only one update command")
    mode = modes[0] if modes else None
    # The latest verified updater can evolve without replacing the Steam shortcut.
    active_updater = install.active() / "updater.py"
    if mode != "--rollback" and active_updater.resolve() != Path(__file__).resolve():
        os.environ["BB_UPDATE_ROOT"] = str(root)
        os.execv(sys.executable, [sys.executable, str(active_updater), *args])
    fd = os.open(install.base / "run.lock", os.O_CREAT | os.O_RDWR, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        say("BB4Armada or its updater is already running.", error=True, dialog=True)
        return 1
    try:
        # Read state under lock after any preceding updater has completed.
        install.state = read_state(install.state_path)
        if mode == "--rollback":
            old = install.rollback()
            say("Restored " + (stamp(old) or "the original folder build"), dialog=True)
            return 0
        if mode == "--update-login":
            say("Public updates do not require login.", dialog=True)
            return 0
        skip = "--no-update" in args or "--offline" in args
        args = [a for a in args if a != "--no-update"]
        if mode or not skip:
            try:
                handle_update(install, manual=mode == "--update", check_only=mode == "--check-update")
            except (OSError, ValueError, tarfile.TarError, urllib.error.URLError, subprocess.SubprocessError) as exc:
                say("Update unavailable; existing runtime is unchanged. " + str(exc), True, bool(mode))
                if mode:
                    return 1
        if mode:
            return 0
        target = install.active() / "bloodborne.sh"
        os.environ.pop("BB_UPDATE_TOKEN", None)
        os.environ["BB_UPDATE_ROOT"] = str(root)
        os.environ["BB_UPDATE_DISPATCHED"] = "1"
        # Keep the installation locked throughout gameplay and any THD re-exec.
        os.set_inheritable(fd, True)
        os.execv(str(target), [str(target), *args])
    finally:
        os.close(fd)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError, urllib.error.URLError) as exc:
        say("BB4Armada updater: " + str(exc), True, True)
        sys.exit(1)
