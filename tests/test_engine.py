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
