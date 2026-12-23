"""Chapter translation orchestrator with chunking, continuity context, and auto-resume."""

from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from .catalog import ChapterContent, NovelCatalog
from .config import CHAPTERS_OUT_DIR, Settings
from .glossary import Glossary
from .prompt import build_chunk_user_prompt, build_system_prompt
from .providers import BaseProvider, create_provider


@dataclass
class TranslatedChapter:
    chapter: int
    volume: int
    source_mode: str
    source_title: str
    title_id: str
    paragraphs: list[str]
    provider: str
    model: str
    translated_at: str
    input_tokens: int
    output_tokens: int

    def to_dict(self) -> dict:
        return {
            "chapter": self.chapter,
            "volume": self.volume,
            "source_mode": self.source_mode,
            "source_title": self.source_title,
            "title_id": self.title_id,
            "paragraphs": self.paragraphs,
            "provider": self.provider,
            "model": self.model,
            "translated_at": self.translated_at,
            "usage": {
                "input_tokens": self.input_tokens,
                "output_tokens": self.output_tokens,
            },
        }

    @classmethod
    def from_json_file(cls, path: Path) -> "TranslatedChapter":
        data = json.loads(path.read_text(encoding="utf-8"))
        usage = data.get("usage", {})
        return cls(
            chapter=int(data["chapter"]),
            volume=int(data["volume"]),
            source_mode=str(data.get("source_mode", "korean")),
            source_title=str(data.get("source_title", "")),
            title_id=str(data["title_id"]),
            paragraphs=list(data["paragraphs"]),
            provider=str(data.get("provider", "")),
            model=str(data.get("model", "")),
            translated_at=str(data.get("translated_at", "")),
            input_tokens=int(usage.get("input_tokens", 0)),
            output_tokens=int(usage.get("output_tokens", 0)),
        )


def chapter_json_path(chapter_num: int, out_dir: Path | None = None) -> Path:
    base = out_dir or CHAPTERS_OUT_DIR
    return base / f"ch_{chapter_num:04d}.json"


def chapter_txt_path(chapter_num: int, out_dir: Path | None = None) -> Path:
    base = out_dir or CHAPTERS_OUT_DIR
    return base / f"ch_{chapter_num:04d}.txt"


