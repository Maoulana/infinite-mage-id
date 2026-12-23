"""Prompt builder for natural Indonesian fantasy novel translation."""

from __future__ import annotations

from .glossary import Glossary


def build_system_prompt(glossary: Glossary, source_mode: str) -> str:
    src_lang = "bahasa Korea asli (raw)" if source_mode == "korean" else "bahasa Inggris"
    style_bullets = "\n".join(f"{i}. {rule}" for i, rule in enumerate(glossary.style_notes, start=1))

    return f"""Kamu adalah penerjemah sastra profesional spesialis novel fantasi Korea ke bahasa Indonesia.
Tugasmu adalah menerjemahkan novel "{glossary.novel_title}" ({glossary.korean_title}) karya {glossary.author} dari {src_lang} ke bahasa Indonesia yang natural, mengalir, atmosferik, dan nyaman dibaca di Kindle.

PANDUAN GAYA & KUALITAS:
{style_bullets}

ATURAN FORMAT OUTPUT (WAJIB DIIKUTI):
- Jangan sertakan komentar pembuka, penutup, catatan penerjemah, atau pagar markdown (```).
- Pertahankan pembagian paragraf persis sesuai alur cerita (pisahkan tiap paragraf dengan satu baris kosong).
- Jika ada pemisah adegan `***`, pertahankan sebagai baris `***`.
- Jangan meringkas, melewatkan kalimat, atau mengubah alur cerita.
- Pastikan jenis kelamin tokoh, kata ganti orang, serta istilah sihir 100% konsisten dengan glosarium."""


def build_chunk_user_prompt(
    chapter_num: int,
    source_title: str,
    chunk_paragraphs: list[str],
    chunk_index: int,
    total_chunks: int,
    glossary: Glossary,
    source_mode: str,
    previous_tail_id: list[str] | None = None,
) -> str:
    body_text = "\n\n".join(chunk_paragraphs)
    glossary_block = glossary.format_for_prompt(f"{source_title}\n{body_text}", source_mode=source_mode)

    parts: list[str] = [
        f"GLOSARIUM WAJIB UNTUK BAGIAN INI:\n{glossary_block}",
    ]

    if previous_tail_id:
        tail_str = "\n\n".join(previous_tail_id)
        parts.append(
            "KONTEKS PARAGRAF SEBELUMNYA (SUDAH DITERJEMAHKAN — JANGAN DITERJEMAHKAN ULANG, "
            "gunakan hanya untuk menjaga kesinambungan nada, sudut pandang, dan kata ganti):\n"
            f"{tail_str}"
        )

    if chunk_index == 0:
        parts.append(
            f"Terjemahkan Bab {chapter_num} berikut ke bahasa Indonesia.\n"
            "Baris PERTAMA output HARUS berupa judul bab dalam format persis:\n"
            "TITLE: <Judul Bab Bahasa Indonesia>\n"
            "Lalu kosongkan satu baris, kemudian lanjutkan seluruh paragraf isi terjemahannya.\n\n"
            f"JUDUL SUMBER: {source_title}\n\n"
            f"TEKS SUMBER:\n{body_text}"
        )
    else:
        parts.append(
            f"Lanjutkan terjemahan Bab {chapter_num} (bagian {chunk_index + 1} dari {total_chunks}) ke bahasa Indonesia.\n"
            "Langsung tulis paragraf terjemahannya saja TANPA baris 'TITLE:' dan TANPA mengulang konteks sebelumnya.\n\n"
            f"TEKS SUMBER:\n{body_text}"
        )

    return "\n\n---\n\n".join(parts)
