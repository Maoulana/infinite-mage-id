"""Catalog and clean parser for Infinite Mage source chapters and volumes."""

from __future__ import annotations

import html
import json
import re
from dataclasses import dataclass
from pathlib import Path

from .config import SOURCE_DIR, VOLUMES_PATH

SOURCE_DIRS = {
    "korean": SOURCE_DIR / "Infinity Mage Chapters 1-1277",
    "faqwiki": SOURCE_DIR / "faqwiki.us Translation" / "Chapters 1277",
    "english_mtl": SOURCE_DIR / "Infinity Mage Chapters 1-1277 Translated",
}

BOILERPLATE_PREFIXES = (
    "무한의 마법사",
    "infinite wizard",
    "infinite mage -",
    "please enable javascript",
)


@dataclass(frozen=True)
class VolumeInfo:
    volume: int
    title: str
    start_chapter: int
    end_chapter: int

    @property
    def chapter_count(self) -> int:
        return self.end_chapter - self.start_chapter + 1


@dataclass(frozen=True)
class ChapterEntry:
    number: int
    volume: int
    raw_title: str
    path: Path
    source_mode: str


@dataclass(frozen=True)
class ChapterContent:
    number: int
    volume: int
    source_mode: str
    source_title: str
    paragraphs: list[str]

    @property
    def char_count(self) -> int:
        return sum(len(p) for p in self.paragraphs)


def load_volumes() -> list[VolumeInfo]:
    if not VOLUMES_PATH.exists():
        raise FileNotFoundError(f"File pemetaan volume tidak ditemukan: {VOLUMES_PATH}")
    data = json.loads(VOLUMES_PATH.read_text(encoding="utf-8"))
    return [
        VolumeInfo(
            volume=int(v["volume"]),
            title=str(v["title"]),
            start_chapter=int(v["start_chapter"]),
            end_chapter=int(v["end_chapter"]),
        )
        for v in data["volumes"]
    ]


def chapter_to_volume_map(volumes: list[VolumeInfo]) -> dict[int, int]:
    mapping: dict[int, int] = {}
    for vol in volumes:
        for ch in range(vol.start_chapter, vol.end_chapter + 1):
            mapping[ch] = vol.volume
    return mapping


def _clean_filename_title(raw: str) -> str:
    title = raw.strip()
    # Fix missing closing parenthesis in rare filenames like '무한이란(3'
    if title.count("(") > title.count(")"):
        title += ")"
    # Remove trailing page/comment count digits like '마법을 만나다 (1) 4'
    title = re.sub(r"\s+\d+$", "", title).strip()
    return title


class NovelCatalog:
    def __init__(self, source_mode: str = "korean") -> None:
        if source_mode not in SOURCE_DIRS:
            raise ValueError(f"source_mode tidak valid: '{source_mode}'. Pilihan: {list(SOURCE_DIRS)}")
        self.source_mode = source_mode
        self.source_dir = SOURCE_DIRS[source_mode]
        if not self.source_dir.exists():
            raise FileNotFoundError(
                f"Folder sumber tidak ditemukan: {self.source_dir}\n"
                "Pastikan repo TushBT/InfinityMageNovel sudah di-clone ke folder 'source/'."
            )
        self.volumes = load_volumes()
        self.vol_by_num = {v.volume: v for v in self.volumes}
        self._ch_to_vol = chapter_to_volume_map(self.volumes)
        self.chapters: dict[int, ChapterEntry] = self._scan_chapters()

    def _scan_chapters(self) -> dict[int, ChapterEntry]:
        entries: dict[int, ChapterEntry] = {}
        pattern = re.compile(r"^Chapter\s*-\s*(\d+)\s*-(.*)\.txt$", re.IGNORECASE)
        for path in self.source_dir.glob("*.txt"):
            match = pattern.match(path.name)
            if not match:
                continue
            num = int(match.group(1))
            raw_title = _clean_filename_title(match.group(2))
            entries[num] = ChapterEntry(
                number=num,
                volume=self._ch_to_vol.get(num, 1),
                raw_title=raw_title,
                path=path,
                source_mode=self.source_mode,
            )
        return dict(sorted(entries.items()))

    def get_volume(self, volume_num: int) -> VolumeInfo:
        if volume_num not in self.vol_by_num:
            raise KeyError(f"Volume {volume_num} tidak ditemukan (tersedia 1–{len(self.volumes)}).")
        return self.vol_by_num[volume_num]

    def resolve_chapters(
        self,
        chapter_spec: str | None = None,
        volume_spec: str | None = None,
    ) -> list[int]:
        """Parse chapter/volume selector like '1', '1-10', '1,3,5-8' into sorted chapter numbers."""
        selected: set[int] = set()
        if volume_spec:
            for vnum in parse_number_spec(volume_spec):
                vol = self.get_volume(vnum)
                selected.update(range(vol.start_chapter, vol.end_chapter + 1))
        if chapter_spec:
            for cnum in parse_number_spec(chapter_spec):
                if cnum not in self.chapters:
                    raise KeyError(f"Chapter {cnum} tidak ditemukan di sumber '{self.source_mode}'.")
                selected.add(cnum)
        return sorted(c for c in selected if c in self.chapters)

    def read_chapter(self, chapter_num: int) -> ChapterContent:
        if chapter_num not in self.chapters:
            raise KeyError(f"Chapter {chapter_num} tidak ditemukan.")
        entry = self.chapters[chapter_num]
        raw_text = _read_text_smart(entry.path)
        title, paragraphs = clean_chapter_text(raw_text, fallback_title=entry.raw_title, chapter_num=chapter_num)
        return ChapterContent(
            number=chapter_num,
            volume=entry.volume,
            source_mode=self.source_mode,
            source_title=title,
            paragraphs=paragraphs,
        )


