"""Reads 23 kinds of pictures and counts the words found, so that no kind gets worse unnoticed.

2.17.8 cleaned every picture before OCR. That rescued phone photos, and its tests
showed it, but dark screenshots, pale letters and some clean scans lost words.
Nothing compared those with the release before. MINIMUM is, for each kind, 97%
of the better result of 2.17.7 and 2.17.8 in the Docker image. Lower a number
only on purpose, and say so in the changelog. Customers' files look different
again: before a release, also run scripts/compare_reading.py on real files.
"""

import random
import shutil
from collections import Counter

import numpy as np
import pytest
from PIL import Image, ImageDraw, ImageFont

import document_processor

WORDS = (
    "invoice payment customer delivery contract balance meeting report schedule office "
    "supplier warranty address telephone signature approved quarterly estimate service "
    "account project manager budget window server backup folder search network printer"
).split()


class Page:
    def __init__(self, width, height, paper):
        self.image = Image.new("RGB", (width, height), paper)
        self.draw = ImageDraw.Draw(self.image)
        self.words = []
        self.random = random.Random(3)

    def text(self, x, y, width, count, size, colour, spacing=1.6):
        font, left = ImageFont.load_default(size), x
        for _ in range(count):
            word = self.random.choice(WORDS)
            length = self.draw.textlength(word + "  ", font=font)
            if left + length > x + width:
                left, y = x, y + int(size * spacing)
            self.draw.text((left, y), word, font=font, fill=colour)
            self.words.append(word)
            left += length
        return y + int(size * spacing)

    def box(self, area, colour):
        self.draw.rectangle(area, fill=colour)

    def change(self, function):
        pixels = function(np.asarray(self.image, dtype="float32"))
        self.image = Image.fromarray(np.clip(pixels, 0, 255).astype("uint8"))
        return self


def grain(strength):
    def add(pixels):
        noise = np.random.default_rng(3).normal(0, strength, pixels.shape[:2])
        return pixels + noise[..., None]
    return add


def window(paper, letters, size):
    page = Page(1500, 800, paper)
    page.text(30, 30, 1400, 120, size, letters, 1.8)
    return page


def editor(size):
    page = Page(1280, 1000, (31, 31, 31))
    page.box((0, 0, 220, 1000), (24, 24, 24))
    page.text(10, 20, 200, 30, size, (150, 150, 150), 2)
    y = 20
    for colour in [(206, 145, 120), (86, 156, 214), (106, 153, 85), (212, 212, 212)] * 2:
        y = page.text(240, y, 1000, 28, size, colour, 1.7)
    return page


def table(colour):
    page = Page(2000, 1000, "white")
    for row in range(18):
        for column in range(4):
            letters = (60, 60, 60) if column % 2 else colour
            page.text(40 + column * 480, 40 + row * 50, 470, 2, 20, letters)
    return page


def numbers():
    """A grid of two-digit numbers without any word."""
    page = Page(1200, 1250, "white")
    for row in range(20):
        for column in range(10):
            word = str(page.random.randint(10, 99))
            page.draw.text((90 + column * 100, 60 + row * 55), word, "black", ImageFont.load_default(28))
            page.words.append(word)
    return page


def half_dark():
    page = Page(1800, 800, "white")
    page.box((1000, 0, 1800, 800), (30, 30, 30))
    page.text(20, 30, 940, 70, 18, "black", 1.8)
    page.text(1020, 30, 740, 60, 18, (212, 212, 212), 1.8)
    return page


def boxes():
    page = Page(1600, 800, "white")
    for i, colour in enumerate([(200, 40, 40), (30, 120, 60), (30, 60, 160), (240, 200, 60)]):
        page.box((40 + i * 390, 100, 400 + i * 390, 760), colour)
        page.text(60 + i * 390, 130, 320, 20, 26, "black" if i == 3 else "white")
    return page


def sheet(columns=1, band=False):
    page = Page(1700, 1500, "white")
    width = 1500 // columns
    for column in range(columns):
        page.text(100 + column * width, 100, width - 60, 180 // columns, 30, (20, 20, 20))
    if band:
        page.box((0, 1200, 1700, 1500), (25, 25, 25))
        page.text(100, 1230, 1500, 30, 32, (240, 240, 240))
    return page


def shadow(darkest, tint=(1, 1, 1)):
    light = np.linspace(1, darkest, 1700)[None, :, None] * np.array(tint)
    return sheet().change(lambda pixels: grain(8)(pixels * 0.94 * light))


def turned(degrees):
    page = sheet()
    page.image = page.image.rotate(degrees, expand=True)
    return page


PICTURES = {
    "light window": lambda: window("white", "black", 16),
    "dark window": lambda: window((13, 17, 23), (201, 209, 217), 14),
    "terminal": lambda: window("black", (0, 220, 0), 16),
    "blue slide": lambda: window((20, 60, 140), "white", 34),
    "dark editor": lambda: editor(14),
    "dark editor, small": lambda: editor(12),
    "pale blue letters": lambda: table((150, 205, 255)),
    "orange letters": lambda: table((255, 190, 90)),
    "pale letters with grain": lambda: table((150, 205, 255)).change(grain(3)),
    "pale letters with strong grain": lambda: table((150, 205, 255)).change(grain(12)),
    "small numbers": numbers,
    "half dark": half_dark,
    "coloured boxes": boxes,
    "clean scan": sheet,
    "three columns": lambda: sheet(3),
    "scan with dark band": lambda: sheet(band=True),
    "grainy scan": lambda: sheet().change(grain(25)),
    "faint scan": lambda: sheet().change(lambda pixels: grain(5)(pixels * 0.15 + 210)),
    "sideways scan": lambda: turned(90),
    "upside down scan": lambda: turned(180),
    "photo with shadow": lambda: shadow(0.2),
    "yellow photo": lambda: shadow(0.2, (1, 0.9, 0.6)),
    "very dark photo": lambda: shadow(0.08),
}
MINIMUM = {
    "light window": 116,
    "dark window": 116,
    "terminal": 116,
    "blue slide": 116,
    "dark editor": 246,
    "dark editor, small": 246,
    "pale blue letters": 139,
    "orange letters": 139,
    "pale letters with grain": 139,
    "pale letters with strong grain": 137,
    "small numbers": 190,
    "half dark": 126,
    "coloured boxes": 76,
    "clean scan": 174,
    "three columns": 174,
    "scan with dark band": 203,
    "grainy scan": 174,
    "faint scan": 174,
    "sideways scan": 174,
    "upside down scan": 174,
    "photo with shadow": 174,
    "yellow photo": 174,
    "very dark photo": 174,
}


@pytest.mark.skipif(
    not (document_processor.OCR_AVAILABLE and shutil.which("tesseract")), reason="needs Tesseract"
)
@pytest.mark.parametrize("kind", PICTURES)
def test_no_kind_of_picture_is_read_worse(kind):
    page = PICTURES[kind]()
    text = document_processor.ocr_image(page.image, document_processor.get_config())
    found = sum((Counter(page.words) & Counter(text.split())).values())
    assert found >= MINIMUM[kind], f"{found} of {len(page.words)} words found"
