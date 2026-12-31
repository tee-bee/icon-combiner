import os, sys

import numpy as np
import pytest
from PIL import Image

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import make_samples
import app, engine

quiet = lambda _m: None


def test_one_image_per_page_with_titles(tmp_path):
    make_samples.make(tmp_path / "in")
    sets = engine.load_sets([str(tmp_path / "in")], quiet)
    assert [s.count for s in sets.values()] == [2, 1, 2]
    assert list(sets) == ["Test Game One", "Second Sample", "Set 3"]


def test_stitch_matches_the_original_page(tmp_path):
    make_samples.make(tmp_path / "in")
    got = np.asarray(engine.load_sets([str(tmp_path / "in")], quiet)["Test Game One"].image).astype(int)
    real = make_samples.page("Test Game One", 1).crop((engine.LEFT, 0, engine.RIGHT, got.shape[0]))
    assert got.shape[0] > 1300
    assert np.abs(got - np.asarray(real).astype(int)).mean() < 2


def test_rename_joins(tmp_path):
    make_samples.make(tmp_path / "in")
    sets = engine.load_sets([str(tmp_path / "in")], quiet)
    a, b = sets["Test Game One"].image, sets["Set 3"].image
    sets = app.rename(sets, "Set 3", "Test Game One")
    assert len(sets) == 2 and sets["Test Game One"].count == 4
    assert sets["Test Game One"].image.height == a.height + b.height


def test_loose_images_and_broken_file(tmp_path):
    d = tmp_path / "My Icons"
    d.mkdir()
    for i in range(7):
        Image.new("RGBA", (64, 64), (i * 30, 90, 200, 255)).save(d / f"icon {i}.png")
    (d / "broken.png").write_text("not an image")
    app.cli([str(d), "-o", str(tmp_path / "out")])
    assert os.listdir(tmp_path / "out") == ["My Icons.png"]


def test_save_only_one_set(tmp_path):
    make_samples.make(tmp_path / "in")
    app.cli([str(tmp_path / "in"), "-o", str(tmp_path / "out"), "--only", "Second Sample"])
    assert os.listdir(tmp_path / "out") == ["Second Sample.png"]
    sets = engine.load_sets([str(tmp_path / "in")], quiet)
    path = engine.save_one(sets["Set 3"], "Set 3", str(tmp_path / "mine"))
    assert path.endswith("mine.png") and Image.open(path).height == sets["Set 3"].render("Set 3").height
    with pytest.raises(FileExistsError):
        engine.save_one(sets["Set 3"], "Set 3", str(tmp_path / "mine"))


def test_titles_keep_punctuation(tmp_path, monkeypatch):
    make_samples.make(tmp_path / "in")
    name = "Fire Emblem: Fortune's Weave"
    drawn = []
    real = engine.with_title
    monkeypatch.setattr(engine, "with_title", lambda im, n: drawn.append(n) or real(im, n))
    app.cli([str(tmp_path / "in"), "-o", str(tmp_path / "out"), "--rename", f"Set 3={name}", "--only", name])
    assert drawn == [name]
    assert os.listdir(tmp_path / "out") == ["Fire Emblem - Fortune's Weave.png"]


def test_file_names_are_safe_and_never_collide(tmp_path):
    assert engine.slug('Who? <AC/DC> "Live": 1*') == "Who AC-DC Live - 1"
    assert engine.slug("???") == "Untitled" and engine.clean("  ") == "Untitled"
    s = engine.Set(Image.new("RGB", (700, 200)), False, 1)
    engine.export({"A: B": s, "A - B": s, "a - b": s}, str(tmp_path / "out"), quiet)
    assert sorted(os.listdir(tmp_path / "out")) == ["A - B (2).png", "A - B.png", "a - b (3).png"]


@pytest.mark.parametrize("seen, title", [
    ("Fire Emblem: Fortune's Weave", "Fire Emblem: Fortune's Weave"),
    ("Kirby\u2019s Dream Land\u2122", "Kirby\u2019s Dream Land"),
    ("SplatoonTM 3", "Splatoon 3"),
    ("Mario Kart' World\"", "Mario Kart World"),
])
def test_titles_read_from_screenshots(monkeypatch, seen, title):
    for reader in ("ocr_tesseract", "ocr_windows", "ocr_mac"):
        monkeypatch.setattr(engine, reader, lambda im: seen)
    assert engine.ocr(Image.new("RGB", (100, 40))) == title
