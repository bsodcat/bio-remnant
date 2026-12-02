"""Map texture packs (a folder of one image per thing), and the player's folders next to the game."""
from __future__ import annotations

import shutil
import tempfile
import unittest
from pathlib import Path

import numpy as np
import tcod.console
from PIL import Image

from game import config, display, save, textures, zoom
from game import render as R
from game import tiles as T

config.DIR_OVERRIDE = Path(tempfile.mkdtemp(prefix="bio-remnant-test-"))


def image(path: Path, w=16, h=32, mode="alpha", value=255) -> None:
    """A solid image; transparency as `mode` says (the left column left empty, to check it)."""
    img = np.zeros((h, w, 4), np.uint8)
    if mode == "magenta":
        img[...] = (255, 0, 255, 255)
    elif mode == "lum":
        img[..., 3] = 255
    img[:, 1:] = value
    Image.fromarray(img, "RGBA").save(path)


def pack(root: Path, name: str, things=("wall", "player"), **kw) -> Path:
    folder = root / name
    folder.mkdir(parents=True, exist_ok=True)
    for t in things:
        image(folder / f"{t}.png", **kw)
    return folder


class TextureTests(unittest.TestCase):
    def setUp(self):
        self.dir = config.user_dir("textures")
        for f in self.dir.iterdir():
            shutil.rmtree(f) if f.is_dir() else f.unlink()
        textures.current = None

    def tearDown(self):
        textures.current = None
        R.ZOOM = 1

    def test_folders_sit_next_to_the_game(self):
        config.make_user_folders()
        for name in config.USER_FOLDERS:
            self.assertTrue((config.game_dir() / name).is_dir())

    def test_packs_are_folders_of_images(self):
        pack(self.dir, "rusty")
        (self.dir / "empty").mkdir()
        (self.dir / "loose.png").write_bytes(b"")
        self.assertEqual(list(textures.packs()), ["rusty"])

    def test_every_thing_has_a_file_name(self):
        names = [n for n, _ in textures.THINGS]
        self.assertEqual(len(names), len(set(names)))
        for must in ("wall", "door_closed", "medstation", "locker", "player", "remnant", "medkit", "body"):
            self.assertIn(must, names)

    def test_every_kind_of_transparency(self):
        for mode in ("alpha", "magenta", "lum"):
            folder = pack(self.dir, mode, mode=mode)
            art, size, unknown = textures.load(folder)
            self.assertEqual(set(art), {"wall", "player"}, mode)
            self.assertEqual(size, (16, 32))
            self.assertEqual(int(art["player"][:, 0, 3].max()), 0, mode)      # the empty column
            self.assertEqual(int(art["player"][:, 1:, 3].min()), 255, mode)

    def test_unknown_files_and_odd_sizes(self):
        folder = pack(self.dir, "mixed", things=("wall", "floor"))
        image(folder / "player.png", w=8, h=8)                     # the odd one out
        image(folder / "spaceship.png")                            # names nothing
        art, size, unknown = textures.load(folder)
        self.assertEqual(size, (16, 32))
        self.assertEqual(art["player"].shape, (32, 16, 4))
        self.assertEqual(unknown, ["spaceship.png"])

    def test_doors_and_medkits_can_differ(self):
        """Things that share a glyph (+) get separate images."""
        folder = pack(self.dir, "split", things=("door_closed",), value=200)
        image(folder / "medkit.png", value=90)
        image(folder / "medstation.png", value=40)
        fm = display.load_fonts(config.Settings(texture="split"))
        codes = {fm.pack.codes[t] for t in ("door_closed", "medkit", "medstation")}
        self.assertEqual(len(codes), 3)
        self.assertEqual(fm.pack.tile_codes[T.DOOR_CLOSED], fm.pack.codes["door_closed"])
        self.assertEqual(fm.pack.tile_codes[T.MEDSTATION], fm.pack.codes["medstation"])
        self.assertEqual(fm.pack.tile_codes[T.FLOOR], 0)                       # no image: the font

    def test_only_the_map_is_textured(self):
        pack(self.dir, "ship")
        fm = display.load_fonts(config.Settings(texture="ship"))
        self.assertEqual(fm.error, "")
        self.assertEqual(fm.texture, "ship")
        self.assertEqual(textures.glyph("player", "@"), chr(fm.pack.codes["player"]))
        self.assertEqual(textures.glyph("remnant", "&"), "&")                  # not in the pack
        self.assertTrue(textures.map_tileset(fm.tileset).get_tile(fm.pack.codes["player"])[..., 3].any())
        self.assertFalse(fm.tileset.get_tile(fm.pack.codes["player"])[..., 3].any())   # not the font's
        tiles = np.array([[T.WALL, T.FLOOR]])
        ch = np.array([[ord("█"), ord("·")]])
        out = textures.tile_glyphs(tiles, ch)
        self.assertEqual(out[0, 0], fm.pack.codes["wall"])
        self.assertEqual(out[0, 1], ord("·"))

    def test_map_cells_take_the_textures_shape_not_the_fonts(self):
        """Square 24x24 images on an 8x16 font: map cells are 24x24 screen pixels (x zoom) - never
        squeezed into the font's cell - and the layer's tileset is the images' size."""
        pack(self.dir, "square", w=24, h=24)
        fm = display.load_fonts(config.Settings(texture="square"))
        self.assertEqual(fm.pack.size, (24, 24))
        R.CELL = fm.cell
        self.assertEqual(R.cell_px(), (24, 24))
        R.ZOOM = 3
        self.assertEqual(R.cell_px(), (72, 72))
        lay = textures.map_tileset(fm.tileset)
        self.assertEqual((lay.tile_width, lay.tile_height), (24, 24))
        self.assertTrue(np.array_equal(lay.get_tile(fm.pack.codes["wall"]), textures.sources[fm.pack.codes["wall"]]))
        # a letter keeps its shape: scaled by a whole number (here 1x, 8x16) and centred
        at = lay.get_tile(ord("@"))[..., 3]
        cols, rows = np.nonzero(at.any(0))[0], np.nonzero(at.any(1))[0]
        self.assertLessEqual(cols.max() - cols.min() + 1, 8)
        self.assertLessEqual(rows.max() - rows.min() + 1, 16)

    def test_a_missing_or_broken_pack_falls_back_to_the_font(self):
        fm = display.load_fonts(config.Settings(texture="gone"))
        self.assertIsNone(fm.pack)
        self.assertIn("not found", fm.error)
        folder = self.dir / "broken"
        folder.mkdir()
        (folder / "wall.png").write_bytes(b"not a png")
        fm = display.load_fonts(config.Settings(texture="broken"))
        self.assertIsNone(fm.pack)
        self.assertIn("Couldn't load textures", fm.error)
        self.assertIsNone(textures.current)

    def test_scaling_is_nearest_neighbour(self):
        """No blended colours: every scaled pixel is one of the source's pixels, and zoom cuts
        its pieces 1:1 from the full-size art."""
        rng = np.random.default_rng(1)
        art = rng.integers(0, 256, (32, 16, 4), dtype=np.uint8)
        for w, h in ((8, 16), (24, 48), (32, 64), (5, 7)):
            out = textures.nearest(art, w, h)
            self.assertEqual(out.shape, (h, w, 4))
            colours = {tuple(c) for c in art.reshape(-1, 4)}
            self.assertTrue(all(tuple(c) in colours for c in out.reshape(-1, 4)))
        self.assertTrue(np.array_equal(textures.nearest(art, 32, 64), art.repeat(2, 0).repeat(2, 1)))
        folder = self.dir / "fine"
        folder.mkdir()
        Image.fromarray(art | 1, "RGBA").save(folder / "wall.png")
        fm = display.load_fonts(config.Settings(texture="fine"))
        cp = fm.pack.codes["wall"]
        p = zoom.pieces(fm.tileset)
        p.ensure(2, 2)
        k = int(np.searchsorted(p.cps, cp))
        whole = np.zeros((32, 16, 4), np.uint8)
        for bx in range(2):
            for by in range(2):
                whole[by * 16:(by + 1) * 16, bx * 8:(bx + 1) * 8] = fm.tileset.get_tile(p.code(k, 2, 2, bx, by))
        self.assertTrue(np.array_equal(whole, textures.sources[cp]))

    def test_the_sample_pack_loads(self):
        root = Path(__file__).resolve().parent.parent / "textures" / "derelict"
        if not root.is_dir():
            self.skipTest("run tools/texture_pack.py first")
        art, size, unknown = textures.load(root)
        self.assertEqual(unknown, [])
        for thing in ("wall", "floor", "door_closed", "medstation", "vent", "player", "remnant", "locker"):
            self.assertIn(thing, art)

    def test_every_bundled_pack_loads_at_its_size(self):
        """derelict / derelict-colour (16x32) and station32 / station32-colour (32x32); the
        -colour packs keep their own colours, even the solid ones."""
        root = Path(__file__).resolve().parent.parent / "textures"
        for name, size in (("derelict", (16, 32)), ("derelict-colour", (16, 32)),
                           ("station32", (32, 32)), ("station32-colour", (32, 32))):
            with self.subTest(pack=name):
                if not (root / name).is_dir():
                    self.skipTest("run tools/texture_pack.py and texture_pack32.py first")
                art, got, unknown = textures.load(root / name)
                self.assertEqual((got, unknown), (size, []))
                self.assertEqual(len(art), 59)
                rgb = np.stack([a[..., :3] for a in art.values()]).astype(int)
                coloured = (rgb[..., 0] != rgb[..., 1]) | (rgb[..., 1] != rgb[..., 2])
                self.assertEqual(coloured.any(), name.endswith("-colour"))
                if name.endswith("-colour"):
                    floor = art["floor"]
                    self.assertTrue((floor[..., 3] == 255).all())              # solid
                    self.assertFalse((floor[..., 0] == floor[..., 1]).all())   # and still coloured


class SaveFolderTests(unittest.TestCase):
    def test_saves_go_in_saves_and_old_ones_come_along(self):
        new = config.user_dir("saves") / "station.sav"
        old = config.data_dir() / "station.sav"
        for f in (new, old):
            if f.exists():
                f.unlink()
        old.write_bytes(b"old save")
        self.assertEqual(save.path(), new)
        self.assertEqual(new.read_bytes(), b"old save")
        self.assertTrue(old.exists())                 # left in place, never deleted
        new.unlink()
        old.unlink()


if __name__ == "__main__":
    unittest.main()
