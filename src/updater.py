"""Find, download and install new releases from inside the app.

Only the project's own GitHub releases are used. A download is installed only if its size and SHA-256 match
what GitHub lists for that release. Nothing is downloaded or installed until the person using the app asks.
"""
import collections, glob, hashlib, http.client, json, os, pathlib, platform, re, shutil, ssl, subprocess, sys
import tempfile, threading, time, urllib.error, urllib.request

REPO = "tee-bee/icon-combiner"
API = f"https://api.github.com/repos/{REPO}/releases/latest"
FILES = f"https://github.com/{REPO}/releases/download"
PAGE = f"https://github.com/{REPO}/releases"
HERE = os.path.dirname(os.path.abspath(__file__))
DEB_HOME = "/usr/share/icon-combiner"
TEMP = "icon-combiner-update-"

Release = collections.namedtuple("Release", "version tag file size sha256")      # file is None when run from source
View = collections.namedtuple("View", "text buttons progress")      # buttons: [(label, function)], the main one last


class Problem(Exception):
    """Something went wrong; the message is shown in the window."""


class Manual(Problem):
    """The app can't install this itself, so the checked file is opened for the person to finish."""


class Cancelled(Exception):
    pass


# ---- this copy of the app
def read_version():
    for d in (getattr(sys, "_MEIPASS", HERE), HERE, os.path.dirname(HERE)):
        try:
            with open(os.path.join(d, "VERSION"), encoding="utf-8") as f:
                return f.read().strip()
        except OSError:
            pass
    return "0"


VERSION = read_version()      # read once, because an update replaces the file while the app is open


def mac_bundle():
    """The .app folder this is running from, or None."""
    p = pathlib.Path(sys.executable).parents
    return str(p[2]) if len(p) > 2 and p[2].suffix == ".app" else None


def kind():
    """How this copy was installed: deb, windows, mac or source."""
    if sys.platform.startswith("linux"):
        return "deb" if HERE == DEB_HOME else "source"
    if getattr(sys, "frozen", False):
        if sys.platform == "win32" and os.path.exists(os.path.join(os.path.dirname(sys.executable), "unins000.exe")):
            return "windows"
        if sys.platform == "darwin" and mac_bundle():
            return "mac"
    return "source"


def file_name(v):
    return {"deb": f"icon-combiner_{v}_all.deb",
            "windows": f"IconCombiner-{v}-windows-setup.exe",
            "mac": f"IconCombiner-{v}-macos-{platform.machine()}.dmg"}.get(kind())


# ---- the one setting
def settings_file():
    home = os.path.expanduser("~")
    base = {"win32": os.environ.get("APPDATA") or home,
            "darwin": os.path.join(home, "Library", "Application Support")}.get(
                sys.platform, os.environ.get("XDG_CONFIG_HOME") or os.path.join(home, ".config"))
    return os.path.join(base, "icon-combiner", "settings.json")


def auto_check():
    try:
        with open(settings_file(), encoding="utf-8") as f:
            return json.load(f).get("check_on_start", True) is not False
    except (OSError, ValueError, AttributeError):
        return True


def set_auto_check(on):
    os.makedirs(os.path.dirname(settings_file()), exist_ok=True)
    with open(settings_file(), "w", encoding="utf-8") as f:
        json.dump({"check_on_start": bool(on)}, f)