def parse_number_spec(spec: str) -> list[int]:
    """Parse specs like '1', '1-5', '1,3,7-10' into sorted unique ints."""
    nums: set[int] = set()
    for part in spec.split(","):
        part = part.strip()
        if not part:
            continue
        if "-" in part:
            a_str, b_str = part.split("-", 1)
            a, b = int(a_str.strip()), int(b_str.strip())
            if a > b:
                a, b = b, a
            nums.update(range(a, b + 1))
        else:
            nums.add(int(part))
    return sorted(nums)


def _read_text_smart(path: Path) -> str:
    raw = path.read_bytes()
    for enc in ("utf-8-sig", "utf-8", "cp949", "euc-kr"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")


def clean_chapter_text(raw_text: str, fallback_title: str, chapter_num: int) -> tuple[str, list[str]]:
    """Strip HTML entities, scraper noise, and top boilerplate; return (title, paragraphs)."""
    # Normalize HTML entities (&nbsp;, &amp;, etc.) and line breaks
    text = html.unescape(raw_text).replace("\u00a0", " ")
    raw_lines = [line.strip() for line in text.replace("\r\n", "\n").replace("\r", "\n").split("\n")]

    cleaned_lines: list[str] = []
    extracted_title: str | None = None
    in_header = True

    for line in raw_lines:
        if not line:
            continue
        lower = line.lower()

        # Skip known scraper / header boilerplate anywhere at top
        if any(lower.startswith(prefix) for prefix in BOILERPLATE_PREFIXES):
            continue

        # Skip pure separator lines in header area (keep mid-chapter scene breaks as ***)
        if re.fullmatch(r"[-=_~*·•\s]{3,}", line):
            if in_header:
                continue
            cleaned_lines.append("***")
            continue

        if in_header:
            # Pattern: [1] 마법을 만나다 (1)  or  Chapter 1
            m_bracket = re.match(r"^\[\d+\]\s*(.+)$", line)
            if m_bracket:
                extracted_title = m_bracket.group(1).strip()
                in_header = False
                continue
            if re.fullmatch(rf"Chapter\s*{chapter_num}\b.*", line, re.IGNORECASE):
                rest = re.sub(rf"^Chapter\s*{chapter_num}\s*[-:]?\s*", "", line, flags=re.IGNORECASE).strip()
                if rest:
                    extracted_title = rest
                in_header = False
                continue
            # If the very first non-empty line matches fallback_title (common in later Korean chapters like '최종장(5)')
            if _norm_cmp(line) == _norm_cmp(fallback_title):
                extracted_title = line
                in_header = False
                continue
            in_header = False

        # Collapse accidental multiple spaces inside a paragraph
        line = re.sub(r"[ \t]{2,}", " ", line).strip()
        cleaned_lines.append(line)

    # Remove trailing duplicate scene-break markers
    while cleaned_lines and cleaned_lines[-1] == "***":
        cleaned_lines.pop()

    title = extracted_title or fallback_title or f"Bab {chapter_num}"
    return title, cleaned_lines


def _norm_cmp(s: str) -> str:
    return re.sub(r"\s+", "", s).lower()
