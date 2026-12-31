"""Used by the build only: an older copy of the app, which updates itself from a release served on this computer.

It presses its own buttons and keeps a log and pictures. The released app has none of this.
"""
import os, subprocess, sys, threading, urllib.error, urllib.request

if not getattr(sys, "frozen", False):
    sys.path.insert(0, "/usr/share/icon-combiner")
import app, updater

SERVER, SHOTS = os.environ["TRY_SERVER"], os.environ["TRY_SHOTS"]
PRESS = "Download", "Install", "Update and restart", "Restart now"
count = 0


def log(text):
    with open(os.path.join(SHOTS, "update-log.txt"), "a", encoding="utf-8") as f:
        f.write(text + "\n")


def picture(win):
    global count
    count += 1
    path = os.path.join(SHOTS, f"update-{count}.png")
    if hasattr(win, "grab"):
        win.grab().save(path)
    else:
        subprocess.run(["import", "-window", "root", path])


# First, the real thing: can this packaged copy reach GitHub securely?
try:
    updater.web(updater.API).close()
    log("GitHub: reached")
except urllib.error.HTTPError as e:
    log(f"GitHub: reached, answered {e.code}")
except Exception as e:
    log(f"GitHub: failed, {e!r}")

updater.API, updater.FILES = SERVER + "/latest", SERVER + "/files"
updater.web = lambda url: urllib.request.urlopen(url, timeout=20)
show = updater.Updater.show


def show_and_press(self, text, *buttons, progress=None):
    show(self, text, *buttons, progress=progress)
    log(text)
    if progress is None and buttons and buttons[-1][0] in PRESS:
        def press():
            picture(self.win)
            log(f"Pressing {buttons[-1][0]}")
            buttons[-1][1]()
        threading.Timer(1.5, lambda: self.win.post(press)).start()


updater.Updater.show = show_and_press
log(f"Old copy {updater.VERSION} ({updater.kind()}) started")
sys.exit(app.main())
