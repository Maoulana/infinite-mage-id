"""Glossary manager with smart per-chapter relevance filtering and consistency audit."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path

from .config import GLOSSARY_PATH


@dataclass(frozen=True)
class GlossaryEntry:
    category: str
    ko: str
    en: tuple[str, ...]
    id_term: str
    gender: str
    note: str


class Glossary:
    def __init__(self, path: Path | None = None) -> None:
        self.path = path or GLOSSARY_PATH
        data = json.loads(self.path.read_text(encoding="utf-8"))
        self.novel_title: str = data.get("novel_title", "Infinite Mage")
        self.korean_title: str = data.get("korean_title", "무한의 마법사")
        self.author: str = data.get("author", "Kim Chi-woo")
        self.style_notes: list[str] = list(data.get("style_notes", []))
        self.entries: list[GlossaryEntry] = []

        for cat in ("characters", "places_and_orgs", "terms"):
            for item in data.get(cat, []):
                self.entries.append(
                    GlossaryEntry(
                        category=cat,
                        ko=str(item.get("ko", "")).strip(),
                        en=tuple(str(x).strip() for x in item.get("en", []) if str(x).strip()),
                        id_term=str(item.get("id", "")).strip(),
                        gender=str(item.get("gender", "")).strip(),
                        note=str(item.get("note", "")).strip(),
                    )
                )

    def relevant_entries(self, text: str, source_mode: str = "korean") -> list[GlossaryEntry]:
        """Return glossary entries matched in the text plus essential core protagonist terms."""
        lower_text = text.lower()
        # Always include core anchor entries (Shirone, Spirit Zone, Immortal Function, Schema)
        core_ids = {"Shirone", "Spirit Zone", "Immortal Function", "Schema"}
        matched: list[GlossaryEntry] = []

        for entry in self.entries:
            if entry.id_term in core_ids:
                matched.append(entry)
                continue
            if source_mode == "korean":
                if entry.ko and entry.ko in text:
                    matched.append(entry)
                    continue
                # Handle OCR mid-word spaces for Korean multi-syllable terms (e.g. 시로 네)
                if entry.ko and len(entry.ko) >= 2:
                    compact_text = re.sub(r"\s+", "", text)
                    if entry.ko.replace(" ", "") in compact_text:
                        matched.append(entry)
                        continue
            else:
                if any(re.search(rf"\b{re.escape(v.lower())}\b", lower_text) for v in entry.en):
                    matched.append(entry)
                    continue
        return matched

    def format_for_prompt(self, text: str, source_mode: str = "korean") -> str:
        entries = self.relevant_entries(text, source_mode=source_mode)
        if not entries:
            return "(Tidak ada entri glosarium khusus yang muncul di bagian ini.)"

        lines: list[str] = []
        for e in entries:
            src_label = e.ko if (source_mode == "korean" and e.ko) else "/".join(e.en)
            extra_parts = []
            if e.gender in ("M", "F"):
                extra_parts.append("pria" if e.gender == "M" else "wanita")
            if e.note:
                extra_parts.append(e.note)
            extra = f" ({'; '.join(extra_parts)})" if extra_parts else ""
            lines.append(f"- {src_label} -> {e.id_term}{extra}")
        return "\n".join(lines)

    def check_consistency(self, translated_text: str) -> list[str]:
        """Detect known MTL drift or inconsistent spellings in a translated Indonesian text."""
        warnings: list[str] = []
        # Check English wrong variants that shouldn't slip in (like Lian instead of Rian, Sirone instead of Shirone)
        for e in self.entries:
            for variant in e.en:
                if variant.lower() == e.id_term.lower():
                    continue
                if re.search(rf"\b{re.escape(variant)}\b", translated_text):
                    warnings.append(f"Ditemukan varian '{variant}' — seharusnya '{e.id_term}'")
        # Check leftover Hangul characters
        if re.search(r"[\uAC00-\uD7A3]", translated_text):
            warnings.append("Masih terdapat huruf Hangul Korea yang belum diterjemahkan.")
        return warnings
