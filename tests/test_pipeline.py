"""End-to-end offline tests for catalog, glossary, translator chunking, and Kindle EPUB validity."""

from __future__ import annotations

import io
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from infinite_mage_tl.catalog import NovelCatalog
from infinite_mage_tl.config import Settings
from infinite_mage_tl.epub_builder import build_kindle_epub
from infinite_mage_tl.glossary import Glossary
from infinite_mage_tl.providers import BaseProvider, LLMResponse
from infinite_mage_tl.translator import (
    ChapterTranslator,
    chunk_paragraphs,
    load_translated_chapter,
    save_translated_chapter,
)


class FakeProvider(BaseProvider):
    def __init__(self, settings: Settings) -> None:
        super().__init__(settings)
        self.calls = 0

    def complete(self, system_prompt: str, user_prompt: str) -> LLMResponse:
        self.calls += 1
        if "TITLE:" in user_prompt:
            text = (
                "TITLE: Bertemu dengan Sihir (1)\n\n"
                '"Oek. Oek."\n\n'
                "Vincent terbangun sambil mengerutkan kening. Di pegunungan sunyi tempat burung-burung pun terlelap, "
                "terdengar tangisan bayi yang baru lahir.\n\n"
                "***\n\n"
                "Di kandang kuda, Shirone kecil tersenyum menatap wajah sang pemburu."
            )
        else:
            text = (
                "Malam kian larut di pegunungan Kerajaan Tormia.\n\n"
                "Vincent memeluk bayi itu erat-erat sambil memikirkan istrinya, Olina."
            )
        return LLMResponse(text=text, input_tokens=500, output_tokens=200, model="fake-model")


class TestInfiniteMagePipeline(unittest.TestCase):
    def test_catalog_all_1277_korean_chapters_and_51_volumes(self) -> None:
        cat = NovelCatalog("korean")
        self.assertEqual(len(cat.chapters), 1277)
        self.assertEqual(len(cat.volumes), 51)
        self.assertEqual(sum(v.chapter_count for v in cat.volumes), 1277)

        ch1 = cat.read_chapter(1)
        self.assertEqual(ch1.volume, 1)
        self.assertIn("마법을 만나다", ch1.source_title)
        self.assertGreater(len(ch1.paragraphs), 50)
        # Ensure HTML entity &nbsp; was cleaned
        self.assertFalse(any("&nbsp;" in p for p in ch1.paragraphs))
        self.assertFalse(any(p.startswith("무한의 마법사") for p in ch1.paragraphs))

        # Check longest chapter (Ch 1276) chunks cleanly without splitting paragraphs
        ch1276 = cat.read_chapter(1276)
        self.assertEqual(ch1276.volume, 51)
        chunks = chunk_paragraphs(ch1276.paragraphs, max_chars=7500)
        self.assertGreaterEqual(len(chunks), 3)
        self.assertEqual(sum(len(c) for c in chunks), len(ch1276.paragraphs))

    def test_catalog_faqwiki_strips_js_noise(self) -> None:
        cat = NovelCatalog("faqwiki")
        ch1 = cat.read_chapter(1)
        self.assertFalse(any("Please enable JavaScript" in p for p in ch1.paragraphs))

    def test_glossary_matching_and_audit(self) -> None:
        g = Glossary()
        entries = g.relevant_entries("빈센트와 올리나는 시로네를 바라보았다. 스피릿 존이 열렸다.", source_mode="korean")
        ids = {e.id_term for e in entries}
        self.assertTrue({"Vincent", "Olina", "Shirone", "Spirit Zone"}.issubset(ids))

        # OCR mid-word space test
        entries_ocr = g.relevant_entries("시로 네가 말했다.", source_mode="korean")
        self.assertIn("Shirone", {e.id_term for e in entries_ocr})

        # Audit catches MTL drift ('Lian' instead of 'Rian') and leftover Hangul
        warnings = g.check_consistency("Lian berjalan bersama 시로네.")
        self.assertTrue(any("Lian" in w for w in warnings))
        self.assertTrue(any("Hangul" in w for w in warnings))

    def test_translate_and_build_valid_kindle_epub(self) -> None:
        settings = Settings.from_env(provider_override="gemini", source_override="korean")
        cat = NovelCatalog("korean")
        glossary = Glossary()
        fake = FakeProvider(settings)
        translator = ChapterTranslator(settings, cat, glossary, provider=fake)

        # Chapter 1 is ~6k chars -> 1 chunk; Chapter 1276 is ~22k chars -> multi-chunk
        res1 = translator.translate_chapter(1)
        self.assertEqual(res1.title_id, "Bertemu dengan Sihir (1)")
        self.assertGreaterEqual(len(res1.paragraphs), 4)

        res1276 = translator.translate_chapter(1276)
        self.assertGreater(fake.calls, 2)

        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            ch_dir = tmp_dir / "chapters"
            save_translated_chapter(res1, out_dir=ch_dir)
            save_translated_chapter(res1276, out_dir=ch_dir)

            loaded1 = load_translated_chapter(1, out_dir=ch_dir)
            self.assertIsNotNone(loaded1)
            assert loaded1 is not None
            self.assertEqual(loaded1.title_id, res1.title_id)

            epub_path = tmp_dir / "test_kindle.epub"
            build_kindle_epub(
                chapters=[loaded1, res1276],
                output_path=epub_path,
                book_title="Infinite Mage — Volume 01",
                subtitle="Volume 01 (Bab 1–25)",
            )
            self.assertTrue(epub_path.exists())

            with zipfile.ZipFile(epub_path, "r") as zf:
                infos = zf.infolist()
                # Strict EPUB spec: mimetype MUST be first & uncompressed
                self.assertEqual(infos[0].filename, "mimetype")
                self.assertEqual(infos[0].compress_type, zipfile.ZIP_STORED)
                self.assertEqual(zf.read("mimetype").decode("ascii"), "application/epub+zip")

                names = set(zf.namelist())
                for req in (
                    "META-INF/container.xml",
                    "OEBPS/content.opf",
                    "OEBPS/toc.ncx",
                    "OEBPS/nav.xhtml",
                    "OEBPS/titlepage.xhtml",
                    "OEBPS/cover.xhtml",
                    "OEBPS/cover.jpg",
                    "OEBPS/styles.css",
                    "OEBPS/ch_0001.xhtml",
                    "OEBPS/ch_1276.xhtml",
                ):
                    self.assertIn(req, names, f"Missing required EPUB file: {req}")

                # Parse EVERY XML/XHTML document strictly
                for name in names:
                    if name.endswith((".xml", ".opf", ".ncx", ".xhtml")):
                        ET.fromstring(zf.read(name))

                # Validate cover image dimensions (Kindle 1600x2560)
                from PIL import Image

                img = Image.open(io.BytesIO(zf.read("OEBPS/cover.jpg")))
                self.assertEqual(img.size, (1600, 2560))


if __name__ == "__main__":
    unittest.main(verbosity=2)
