"""Window for Linux (GTK 3, so it matches the Mint desktop)."""
import os, threading

import engine, updater
from app import rename


def main():
    import gi
    gi.require_version("Gtk", "3.0")
    gi.require_version("Gdk", "3.0")
    from gi.repository import Gdk, GdkPixbuf, Gio, GLib, Gtk, Pango

    def pixbuf(im):
        im = im.convert("RGB")
        return GdkPixbuf.Pixbuf.new_from_bytes(GLib.Bytes.new(im.tobytes()), GdkPixbuf.Colorspace.RGB,
                                               False, 8, im.width, im.height, im.width * 3)

    class Window(Gtk.ApplicationWindow):
        def __init__(self, app):
            super().__init__(application=app, title="Icon Combiner", default_width=1100, default_height=720)
            self.set_icon_name("icon-combiner")
            self.sets, self.inputs, self.names, self.busy = {}, [], {}, False
            self.unsaved, self.view_shown = False, None
            bar = Gtk.HeaderBar(show_close_button=True, title="Icon Combiner")
            self.set_titlebar(bar)
            self.b_files = self.button("Add images", self.add_files)
            self.b_folder = self.button("Add folder", self.add_folder)
            self.b_clear = self.button("Clear", self.clear)
            for b in (self.b_files, self.b_folder, self.b_clear):
                bar.pack_start(b)
            self.b_save = self.button("Save all", self.save_all)
            self.b_save.get_style_context().add_class("suggested-action")
            bar.pack_end(self.b_save)
            self.b_one = self.button("Save selected", self.save_selected)
            bar.pack_end(self.b_one)

            main = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
            self.add(main)
            self.stack = Gtk.Stack()
            main.pack_start(self.stack, True, True, 0)
            self.stack.add_named(Gtk.Label(
                label="Drop screenshots or icon images here, or use Add images.\n\n"
                      "Screenshots that overlap are joined into one image per game.\n"
                      "Loose images are laid out as one image per folder.",
                justify=Gtk.Justification.CENTER), "empty")

            panes = Gtk.Paned()
            left = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, margin=12)
            self.list = Gtk.ListBox()
            self.list.connect("row-selected", self.selected)
            sw = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER)
            sw.add(self.list)
            left.pack_start(sw, True, True, 0)
            left.pack_start(Gtk.Label(label="Name", xalign=0), False, False, 0)
            r = Gtk.Box(spacing=8)
            self.entry = Gtk.Entry()
            self.entry.connect("activate", lambda *_: self.rename())
            r.pack_start(self.entry, True, True, 0)
            self.b_rename = self.button("Rename", self.rename)
            r.pack_start(self.b_rename, False, False, 0)
            left.pack_start(r, False, False, 0)
            left.pack_start(Gtk.Label(label="Give two sets the same name to join them.", xalign=0, wrap=True),
                            False, False, 0)
            left.set_size_request(340, -1)
            panes.pack1(left, False, False)
            self.preview = Gtk.Image(valign=Gtk.Align.START, margin=12)
            self.view = Gtk.ScrolledWindow()
            self.view.add(self.preview)
            panes.pack2(self.view, True, False)
            self.stack.add_named(panes, "sets")

            foot = Gtk.Box(spacing=12, margin=8)
            self.spin = Gtk.Spinner()
            self.status = Gtk.Label(label="", xalign=0, ellipsize=Pango.EllipsizeMode.END)
            foot.pack_start(self.spin, False, False, 0)
            foot.pack_start(self.status, True, True, 0)
            foot.pack_end(self.update_menu(), False, False, 0)
            main.pack_end(foot, False, False, 0)
            self.note = Gtk.InfoBar(no_show_all=True)
            self.note.connect("response", lambda *_: self.updater.close())
            main.pack_end(self.note, False, False, 0)
            self.drag_dest_set(Gtk.DestDefaults.ALL, [], Gdk.DragAction.COPY)
            self.drag_dest_add_uri_targets()
            self.connect("drag-data-received", self.dropped)
            self.updater = updater.Updater(self)
            self.show_all()
            self.refresh()

        def button(self, text, fn):
            b = Gtk.Button(label=text)
            b.connect("clicked", lambda *_: fn())
            return b

        # ---- updates
        def update_menu(self):
            menu = Gtk.Menu()
            now = Gtk.MenuItem(label="Check for updates")
            now.connect("activate", lambda *_: self.updater.check())
            auto = Gtk.CheckMenuItem(label="Check when the app opens", active=updater.auto_check())
            auto.connect("toggled", lambda m: self.updater.set_auto(m.get_active()))
            menu.add(now)
            menu.add(auto)
            menu.show_all()
            b = Gtk.MenuButton(label=f"Version {updater.VERSION}", popup=menu, direction=Gtk.ArrowType.UP,
                               relief=Gtk.ReliefStyle.NONE, tooltip_text="Updates")
            return b

        def post(self, fn):
            GLib.idle_add(lambda: fn() and False)

        def show_update(self, view):
            was, self.view_shown = self.view_shown, view
            if view and was and view[:2] == was[:2] and view.progress and view.progress > 0:
                return self.note_bar.set_fraction(view.progress)      # leaves Cancel in place to be clicked
            box = self.note.get_content_area()
            for c in box.get_children():
                box.remove(c)
            if not view:
                return self.note.hide()
            text = Gtk.Label(label=view.text, xalign=0, wrap=True)
            box.pack_start(text, True, True, 0)
            if view.progress is not None:
                p = Gtk.Spinner(active=True) if view.progress < 0 else \
                    Gtk.ProgressBar(fraction=view.progress, valign=Gtk.Align.CENTER)
                box.pack_start(p, False, False, 0)
                self.note_bar = p
            for label, fn in view.buttons:
                box.pack_start(self.button(label, fn), False, False, 0)
            box.show_all()
            self.note.set_show_close_button(view.progress is None)
            self.note.show()

        def ask(self, text, yes):
            d = Gtk.MessageDialog(transient_for=self, modal=True, message_type=Gtk.MessageType.WARNING, text=text)
            d.add_buttons("Not now", Gtk.ResponseType.CANCEL, yes, Gtk.ResponseType.OK)
            d.set_default_response(Gtk.ResponseType.CANCEL)
            answer = d.run()
            d.destroy()
            return answer == Gtk.ResponseType.OK

        def open_uri(self, uri):
            try:
                Gio.AppInfo.launch_default_for_uri(uri, None)
            except GLib.Error as e:
                self.status.set_text(f"Couldn't open that: {e.message}")

        def leave(self):
            self.destroy()

        # ---- background work
        def run(self, work, done):
            self.busy = True
            self.refresh()
            say = lambda m: GLib.idle_add(self.status.set_text, m)

            def job():
                try:
                    res, err = work(say), None
                except Exception as e:
                    res, err = None, e
                GLib.idle_add(finish, res, err)

            def finish(res, err):
                self.busy = False
                if err:
                    self.status.set_text(f"Something went wrong: {err}")
                else:
                    done(res)
                self.refresh()
            threading.Thread(target=job, daemon=True).start()

        def refresh(self):
            has = bool(self.sets)
            self.stack.set_visible_child_name("sets" if has else "empty")
            for b in (self.b_files, self.b_folder):
                b.set_sensitive(not self.busy)
            for b in (self.b_clear, self.b_save, self.b_one, self.b_rename):
                b.set_sensitive(has and not self.busy)
            (self.spin.start if self.busy else self.spin.stop)()

        def load(self, paths):
            if self.busy or not paths:
                return
            inputs = self.inputs + paths

            def done(sets):
                if not sets:
                    self.status.set_text("No usable images found there.")
                    return
                self.inputs, self.sets, self.unsaved = inputs, sets, True
                self.fill()
                n = sum(s.count for s in sets.values())
                self.status.set_text(f"{n} images combined into {len(sets)}")
            self.run(lambda say: engine.load_sets(inputs, say), done)

        def fill(self, active=None):
            for c in self.list.get_children():
                self.list.remove(c)
            for name, s in self.sets.items():
                row = Gtk.ListBoxRow()
                row.name = name
                b = Gtk.Box(spacing=8, margin=10)
                b.pack_start(Gtk.Label(label=name, xalign=0, ellipsize=Pango.EllipsizeMode.END), True, True, 0)
                b.pack_end(Gtk.Label(label=str(s.count)), False, False, 0)
                row.add(b)
                self.list.add(row)
            self.list.show_all()
            rows = self.list.get_children()
            self.list.select_row(next((r for r in rows if r.name == active), rows[0]))

        def selected(self, _l, row):
            if not row:
                return
            self.entry.set_text(row.name)
            im = self.sets[row.name].render(row.name)
            w = 680
            self.preview.set_from_pixbuf(pixbuf(im.resize((w, max(1, im.height * w // im.width)), engine.Image.LANCZOS)))
            self.view.get_vadjustment().set_value(0)

        def rename(self):
            row = self.list.get_selected_row()
            new = engine.clean(self.entry.get_text())
            if row and not self.busy and new != row.name:
                joined = new in self.sets
                self.sets, self.unsaved = rename(self.sets, row.name, new), True
                self.fill(new)
                self.status.set_text(f"Joined into {new}" if joined else f"Renamed to {new}")

        def dropped(self, _w, _c, _x, _y, data, _i, _t):
            self.load([p for p in (Gio.File.new_for_uri(u).get_path() for u in data.get_uris()) if p])

        def dialog(self, title, action, ok, multi=False):
            d = Gtk.FileChooserNative.new(title, self, action, ok, "Cancel")
            d.set_select_multiple(multi)
            pics = GLib.get_user_special_dir(GLib.UserDirectory.DIRECTORY_PICTURES)
            if pics:
                d.set_current_folder(pics)
            return d

        def add_files(self):
            d = self.dialog("Add images", Gtk.FileChooserAction.OPEN, "Add", True)
            f = Gtk.FileFilter()
            f.set_name("Images")
            f.add_mime_type("image/*")
            d.add_filter(f)
            if d.run() == Gtk.ResponseType.ACCEPT:
                self.load(d.get_filenames())

        def add_folder(self):
            d = self.dialog("Add folder", Gtk.FileChooserAction.SELECT_FOLDER, "Add")
            if d.run() == Gtk.ResponseType.ACCEPT:
                self.load([d.get_filename()])

        def clear(self):
            self.sets, self.inputs, self.unsaved = {}, [], False
            self.status.set_text("")
            self.refresh()

        def save_selected(self):
            row = self.list.get_selected_row()
            if not row:
                return
            name, s = row.name, self.sets[row.name]
            d = self.dialog("Save selected image", Gtk.FileChooserAction.SAVE, "Save")
            d.set_do_overwrite_confirmation(True)
            d.set_current_name(engine.slug(name) + ".png")
            if d.run() == Gtk.ResponseType.ACCEPT:
                path = d.get_filename()

                def done(p):
                    self.unsaved = self.unsaved and len(self.sets) > 1
                    self.status.set_text(f"Saved {p}")
                self.run(lambda say: engine.save_one(s, name, path), done)

        def save_all(self):
            d = self.dialog("Choose where to save", Gtk.FileChooserAction.SELECT_FOLDER, "Save here")
            if d.run() != Gtk.ResponseType.ACCEPT:
                return
            out, sets = os.path.join(d.get_filename(), "Combined Icons"), self.sets

            def done(_):
                self.unsaved = False
                self.status.set_text(f"Saved {len(sets)} images to {out}")
                try:
                    Gio.AppInfo.launch_default_for_uri(GLib.filename_to_uri(out), None)
                except GLib.Error:
                    pass
            self.run(lambda say: engine.export(sets, out, say), done)

    GLib.set_prgname("icon-combiner")
    app = Gtk.Application(application_id="io.github.iconcombiner", flags=Gio.ApplicationFlags.NON_UNIQUE)

    def start(a):
        w = Window(a)
        w.updater.start()
        if os.environ.get("ICON_COMBINER_OPEN"):
            w.load(os.environ["ICON_COMBINER_OPEN"].split(os.pathsep))
    app.connect("activate", start)
    return app.run([])
