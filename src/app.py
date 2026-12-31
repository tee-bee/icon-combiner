"""Icon Combiner: turn a pile of icon screenshots into one image per set.

With arguments it runs as a command; without, it opens the window.
"""
import argparse, os, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import engine, updater


def rename(sets, old, new):
    """Rename a set. Using another set's name joins the two."""
    out = {}
    for k, v in sets.items():
        k2 = new if k == old else k
        out[k2] = engine.merge(out[k2], v, k2, old) if k2 in out else v
    return out


def cli(argv):
    ap = argparse.ArgumentParser(prog="icon-combiner", description="Combine overlapping icon screenshots into one "
                                 "image per set. Run with no arguments to open the window.")
    ap.add_argument("--version", action="version", version=updater.VERSION)
    ap.add_argument("inputs", nargs="+", help="images or folders")
    ap.add_argument("-o", "--output", default="Combined Icons", help="output folder (default: 'Combined Icons')")
    ap.add_argument("-r", "--rename", action="append", default=[], metavar="OLD=NEW",
                    help="name a set, e.g. 'Set 3=Happy Holidays'; reusing a name joins the sets")
    ap.add_argument("--only", action="append", default=[], metavar="NAME",
                    help="save just this set (by its final name); repeat for more")
    a = ap.parse_args(argv)
    sets = engine.load_sets(a.inputs)
    if not sets:
        sys.exit("No images found.")
    for r in a.rename:
        old, eq, new = r.partition("=")
        if not eq or old not in sets:
            ap.error(f"no set called '{old}'. Sets: {', '.join(sets)}")
        sets = rename(sets, old, engine.clean(new))
    missing = [n for n in a.only if n not in sets]
    if missing:
        ap.error(f"no set called '{missing[0]}'. Sets: {', '.join(sets)}")
    if a.only:
        sets = {k: v for k, v in sets.items() if k in a.only}
    engine.export(sets, a.output)
    for name, s in sets.items():
        print(f"{name}: {s.count} image{'s' * (s.count != 1)} combined")
    print("Saved to", os.path.abspath(a.output))


def main():
    if len(sys.argv) > 1:
        return cli(sys.argv[1:])
    if sys.platform.startswith("linux"):
        from gui_gtk import main as gui
    else:
        from gui_qt import main as gui
    return gui()


if __name__ == "__main__":
    sys.modules["app"] = sys.modules["__main__"]
    sys.exit(main())
