"""Used by the build: let an installed older copy update itself, then check that the new one took over.

try_update.py RELEASE_FILE INSTALLED_VERSION_FILE PICTURES COMMAND...
"""
import functools, hashlib, http.server, json, os, shutil, subprocess, sys, tempfile, threading, time

release, installed, shots, command = sys.argv[1], sys.argv[2], os.path.abspath(sys.argv[3]), sys.argv[4:]
new = open("VERSION").read().strip()
root = tempfile.mkdtemp()
files = os.path.join(root, "files", "v" + new)
os.makedirs(files)
os.makedirs(shots, exist_ok=True)
shutil.copy(release, files)
data = open(release, "rb").read()
with open(os.path.join(root, "latest"), "w") as f:
    json.dump({"tag_name": "v" + new, "assets": [{"name": os.path.basename(release), "state": "uploaded", "size": len(data),
                                                  "digest": "sha256:" + hashlib.sha256(data).hexdigest()}]}, f)
server = http.server.ThreadingHTTPServer(("127.0.0.1", 0),
                                         functools.partial(http.server.SimpleHTTPRequestHandler, directory=root))
threading.Thread(target=server.serve_forever, daemon=True).start()


def running():
    """Process ids of the installed app."""
    if sys.platform == "win32":
        out = subprocess.run(["tasklist", "/FI", "IMAGENAME eq Icon Combiner.exe", "/FO", "CSV", "/NH"],
                             capture_output=True, text=True).stdout
        return {int(ln.split('","')[1]) for ln in out.splitlines() if ln.startswith('"')}
    what = command[-1] if sys.platform == "darwin" else "/usr/share/icon-combiner/app.py"
    return {int(p) for p in subprocess.run(["pgrep", "-f", "^(/usr/bin/python3 )?" + what], capture_output=True,
                                           text=True).stdout.split()}


def version():
    try:
        return open(installed).read().strip()
    except OSError:
        return None      # being replaced right now


assert version() == "0.0.1", version()
old = subprocess.Popen(command, env=os.environ | {"TRY_SERVER": f"http://127.0.0.1:{server.server_port}", "TRY_SHOTS": shots})
end = time.time() + 180
fresh = set()
while time.time() < end and not (version() == new and old.poll() is not None and fresh):
    time.sleep(1)
    fresh = running() - {old.pid}
time.sleep(5)      # long enough to notice a new copy that opens and falls over
fresh &= running()
log = open(os.path.join(shots, "update-log.txt"), encoding="utf-8").read()
print(log)
print("Installed version:", version(), "| old copy ended:", old.poll(), "| new copy running:", fresh)
if sys.platform.startswith("linux"):
    subprocess.run(["import", "-window", "root", os.path.join(shots, "update-done.png")])
elif sys.platform == "darwin":
    subprocess.run(["screencapture", "-x", os.path.join(shots, "update-done.png")])
ok = version() == new and old.poll() is not None and fresh and "GitHub: reached" in log
for pid in fresh | ({old.pid} if old.poll() is None else set()):
    subprocess.run(["taskkill", "/F", "/PID", str(pid)] if sys.platform == "win32" else ["kill", str(pid)])
sys.exit(not ok)
