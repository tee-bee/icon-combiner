# Icon Combiner

Join a pile of overlapping icon screenshots into **one clean image per game**.

Take screenshots while scrolling through the Nintendo Switch Online *Missions & Rewards* pages, drop them all in at once, and Icon Combiner works out which ones belong together, removes the repeated rows, and saves one tall PNG per game. Icons are never recoloured, rearranged or mixed.

![Icon Combiner with made-up sample icons](docs/screenshot.png)

## Install

Download the file for your computer from the [latest release](https://github.com/tee-bee/icon-combiner/releases/latest).

| System | File |
|---|---|
| Linux Mint, Ubuntu, Debian | `icon-combiner_…_all.deb` |
| Windows 10 / 11 (64-bit) | `IconCombiner-…-windows-setup.exe` |
| Mac with Apple silicon (M1 or newer) | `IconCombiner-…-macos-arm64.dmg` |
| Mac with an Intel processor | `IconCombiner-…-macos-x86_64.dmg` |

**Linux Mint:** double-click the `.deb` and choose **Install Package**, then open **Icon Combiner** from the menu. Or in a terminal, from the download folder: `sudo apt install ./icon-combiner_*_all.deb`

**Windows:** run the installer. No administrator password is needed. The app isn't code-signed, so Windows may show "Windows protected your PC". If you trust this download, choose **More info**, then **Run anyway**.

**Mac:** open the `.dmg` and drag **Icon Combiner** to **Applications**. The app isn't notarized by Apple, so the first launch is blocked. If you trust this download, go to **System Settings → Privacy & Security**, scroll down and choose **Open Anyway**.

To uninstall, use Software Manager or `sudo apt remove icon-combiner` on Mint, **Settings → Apps** on Windows, or drag the app to the Trash on a Mac.

## Use

1. **Take screenshots** as you scroll. Leave part of a row of icons repeated between one screenshot and the next, because that overlap is how they are matched.
2. **Copy them to your computer.**
3. **Drop them all into the window**, or use **Add images** or **Add folder**. Order doesn't matter, and several games can go in together.
4. **Check the list.** Each entry is one finished image. The number is how many screenshots went into it.
5. **Rename** anything called "Set 3" or similar. That happens when no screenshot shows the title bar. The name you type is added as a title, punctuation included. Characters that file names can't hold, like `:` and `?`, are left out or swapped for a dash in the saved file's name only.
6. **Save.** For just one game, click it in the list and choose **Save selected**. For everything, choose **Save all** and pick a folder; the images go into a new folder there called `Combined Icons`.

### Good to know

- **One game split into two entries?** Its screenshots didn't overlap. Rename one to exactly match the other and they are joined, one below the other.
- **Any other icon images** (PNG, JPG, WebP, BMP, GIF) are laid out in a labelled grid, one image per folder.
- **Screenshots of other apps or pages** aren't stitched. They go in the grid whole.
- Everything runs on your computer. Nothing is uploaded.

### Command line (Linux)

```sh
icon-combiner ~/Pictures/switch -o ~/Pictures/combined
icon-combiner ~/Pictures/switch -o out --rename "Set 3=Happy Holidays"
icon-combiner ~/Pictures/switch -o out --only "Mario Party 2"
```

## Run or build from source

Python 3.10 or newer.

```sh
git clone https://github.com/tee-bee/icon-combiner
cd icon-combiner

# Linux: install the system packages, then run
sudo apt install python3-gi gir1.2-gtk-3.0 python3-pil python3-numpy tesseract-ocr
python3 src/app.py

# Windows and macOS
pip install -r requirements-desktop.txt
python src/app.py

# Tests (these draw their own made-up screenshots)
pip install pytest
python -m pytest
```

`packaging/build-deb.sh` builds the Linux package. The Windows and Mac installers are built by [GitHub Actions](.github/workflows/build.yml). Pushing a tag such as `v1.1.0`, or publishing a release with a new tag on GitHub, builds all four files and attaches them to the release.

| File | What it does |
|---|---|
| `src/engine.py` | Reads screenshots, matches the overlaps and stitches |
| `src/app.py` | Starts the app and handles the command line |
| `src/gui_gtk.py`, `src/gui_qt.py` | The window on Linux, and on Windows and macOS |

## AI disclosure

This project was made with AI. **Claude, an AI model by Anthropic, wrote the code, tests, packaging, app icon and this README**, directed by [tee-bee](https://github.com/tee-bee), who set what the app should do. Automated tests run on Linux, Windows and macOS for every change, but the code has not had a line-by-line human review. The app itself contains no AI model and sends nothing to one.

## Not affiliated with Nintendo

This is an unofficial fan tool. It contains no Nintendo artwork; you supply your own screenshots. Nintendo and its game names are trademarks of Nintendo, and the icons in your screenshots belong to their owners.

## License

[MIT](LICENSE). You may use, change and share the code, as long as you keep the copyright notice. The license covers this project's code only, not the artwork in anyone's screenshots.
