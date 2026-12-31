import hashlib, http.server, io, json, os, queue, socket, socketserver, stat, subprocess, sys, tempfile, threading, time
import urllib.error, urllib.request

import pytest

import updater

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
FILE = b"a pretend installer " * 20000
linux_only = pytest.mark.skipif(not sys.platform.startswith("linux"), reason="Linux installer")


class GitHub:
    """A stand-in for GitHub on this computer."""
    def __init__(self):
        self.pages, self.hits, gh = {}, [], self

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                gh.hits.append(self.path)
                status, body, length = gh.pages.get(self.path, (404, b"", None))
                self.send_response(status)
                self.send_header("Content-Length", str(len(body) if length is None else length))
                self.end_headers()
                for i in range(0, len(body), 50000):
                    self.wfile.write(body[i:i + 50000])
                    if gh.slow:
                        time.sleep(0.05)

            def log_message(self, *_):
                pass
        self.slow = False
        # Not HTTPServer, which looks up its own name when it starts. That takes seconds on a Mac.
        self.server = socketserver.ThreadingTCPServer(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = True
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"
        threading.Thread(target=self.server.serve_forever, args=(0.02,), daemon=True).start()

    def release(self, tag="v2.0.0", name="icon-combiner_2.0.0_all.deb", body=FILE, **asset):
        a = {"name": name, "state": "uploaded", "size": len(FILE), "digest": "sha256:" + hashlib.sha256(FILE).hexdigest()}
        self.pages["/latest"] = 200, json.dumps({"tag_name": tag, "assets": [a | asset]}).encode(), None
        self.pages[f"/files/{tag}/{name}"] = 200, body, None


@pytest.fixture
def github(monkeypatch, tmp_path):
    gh = GitHub()
    monkeypatch.setattr(updater, "API", gh.url + "/latest")
    monkeypatch.setattr(updater, "FILES", gh.url + "/files")
    monkeypatch.setattr(updater, "web", lambda url: urllib.request.urlopen(url, timeout=5))
    monkeypatch.setattr(updater, "kind", lambda: "deb")
    monkeypatch.setattr(updater, "VERSION", "1.2.0")
    monkeypatch.setattr(updater, "settings_file", lambda: str(tmp_path / "config" / "settings.json"))
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    yield gh
    gh.server.shutdown()


def leftovers(tmp_path):
    return list(tmp_path.glob(updater.TEMP + "*"))


# ---- finding a release
def test_the_app_knows_its_version(capsys):
    import app
    want = open(os.path.join(ROOT, "VERSION")).read().strip()
    assert updater.VERSION == want
    with pytest.raises(SystemExit):
        app.cli(["--version"])
    assert capsys.readouterr().out.strip() == want


@pytest.mark.parametrize("mine, theirs, newer", [
    ("1.2.0", "v1.2.1", True), ("1.9.0", "v1.10.0", True), ("1.2.0", "1.3", True),
    ("1.2.0", "v1.2.0", False), ("1.3.0", "v1.3", False), ("1.2.0", "v1.1.9", False), ("1.2.0", "v2.0.0-beta", False),
])
def test_only_newer_versions_are_offered(github, monkeypatch, mine, theirs, newer):
    monkeypatch.setattr(updater, "VERSION", mine)
    github.release(theirs, f"icon-combiner_{theirs.removeprefix('v')}_all.deb")
    assert bool(updater.check()) == newer


@pytest.mark.parametrize("system, name", [("deb", "icon-combiner_2.0.0_all.deb"),
                                          ("windows", "IconCombiner-2.0.0-windows-setup.exe"),
                                          ("mac", "IconCombiner-2.0.0-macos-arm64.dmg")])
def test_each_system_gets_its_own_file(github, monkeypatch, system, name):
    monkeypatch.setattr(updater, "kind", lambda: system)
    monkeypatch.setattr(updater.platform, "machine", lambda: "arm64")
    github.release(name=name)
    assert updater.check().file == name


@pytest.mark.parametrize("change", [{"name": "other.deb"}, {"digest": None}, {"state": "new"}, {"size": 0}])
def test_a_release_without_a_checkable_file_is_not_installed(github, change):
    github.release(**change)
    with pytest.raises(updater.Problem, match="isn't ready"):
        updater.check()


def test_a_copy_run_from_source_only_hears_about_it(github, monkeypatch):
    monkeypatch.setattr(updater, "kind", lambda: "source")
    github.release()
    assert updater.check().file is None


@pytest.mark.parametrize("page, words", [((403, b"", None), "limiting"), ((500, b"", None), "error 500"),
                                         ((200, b"<html>", None), "can't read"), ((200, b"[]", None), "can't read")])
def test_bad_answers_are_explained(github, page, words):
    github.pages["/latest"] = page
    with pytest.raises(updater.Problem, match=words):
        updater.check()


def test_offline_is_explained(github, monkeypatch):
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        monkeypatch.setattr(updater, "API", f"http://127.0.0.1:{s.getsockname()[1]}/")
        with pytest.raises(updater.Problem, match="internet connection"):
            updater.check()


def test_no_releases_yet(github):
    assert updater.check() is None


def test_insecure_redirects_are_refused():
    req = urllib.request.Request("https://github.com/x")
    with pytest.raises(urllib.error.URLError):
        updater.SecureOnly().redirect_request(req, io.BytesIO(), 302, "", {}, "http://example.com/x")


# ---- downloading
def test_download(github, tmp_path):
    github.release()
    seen = []
    path = updater.download(updater.check(), seen.append)
    assert open(path, "rb").read() == FILE and seen[-1] == 1
    if os.name == "posix":
        assert stat.S_IMODE(os.stat(os.path.dirname(path)).st_mode) == 0o700


@pytest.mark.parametrize("body, length, words", [
    (FILE[:-1] + b"X", None, "doesn't match"), (FILE + b"more", None, "doesn't match"),
    (FILE[:90000], None, "stopped before"), (FILE[:90000], len(FILE), "stopped before|reach GitHub"),
])
def test_a_wrong_or_partial_download_is_deleted(github, tmp_path, body, length, words):
    github.release()
    github.pages["/files/v2.0.0/icon-combiner_2.0.0_all.deb"] = 200, body, length
    with pytest.raises(updater.Problem, match=words):
        updater.download(updater.check())
    assert not leftovers(tmp_path)


def test_old_leftovers_are_removed(github, tmp_path):
    old, new = tmp_path / (updater.TEMP + "old"), tmp_path / (updater.TEMP + "new")
    old.mkdir(), new.mkdir()
    os.utime(old, (1, 1))
    updater.clean_up()
    assert not old.exists() and new.exists()


# ---- the whole thing, as the window drives it
class Window:
    def __init__(self):
        self.todo, self.view, self.busy, self.unsaved = queue.Queue(), None, False, False
        self.calls, self.answer = [], True
        self.post = self.todo.put
        self.up = updater.Updater(self)

    def show_update(self, view):
        self.view = view

    def ask(self, text, yes):
        self.calls.append("ask")
        return self.answer

    def open_uri(self, uri):
        self.calls.append(uri)

    def hold(self, on):
        self.calls.append(f"hold {on}")

    def leave(self):
        self.calls.append("leave")

    def press(self, label):
        dict(self.view.buttons)[label]()

    def wait(self, words):
        end = time.time() + 15
        while not (self.view and words in self.view.text):
            assert time.time() < end, self.view
            try:
                self.todo.get(timeout=0.1)()
            except queue.Empty:
                pass


@pytest.fixture
def win(github):
    return Window()


def ready(github, win):
    github.release()
    win.up.check()
    win.wait("is available")
    win.press("Download")
    win.wait("downloaded and checked")


def test_nothing_is_downloaded_or_installed_unasked(github, win, monkeypatch):
    monkeypatch.setattr(updater, "install_deb", lambda *a: win.calls.append("install"))
    github.release()
    win.up.start()
    win.wait("2.0.0 is available. You have 1.2.0")
    assert github.hits == ["/latest"]
    win.press("Download")
    win.wait("downloaded and checked")
    assert win.calls == []
    win.press("Install")
    win.wait("is installed")
    assert win.calls == ["install"]
    win.up.check()
    assert "is installed" in win.view.text and github.hits.count("/latest") == 1


def test_the_check_at_the_start_is_quiet_and_can_be_turned_off(github, win):
    github.pages["/latest"] = 500, b"", None
    win.up.start()
    win.todo.get(timeout=10)()
    assert win.view is None and len(github.hits) == 1
    win.up.set_auto(False)
    assert not updater.auto_check()
    win.up.start()
    time.sleep(0.3)
    assert len(github.hits) == 1
    win.up.set_auto(True)
    assert updater.auto_check()


def test_checking_by_hand_always_answers(github, win):
    github.release("v1.2.0")
    win.up.check()
    win.wait("newest version, 1.2.0")
    github.pages["/latest"] = 500, b"", None
    win.up.check()
    win.wait("error 500")
    github.release()
    win.press("Try again")
    win.wait("is available")


def test_cancelling_a_download(github, win, tmp_path):
    github.slow = True
    github.release()
    win.up.check()
    win.wait("is available")
    win.press("Download")
    win.wait("Downloading")
    win.press("Cancel")
    assert "is available" in win.view.text
    end = time.time() + 10
    while leftovers(tmp_path):
        assert time.time() < end
        time.sleep(0.05)
    while not win.todo.empty():
        win.todo.get()()
    assert "is available" in win.view.text and win.up.path is None
    github.slow = False
    win.press("Download")
    win.wait("downloaded and checked")


@pytest.mark.parametrize("system", ["windows", "mac"])
def test_closing_waits_for_unsaved_images_and_running_work(github, win, monkeypatch, system):
    ready(github, win)
    win.up.kind = system
    win.up.ready()
    monkeypatch.setattr(updater, "install_" + system, lambda *a: win.calls.append("install"))
    win.busy = True
    win.press("Update and restart")
    assert "still working" in win.view.text and win.calls == []
    win.busy, win.unsaved, win.answer = False, True, False
    win.press("Update and restart")
    assert win.calls == ["ask"]
    win.answer = True
    win.press("Update and restart")
    while "leave" not in win.calls:
        win.todo.get(timeout=10)()
    assert win.calls == ["ask", "ask", "hold True", "install", "leave"]


def test_when_the_app_cannot_install_it_itself(github, win, monkeypatch):
    def refuse(*_):
        raise updater.Manual("Finish it by hand.")
    ready(github, win)
    win.up.kind = "mac"
    win.up.ready()
    monkeypatch.setattr(updater, "install_mac", refuse)
    win.press("Update and restart")
    win.wait("by hand")
    assert win.calls[:2] == ["hold True", "hold False"] and win.calls[2].startswith("file:")
    assert os.path.exists(win.up.path) and "leave" not in win.calls


# ---- the Linux installer
@pytest.fixture
def pkexec(monkeypatch, tmp_path):
    def make(script):
        d = tmp_path / "bin"
        d.mkdir(exist_ok=True)
        (d / "pkexec").write_text("#!/bin/sh\n" + script)
        (d / "pkexec").chmod(0o755)
        monkeypatch.setenv("PATH", f"{d}:{os.environ['PATH']}")
    return make


@linux_only
def test_linux_install_outcomes(tmp_path, monkeypatch, pkexec):
    deb = tmp_path / "x.deb"
    deb.write_bytes(FILE)
    rel = updater.Release("2.0.0", "v2.0.0", "x.deb", len(FILE), hashlib.sha256(FILE).hexdigest())
    pkexec(f'echo "$@" > {tmp_path}/args; cat > {tmp_path}/got')
    updater.install_deb(str(deb), rel)
    assert (tmp_path / "got").read_bytes() == FILE
    assert (tmp_path / "args").read_text().split() == ["/usr/share/icon-combiner/install-update", rel.sha256]
    pkexec("exit 126")
    with pytest.raises(updater.Cancelled):
        updater.install_deb(str(deb), rel)
    pkexec("exit 127")
    with pytest.raises(updater.Manual):
        updater.install_deb(str(deb), rel)
    pkexec("echo 'E: Could not get lock' >&2; exit 100")
    with pytest.raises(updater.Problem, match="wasn't installed. Could not get lock"):
        updater.install_deb(str(deb), rel)
    monkeypatch.setenv("PATH", str(tmp_path))
    with pytest.raises(updater.Manual):
        updater.install_deb(str(deb), rel)


@linux_only
def test_the_root_helper_refuses_any_other_file(tmp_path, monkeypatch):
    d = tmp_path / "bin"
    d.mkdir()
    (d / "apt-get").write_text(f"#!/bin/sh\ntouch {tmp_path}/ran\n")
    (d / "apt-get").chmod(0o755)
    env = os.environ | {"PATH": f"{d}:{os.environ['PATH']}"}
    helper = os.path.join(ROOT, "packaging", "install-update")
    for sha in ("0" * 64, hashlib.sha256(FILE).hexdigest()):      # a wrong file, then one that isn't this package
        p = subprocess.run(["sh", helper, sha], input=FILE, capture_output=True, env=env)
        assert p.returncode == 3 and b"isn't the Icon Combiner update" in p.stderr
    assert not (tmp_path / "ran").exists()


# ---- the Mac swap, with stand-ins for the Mac's own tools
@pytest.fixture
def mac(tmp_path, monkeypatch):
    if os.name != "posix":
        pytest.skip("Mac installer")
    apps, tools = tmp_path / "Applications", tmp_path / "tools"
    app = apps / "Icon Combiner.app"
    app.mkdir(parents=True), tools.mkdir()
    (app / "copy").write_text("old")
    scripts = {"hdiutil": '[ "$1" = attach ] || exit 0; for d; do case $d in */disk) '
                          'mkdir "$d/Icon Combiner.app"; echo new > "$d/Icon Combiner.app/copy";; esac; done',
               "ditto": 'cp -R "$1" "$2"', "codesign": "exit 0", "open": f'cat "$2/copy" >> "{tmp_path}/opened"'}
    for name, text in scripts.items():
        (tools / name).write_text("#!/bin/sh\n" + text + "\n")
        (tools / name).chmod(0o755)
    gone = subprocess.Popen(["true"])
    gone.wait()
    monkeypatch.setenv("PATH", f"{tools}:{os.environ['PATH']}")
    monkeypatch.setattr(updater, "mac_bundle", lambda: str(app))
    monkeypatch.setattr(updater.os, "getpid", lambda: gone.pid)
    return app, tools, tmp_path / "opened"


def settle(app, opened, words):
    end = time.time() + 10
    while not (opened.exists() and opened.read_text().split() == words and len(os.listdir(app.parent)) == 1):
        assert time.time() < end, (opened.exists() and opened.read_text(), os.listdir(app.parent))
        time.sleep(0.05)


def test_mac_swaps_itself_and_opens_the_new_copy(mac):
    app, _tools, opened = mac
    updater.install_mac("x.dmg", None)
    settle(app, opened, ["new"])
    assert (app / "copy").read_text().strip() == "new"


def test_mac_goes_back_to_the_old_copy_if_the_new_one_cannot_open(mac):
    app, tools, opened = mac
    with open(tools / "open", "a") as f:
        f.write('grep -q old "$2/copy"\n')
    updater.install_mac("x.dmg", None)
    settle(app, opened, ["new", "old"])
    assert (app / "copy").read_text() == "old"


@pytest.mark.parametrize("broken", ["hdiutil", "ditto", "codesign"])
def test_mac_keeps_the_old_copy_when_a_step_fails(mac, broken):
    app, tools, opened = mac
    (tools / broken).write_text("#!/bin/sh\nexit 1\n")
    with pytest.raises(updater.Manual, match="Drag Icon Combiner to Applications"):
        updater.install_mac("x.dmg", None)
    assert os.listdir(app.parent) == [app.name] and (app / "copy").read_text() == "old" and not opened.exists()


def test_mac_puts_the_old_copy_back_when_the_swap_is_refused(mac, monkeypatch):
    app, _tools, _opened = mac
    rename = os.rename

    def refuse(a, b):
        if str(a).endswith("new.app"):
            raise PermissionError(1, "Operation not permitted")
        rename(a, b)
    monkeypatch.setattr(updater.os, "rename", refuse)
    with pytest.raises(updater.Manual):
        updater.install_mac("x.dmg", None)
    assert os.listdir(app.parent) == [app.name] and (app / "copy").read_text() == "old"


def test_mac_copies_that_cannot_change_are_left_alone(mac, monkeypatch):
    monkeypatch.setattr(updater, "mac_bundle", lambda: "/private/var/folders/x/AppTranslocation/y/d/Icon Combiner.app")
    with pytest.raises(updater.Manual, match="temporary place"):
        updater.install_mac("x.dmg", None)