def save_translated_chapter(item: TranslatedChapter, out_dir: Path | None = None) -> tuple[Path, Path]:
    base = out_dir or CHAPTERS_OUT_DIR
    base.mkdir(parents=True, exist_ok=True)
    jpath = chapter_json_path(item.chapter, base)
    tpath = chapter_txt_path(item.chapter, base)

    jpath.write_text(json.dumps(item.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8")

    # Also write clean human-editable .txt file
    txt_lines = [f"Bab {item.chapter}: {item.title_id}", "", *item.paragraphs]
    tpath.write_text("\n\n".join(txt_lines).strip() + "\n", encoding="utf-8")
    return jpath, tpath


def load_translated_chapter(chapter_num: int, out_dir: Path | None = None) -> TranslatedChapter | None:
    jpath = chapter_json_path(chapter_num, out_dir)
    if not jpath.exists():
        return None
    item = TranslatedChapter.from_json_file(jpath)
    # If the user manually edited the .txt file after JSON creation, sync from .txt automatically!
    tpath = chapter_txt_path(chapter_num, out_dir)
    if tpath.exists() and tpath.stat().st_mtime > jpath.stat().st_mtime + 1.0:
        edited_title, edited_paras = parse_editable_txt(tpath.read_text(encoding="utf-8"), item.title_id)
        item.title_id = edited_title
        item.paragraphs = edited_paras
    return item


def parse_editable_txt(raw_txt: str, fallback_title: str) -> tuple[str, list[str]]:
    blocks = [b.strip() for b in re.split(r"\n\s*\n", raw_txt.replace("\r\n", "\n")) if b.strip()]
    if not blocks:
        return fallback_title, []
    first = blocks[0]
    m = re.match(r"^Bab\s+\d+\s*[:\-–]\s*(.+)$", first, re.IGNORECASE)
    if m:
        return m.group(1).strip(), blocks[1:]
    return fallback_title, blocks


def chunk_paragraphs(paragraphs: list[str], max_chars: int) -> list[list[str]]:
    """Group paragraphs into chunks without splitting mid-paragraph."""
    chunks: list[list[str]] = []
    current: list[str] = []
    current_len = 0

    for p in paragraphs:
        add_len = len(p) + (2 if current else 0)
        if current and current_len + add_len > max_chars:
            chunks.append(current)
            current = [p]
            current_len = len(p)
        else:
            current.append(p)
            current_len += add_len
    if current:
        chunks.append(current)
    return chunks


def _parse_llm_output(text: str, expect_title: bool, fallback_title: str) -> tuple[str | None, list[str]]:
    cleaned = text.strip()
    # Strip accidental markdown code fences if a model emits them
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```[a-zA-Z]*\n?", "", cleaned)
        cleaned = re.sub(r"\n?```$", "", cleaned).strip()

    lines = cleaned.replace("\r\n", "\n").split("\n")
    title: str | None = None
    body_start = 0

    if expect_title:
        for idx, line in enumerate(lines[:5]):
            s = line.strip()
            if not s:
                continue
            m = re.match(r"^(?:TITLE|JUDUL)\s*:\s*(.+)$", s, re.IGNORECASE)
            if m:
                title = m.group(1).strip().strip('"').strip("'")
                body_start = idx + 1
                break
        if title is None:
            title = fallback_title

    body_text = "\n".join(lines[body_start:]).strip()
    # Split paragraphs on blank lines, or single newlines if model emitted single-spaced paragraphs
    raw_blocks = [b.strip() for b in re.split(r"\n\s*\n", body_text) if b.strip()]
    paragraphs: list[str] = []
    for block in raw_blocks:
        # Preserve each line as its own paragraph if the model used single line breaks between dialogues
        sublines = [ln.strip() for ln in block.split("\n") if ln.strip()]
        paragraphs.extend(sublines)
    return title, paragraphs


class ChapterTranslator:
    def __init__(
        self,
        settings: Settings,
        catalog: NovelCatalog,
        glossary: Glossary,
        provider: BaseProvider | None = None,
    ) -> None:
        self.settings = settings
        self.catalog = catalog
        self.glossary = glossary
        self.provider = provider or create_provider(settings)
        self.system_prompt = build_system_prompt(glossary, settings.source_mode)

    def translate_chapter(self, chapter_num: int) -> TranslatedChapter:
        src: ChapterContent = self.catalog.read_chapter(chapter_num)
        chunks = chunk_paragraphs(src.paragraphs, self.settings.max_chars_per_chunk)

        title_id = src.source_title
        all_paragraphs: list[str] = []
        total_in = 0
        total_out = 0

        for idx, chunk in enumerate(chunks):
            prev_tail = all_paragraphs[-3:] if all_paragraphs else None
            user_prompt = build_chunk_user_prompt(
                chapter_num=src.number,
                source_title=src.source_title,
                chunk_paragraphs=chunk,
                chunk_index=idx,
                total_chunks=len(chunks),
                glossary=self.glossary,
                source_mode=self.settings.source_mode,
                previous_tail_id=prev_tail,
            )
            resp = self.provider.complete(self.system_prompt, user_prompt)
            total_in += resp.input_tokens
            total_out += resp.output_tokens

            parsed_title, parsed_paras = _parse_llm_output(
                resp.text,
                expect_title=(idx == 0),
                fallback_title=src.source_title,
            )
            if idx == 0 and parsed_title:
                title_id = parsed_title
            all_paragraphs.extend(parsed_paras)

            if idx + 1 < len(chunks) and self.settings.delay_seconds > 0:
                time.sleep(self.settings.delay_seconds)

        return TranslatedChapter(
            chapter=src.number,
            volume=src.volume,
            source_mode=src.source_mode,
            source_title=src.source_title,
            title_id=title_id,
            paragraphs=all_paragraphs,
            provider=self.settings.provider,
            model=self.settings.model,
            translated_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
            input_tokens=total_in,
            output_tokens=total_out,
        )