# ---- GitHub
class SecureOnly(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not newurl.lower().startswith("https://"):
            raise urllib.error.URLError("redirected to an insecure address")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def web(url):
    tls = ssl.create_default_context()
    if sys.platform == "darwin" and os.path.exists("/etc/ssl/cert.pem"):
        tls.load_verify_locations("/etc/ssl/cert.pem")      # a packaged Python on a Mac finds no certificates itself
    req = urllib.request.Request(url, headers={"User-Agent": "IconCombiner"})
    return urllib.request.build_opener(SecureOnly, urllib.request.HTTPSHandler(context=tls)).open(req, timeout=20)


def explain(e):
    """A network error in words."""
    if isinstance(e, urllib.error.HTTPError):
        if e.code in (403, 429):
            return Problem("GitHub is limiting requests from your network. Try again in an hour.")
        return Problem(f"GitHub answered with error {e.code}. Try again later.")
    if isinstance(getattr(e, "reason", e), ssl.SSLError):
        return Problem("Couldn't make a secure connection to GitHub, so nothing was downloaded.")
    return Problem("Couldn't reach GitHub. Check your internet connection and try again.")


def number(v):
    n = [int(x) for x in v.split(".")]
    while n and not n[-1]:
        n.pop()
    return n


def check():
    """The newest release if it's newer than this copy, else None."""
    try:
        with web(API) as r:
            data = json.loads(r.read(4 << 20))
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return None      # no releases yet
        raise explain(e)
    except (OSError, http.client.HTTPException) as e:
        raise explain(e)
    except ValueError:
        raise Problem("GitHub sent an answer this app can't read. Try again later.")
    try:
        tag = data["tag_name"]
        if not re.fullmatch(r"v?\d+(\.\d+)*", tag, re.ASCII):
            return None      # not a version number, so there's nothing to compare
        v = tag.removeprefix("v")
        if number(v) <= number(VERSION):
            return None
        name = file_name(v)
        if not name:
            return Release(v, tag, None, 0, "")
        a = next((a for a in data["assets"] if a["name"] == name and a["state"] == "uploaded"), None)
        if a and a["size"] > 0 and re.fullmatch(r"sha256:[0-9a-f]{64}", a["digest"] or "", re.ASCII):
            return Release(v, tag, name, a["size"], a["digest"][7:])
    except (KeyError, TypeError, AttributeError):
        raise Problem("GitHub sent an answer this app can't read. Try again later.")
    raise Problem(f"Version {v} is out, but its file for this computer isn't ready yet. Try again later.")


def download(rel, progress=lambda f: None, cancel=None):
    """Fetch the release file into a private folder, check it, and return its path."""
    folder = tempfile.mkdtemp(prefix=TEMP)
    path = os.path.join(folder, rel.file)
    try:
        got, sha = 0, hashlib.sha256()
        with web(f"{FILES}/{rel.tag}/{rel.file}") as r, open(path, "wb") as f:
            while chunk := r.read(1 << 16):
                if cancel and cancel.is_set():
                    raise Cancelled
                got += len(chunk)
                if got > rel.size:
                    break
                sha.update(chunk)
                f.write(chunk)
                progress(got / rel.size)
        if got < rel.size:
            raise Problem("The download stopped before it finished, so nothing was installed. Try again.")
        if got > rel.size or sha.hexdigest() != rel.sha256:
            raise Problem("The download doesn't match the release on GitHub, so it was deleted.")
        return path
    except BaseException as e:
        shutil.rmtree(folder, ignore_errors=True)
        if isinstance(e, (urllib.error.URLError, http.client.HTTPException, ConnectionError, TimeoutError, ssl.SSLError)):
            raise explain(e)
        if isinstance(e, OSError):
            raise Problem(f"Couldn't save the download: {e.strerror or e}")
        raise


def clean_up():
    """Remove what earlier updates left behind. A day is long enough for any still running."""
    spots = [tempfile.gettempdir()]
    if kind() == "mac":
        spots.append(os.path.dirname(mac_bundle()))
    for s in spots:
        for d in glob.glob(os.path.join(glob.escape(s), TEMP + "*")) + glob.glob(os.path.join(glob.escape(s), "." + TEMP + "*")):
            try:
                if time.time() - os.stat(d).st_mtime > 86400:
                    shutil.rmtree(d, ignore_errors=True)
            except OSError:
                pass


# ---- installing. Each returns once the update is in place or, on Windows, once its installer has started.
def install_deb(path, rel):
    """Install through apt as root. The system asks for the password; this app never sees it."""
    helper = os.path.join(DEB_HOME, "install-update")
    if not shutil.which("pkexec"):
        raise Manual("Your package installer is opening the update. Choose Install there, then reopen Icon Combiner.")
    with open(path, "rb") as deb, tempfile.TemporaryFile("w+", errors="replace") as log:
        # The file goes in on standard input. The helper checks the copy it installs, so no one can swap it after ours.
        code = subprocess.run(["pkexec", helper, rel.sha256], stdin=deb, stdout=log, stderr=log).returncode
        log.seek(0)
        why = [ln[3:].strip() for ln in log if ln.startswith("E: ")]
    if code == 126:
        raise Cancelled
    if code == 127:
        raise Manual("Your password wasn't confirmed, so your package installer is opening the update instead. "
                     "Choose Install there, then reopen Icon Combiner.")
    if code:
        raise Problem("The update wasn't installed. " + (why[-1] if why else f"The installer stopped with code {code}."))


def child_env():
    """This process's environment without what PyInstaller added for itself."""
    env = {k: v for k, v in os.environ.items() if not k.startswith("_PYI")}
    env["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
    return env


def install_windows(path, _rel):
    """Start the installer, which waits for this app to close, replaces it and opens it again."""
    import ctypes
    ctypes.windll.kernel32.SetDllDirectoryW(None)      # PyInstaller's setting would be passed on
    try:
        subprocess.Popen([path, "/SILENT", "/NORESTART", "/CLOSEAPPLICATIONS", "/update=yes"], env=child_env(),
                         cwd=os.path.dirname(path), creationflags=subprocess.CREATE_NEW_PROCESS_GROUP)
    except OSError as e:
        raise Problem(f"Windows didn't start the installer: {e.strerror or e}")


# Waits for the old copy to close and opens the new one. If that can't open, the old one goes back.
MAC_RESTART = """
while kill -0 "$1" 2>/dev/null; do sleep 0.2; done
open -n "$2" || { mv "$2" "$3/failed.app" && mv "$3/old.app" "$2" && open -n "$2"; }
[ -e "$2" ] && rm -rf "$3"
"""


def install_mac(path, _rel):
    """Swap the new app in where this one is. macOS decides whether that's allowed."""
    drag = (" Save your images and quit Icon Combiner. Then drag it to Applications in the window that opened, "
            "and choose Replace.")
    app = mac_bundle()
    if "/AppTranslocation/" in app:
        raise Manual("macOS is running this copy from a temporary place, so it can't update itself." + drag)
    try:
        work = tempfile.mkdtemp(prefix="." + TEMP, dir=os.path.dirname(app))      # same disk, so the swap is a rename
    except OSError:
        raise Manual("This copy is somewhere it can't change." + drag)
    new, old, disk = (os.path.join(work, n) for n in ("new.app", "old.app", "disk"))
    run = lambda *a: subprocess.run(a, check=True, stdin=subprocess.DEVNULL, capture_output=True)
    try:
        os.mkdir(disk)
        run("hdiutil", "attach", "-nobrowse", "-readonly", "-noautoopen", "-mountpoint", disk, path)
        try:
            run("ditto", os.path.join(disk, "Icon Combiner.app"), new)
        finally:
            subprocess.run(["hdiutil", "detach", "-force", disk], capture_output=True)
        run("codesign", "--verify", "--deep", "--strict", new)
        os.rename(app, old)
        try:
            os.rename(new, app)
        except OSError:
            os.rename(old, app)
            raise
    except (OSError, subprocess.CalledProcessError):
        if os.path.exists(app):      # never delete the only copy left
            shutil.rmtree(work, ignore_errors=True)
        raise Manual("macOS didn't let the app replace itself." + drag)
    subprocess.Popen(["/bin/sh", "-c", MAC_RESTART, "sh", str(os.getpid()), app, work], env=child_env(), cwd="/",
                     start_new_session=True, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


# ---- the steps, shared by both windows
class Updater:
    """Drives the update bar. The window provides:

    post(fn)            run fn on the window's own thread
    show_update(view)   draw a View, or hide the bar for None
    ask(text, yes)      a yes-or-no question
    open_uri(uri)       open a page or file with the system's app for it
    hold(on)            stop or allow changes to the list and closing the window (Windows and Mac)
    leave()             close the app
    busy, unsaved       whether it's working, and whether there are images not saved yet
    """
    def __init__(self, win):
        self.win, self.kind, self.state, self.quiet, self.updated = win, kind(), "idle", False, False
        self.job = self.rel = self.path = None

    def start(self):
        threading.Thread(target=clean_up, daemon=True).start()
        if auto_check():
            self.check(quiet=True)

    def set_auto(self, on):
        try:
            set_auto_check(on)
        except OSError as e:
            self.show(f"Couldn't save that setting: {e.strerror or e}")

    def show(self, text, *buttons, progress=None):
        self.win.show_update(View(text, buttons, progress))

    def work(self, state, fn, done, failed):
        self.state = state
        job = self.job = threading.Event()      # set when cancelled; a replaced job's result is ignored

        def finish(res, err):
            if job is self.job:
                self.job, self.state = None, "idle"
                failed(err) if err else done(res)

        def run():
            res = err = None
            try:
                res = fn(job)
            except (Problem, Cancelled) as e:
                err = e
            except Exception as e:
                err = Problem(f"Something went wrong: {e}")
            self.win.post(lambda: finish(res, err))
        threading.Thread(target=run, daemon=True).start()

    def close(self):
        """The bar's close button."""
        if self.state == "idle":
            self.win.show_update(None)

    # -- look
    def check(self, quiet=False):
        if self.state == "idle" and self.updated:
            return self.installed()
        if self.state == "idle" and self.path:
            return self.ready()
        if self.state not in ("idle", "checking"):
            return
        self.quiet = quiet
        if not quiet:
            self.show("Checking for updates\u2026", progress=-1)
        if self.state == "checking":
            return      # asked for by hand while the check at the start is still running

        def done(rel):
            self.rel = rel
            if rel:
                self.offer()
            elif not self.quiet:
                self.show(f"You have the newest version, {VERSION}.")

        def failed(e):
            if not self.quiet:
                self.show(str(e), ("Try again", self.check))
        self.work("checking", lambda _job: check(), done, failed)

    def offer(self):
        text = f"Icon Combiner {self.rel.version} is available. You have {VERSION}."
        news = ("What's new", lambda: self.win.open_uri(f"{PAGE}/tag/{self.rel.tag}"))
        if self.rel.file:
            self.show(text, news, ("Download", self.download))
        else:
            self.show(text + " This copy runs from source, so update it with git.", news)

    # -- download
    def download(self):
        if self.state != "idle":
            return
        rel, text = self.rel, f"Downloading Icon Combiner {self.rel.version}\u2026"
        cancel = ("Cancel", self.cancel)
        shown = [-1]

        def fetch(job):
            def progress(f):
                if int(f * 100) > shown[0]:
                    shown[0] = int(f * 100)
                    self.win.post(lambda: job is self.job and self.show(text, cancel, progress=f))
            return download(rel, progress, job)

        def done(path):
            self.path = path
            self.ready()

        def failed(e):
            self.show(str(e), ("Open download page", self.page), ("Try again", self.download))
        self.show(text, cancel, progress=0)
        self.work("downloading", fetch, done, failed)

    def cancel(self):
        if self.state == "downloading":
            self.job.set()
            self.job, self.state = None, "idle"
            self.offer()

    def page(self):
        self.win.open_uri(f"{PAGE}/tag/{self.rel.tag}")

    # -- install
    def ready(self, note=""):
        text = f"Icon Combiner {self.rel.version} is downloaded and checked. "
        if self.kind == "deb":
            self.show(note or text + "Installing it asks for your password.", ("Install", self.install))
        else:
            also = " Any other Icon Combiner windows close too." if self.kind == "windows" else ""
            self.show(note or text + "The app closes, updates and opens again." + also, ("Update and restart", self.install))

    def may_close(self):
        return not self.win.unsaved or self.win.ask(
            "The images in the list aren't saved. Icon Combiner has to close to finish updating, and the list "
            "will be cleared.", "Close anyway")

    def install(self):
        if self.state != "idle":
            return
        if self.win.busy:
            return self.ready("Icon Combiner is still working on your images. Try again when it's done.")
        restarts = self.kind != "deb"
        if restarts and not self.may_close():
            return
        path, rel = self.path, self.rel
        do = {"deb": install_deb, "windows": install_windows, "mac": install_mac}[self.kind]

        def done(_):
            if restarts:
                return self.win.leave()
            self.path, self.updated = None, True
            shutil.rmtree(os.path.dirname(path), ignore_errors=True)
            self.installed()

        def failed(e):
            if restarts:
                self.win.hold(False)
            if isinstance(e, Cancelled):
                return self.ready()
            if isinstance(e, Manual):
                self.show(str(e), ("Open it again", lambda: self.win.open_uri(pathlib.Path(path).as_uri())))
                return self.win.open_uri(pathlib.Path(path).as_uri())
            self.show(str(e), ("Open download page", self.page), ("Try again", self.install))
        if restarts:
            self.win.hold(True)
        self.show(f"Installing Icon Combiner {rel.version}\u2026", progress=-1)
        self.work("installing", lambda _job: do(path, rel), done, failed)

    def installed(self):
        self.show(f"Icon Combiner {self.rel.version} is installed. Reopen the app to use it.", ("Restart now", self.restart))

    def restart(self):
        if self.win.busy:
            return self.show("Icon Combiner is still working on your images. Try again when it's done.",
                             ("Restart now", self.restart))
        if self.may_close():
            subprocess.Popen(["/usr/bin/icon-combiner"], start_new_session=True, cwd=os.path.expanduser("~"))
            self.win.leave()
