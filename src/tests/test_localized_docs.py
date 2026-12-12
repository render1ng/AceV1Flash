"""Verify translated Markdown retains the original commands, assets and benchmark values."""

from collections import Counter
from pathlib import Path
import re
import unittest
from urllib.parse import unquote, urlsplit


ROOT = Path(__file__).resolve().parents[2]
LOCALIZATIONS = ROOT / "docs" / "i18n"
LOCALES = {"ja", "ko", "zh"}
FENCE = re.compile(r"^\s*(`{3,}|~{3,})[^\n]*\n(.*?)^\s*\1[ \t]*$", re.M | re.S)
IMAGES = re.compile(r'\b(?:src|srcset)="([^"]+)"')
NUMBER = re.compile(r"\d+(?:\.\d+)?(?:\s*[↑↓×%])?")


def guides():
    """The localized skill is reading material; only the canonical SKILL.md is installable."""
    return [
        ROOT / "README.md",
        *sorted((ROOT / "docs").glob("*.md")),
        ROOT / "acemusic/backend/README.md",
        ROOT / "skills/acemusic/SKILL.md",
        *sorted((ROOT / "skills/acemusic/references").glob("*.md")),
    ]


def image_paths(path, text):
    """Resolve moved local image references relative to each translated file."""
    result = []
    for uri in IMAGES.findall(text):
        link = urlsplit(uri)
        if link.scheme or link.netloc:
            result.append(uri)
        else:
            result.append(str((path.parent / unquote(link.path)).resolve()))
    return Counter(result)


def numeric_cells(text):
    """Benchmark cells consisting entirely of a score are published data."""
    rows = (line for line in text.splitlines() if line.startswith("|"))
    return [
        cell.strip()
        for row in rows
        for cell in row.strip("|").split("|")
        if NUMBER.fullmatch(cell.strip().strip("*"))
    ]


class LocalizedDocumentationTest(unittest.TestCase):
    def test_all_guides_preserve_examples_images_and_scores(self):
        self.assertEqual({p.name for p in LOCALIZATIONS.iterdir() if p.is_dir()}, LOCALES)
        for source in guides():
            relative = source.relative_to(ROOT)
            if source.name == "SKILL.md":
                relative = relative.with_name("guide.md")
            original = source.read_text(encoding="utf-8")
            for locale in sorted(LOCALES):
                path = LOCALIZATIONS / locale / relative
                with self.subTest(locale=locale, guide=relative):
                    localized = path.read_text(encoding="utf-8")
                    self.assertEqual(FENCE.findall(localized), FENCE.findall(original))
                    self.assertEqual(image_paths(path, localized), image_paths(source, original))
                    if source.name == "RESULTS.md":
                        self.assertEqual(numeric_cells(localized), numeric_cells(original))
