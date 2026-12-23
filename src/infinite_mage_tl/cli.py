"""Command-line interface for the Infinite Mage Indonesian Translation Project."""

from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
import sys
import time
from pathlib import Path

from .catalog import NovelCatalog
from .config import CHAPTERS_OUT_DIR, COVERS_DIR, EPUB_OUT_DIR, SEASONS_OUT_DIR, Settings
from .epub_builder import (
    build_kindle_epub,
    build_kindle_omnibus_epub,
    default_volume_epub_path,
)
from .glossary import Glossary
from .providers import ProviderError
from .translator import (
    ChapterTranslator,
    chunk_paragraphs,
    load_translated_chapter,
    save_translated_chapter,
)


def cmd_catalog(args: argparse.Namespace) -> int:
    settings = Settings.from_env(source_override=args.source)
    catalog = NovelCatalog(settings.source_mode)
    print(f"Infinite Mage — Katalog Sumber ({settings.source_mode})")
    print(f"Total Bab   : {len(catalog.chapters)}")
    print(f"Total Volume: {len(catalog.volumes)}\n")
    print(f"{'Vol':>4}  {'Bab':>11}  {'Jumlah':>6}  Judul Bab Pertama")
    print("-" * 72)
    limit = args.limit or len(catalog.volumes)
    for vol in catalog.volumes[:limit]:
        first_ch = catalog.chapters.get(vol.start_chapter)
        first_title = first_ch.raw_title if first_ch else "-"
        print(
            f"{vol.volume:>4}  {vol.start_chapter:>4}–{vol.end_chapter:<5}  {vol.chapter_count:>6}  {first_title}"
        )
    if limit < len(catalog.volumes):
        print(f"... ({len(catalog.volumes) - limit} volume lainnya; pakai --limit 51 untuk tampilkan semua)")
    return 0


def cmd_status(args: argparse.Namespace) -> int:
    settings = Settings.from_env(source_override=args.source)
    catalog = NovelCatalog(settings.source_mode)
    done_chapters: set[int] = set()
    if CHAPTERS_OUT_DIR.exists():
        for p in CHAPTERS_OUT_DIR.glob("ch_*.json"):
            try:
                done_chapters.add(int(p.stem.split("_")[1]))
            except (IndexError, ValueError):
                continue

    total_done = len(done_chapters)
    total_all = len(catalog.chapters)
    pct = (total_done / total_all * 100.0) if total_all else 0.0
    print(f"Progress Terjemahan Infinite Mage: {total_done}/{total_all} bab ({pct:.1f}%)\n")

    shown = 0
    for vol in catalog.volumes:
        vol_chs = range(vol.start_chapter, vol.end_chapter + 1)
        vol_done = sum(1 for c in vol_chs if c in done_chapters)
        epub_exists = default_volume_epub_path(vol.volume).exists()
        if args.all or vol_done > 0 or vol.volume <= 5:
            mark = "EPUB OK" if epub_exists else ("SIAP EPUB" if vol_done == vol.chapter_count else "-")
            print(
                f"  Vol {vol.volume:02d} (Bab {vol.start_chapter:4d}–{vol.end_chapter:4d}): "
                f"{vol_done:2d}/{vol.chapter_count:2d} bab  [{mark}]"
            )
            shown += 1
    if not args.all and shown < len(catalog.volumes):
        print("\nGunakan `python translate.py status --all` untuk melihat seluruh 51 volume.")
    return 0


def cmd_estimate(args: argparse.Namespace) -> int:
    settings = Settings.from_env(source_override=args.source)
    catalog = NovelCatalog(settings.source_mode)
    if args.volume and not args.chapters and args.build_epub:
        from .catalog import parse_number_spec

        vol_nums = parse_number_spec(args.volume)
        if len(vol_nums) > 1:
            return _translate_volumes_sequentially(args, settings, catalog, glossary, vol_nums)

    chapters = catalog.resolve_chapters(args.chapters, args.volume)
    if not chapters:
        print("Pilih target dengan --volume (mis. 1) atau --chapters (mis. 1-25).")
        return 1

    total_chars = 0
    total_chunks = 0
    already_done = 0
    for cnum in chapters:
        if not args.force and load_translated_chapter(cnum) is not None:
            already_done += 1
            continue
        ch = catalog.read_chapter(cnum)
        total_chars += ch.char_count
        total_chunks += len(chunk_paragraphs(ch.paragraphs, settings.max_chars_per_chunk))

    pending = len(chapters) - already_done
    # Rough token estimate: Korean ~1.0–1.3 token/char; English ~0.28 token/char; ID output ~1.3x input
    tok_per_char = 1.1 if settings.source_mode == "korean" else 0.3
    est_in_tokens = int(total_chars * tok_per_char) + (total_chunks * 650)
    est_out_tokens = int(total_chars * (1.2 if settings.source_mode == "korean" else 0.35))

    print(f"Estimasi Terjemahan ({settings.source_mode} -> Indonesia)")
    print(f"  Target bab          : {len(chapters)} bab ({already_done} sudah selesai, {pending} akan diterjemahkan)")
    print(f"  Total karakter      : {total_chars:,} karakter")
    print(f"  Total panggilan API : {total_chunks} chunk")
    print(f"  Perkiraan token     : ~{est_in_tokens:,} input + ~{est_out_tokens:,} output")
    print("\nPerkiraan biaya (sangat indikatif):")
    print(f"  - Gemini 2.5 Flash  : ~${(est_in_tokens * 0.15 + est_out_tokens * 0.60) / 1_000_000:.3f}")
    print(f"  - DeepSeek Chat     : ~${(est_in_tokens * 0.27 + est_out_tokens * 1.10) / 1_000_000:.3f}")
    print(f"  - GPT-4.1 Mini      : ~${(est_in_tokens * 0.40 + est_out_tokens * 1.60) / 1_000_000:.3f}")
    return 0


def cmd_translate(args: argparse.Namespace) -> int:
    settings = Settings.from_env(
        provider_override=args.provider,
        model_override=args.model,
        source_override=args.source,
    )
    catalog = NovelCatalog(settings.source_mode)
    glossary = Glossary()
    if args.volume and not args.chapters and args.build_epub:
        from .catalog import parse_number_spec

        vol_nums = parse_number_spec(args.volume)
        if len(vol_nums) > 1:
            return _translate_volumes_sequentially(args, settings, catalog, glossary, vol_nums)

    chapters = catalog.resolve_chapters(args.chapters, args.volume)
    if not chapters:
        print("Pilih target dengan --volume (mis. --volume 1) atau --chapters (mis. --chapters 1-5).")
        return 1

    workers = max(1, int(args.workers or 1))
    print(
        f"Memulai terjemahan | Provider: {settings.provider} ({settings.model}) | "
        f"Sumber: {settings.source_mode} | Target: {len(chapters)} bab | Workers: {workers}"
    )
    try:
        translator = ChapterTranslator(settings, catalog, glossary)
    except ProviderError as exc:
        print(f"Error konfigurasi provider: {exc}")
        return 1

    done_now = 0
    skipped = 0
    failed = 0
    total_in = 0
    total_out = 0

    pending: list[int] = []
    for cnum in chapters:
        if not args.force and load_translated_chapter(cnum) is not None:
            skipped += 1
        else:
            pending.append(cnum)

    if skipped:
        print(f"Melewati {skipped} bab yang sudah selesai (pakai --force untuk menerjemahkan ulang).")

    if workers == 1:
        for idx, cnum in enumerate(pending, start=1):
            t0 = time.time()
            print(f"[{idx}/{len(pending)}] Menerjemahkan Bab {cnum:04d}...", end=" ", flush=True)
            try:
                result = translator.translate_chapter(cnum)
            except ProviderError as exc:
                print(f"GAGAL!\n  Detail: {exc}")
                print("  Progress bab sebelumnya sudah tersimpan aman. Jalankan perintah yang sama untuk melanjutkan.")
                return 1

            save_translated_chapter(result)
            dt = time.time() - t0
            done_now += 1
            total_in += result.input_tokens
            total_out += result.output_tokens

            warnings = glossary.check_consistency("\n".join(result.paragraphs))
            warn_note = f" | {len(warnings)} catatan glosarium" if warnings else ""
            print(
                f"OK ({dt:.1f}s, {len(result.paragraphs)} paragraf, "
                f"{result.input_tokens}+{result.output_tokens} tok) -> '{result.title_id}'{warn_note}"
            )
            for w in warnings[:3]:
                print(f"    ! {w}")

            if idx < len(pending) and settings.delay_seconds > 0:
                time.sleep(settings.delay_seconds)
    else:
        def _run_one(cnum: int):
            t0 = time.time()
            res = translator.translate_chapter(cnum)
            save_translated_chapter(res)
            return cnum, res, time.time() - t0

        completed = 0
        with ThreadPoolExecutor(max_workers=workers) as pool:
            future_map = {pool.submit(_run_one, c): c for c in pending}
            for fut in as_completed(future_map):
                cnum = future_map[fut]
                completed += 1
                try:
                    _, result, dt = fut.result()
                except ProviderError as exc:
                    failed += 1
                    print(f"[{completed}/{len(pending)}] Bab {cnum:04d} GAGAL: {exc}")
                    continue

                done_now += 1
                total_in += result.input_tokens
                total_out += result.output_tokens
                warnings = glossary.check_consistency("\n".join(result.paragraphs))
                warn_note = f" | {len(warnings)} catatan glosarium" if warnings else ""
                print(
                    f"[{completed}/{len(pending)}] Bab {cnum:04d} OK ({dt:.1f}s, "
                    f"{len(result.paragraphs)} paragraf, {result.input_tokens}+{result.output_tokens} tok) "
                    f"-> '{result.title_id}'{warn_note}"
                )

    print(
        f"\nSelesai! Baru diterjemahkan: {done_now} bab | Dilewati: {skipped} bab | Gagal: {failed} bab | "
        f"Total token: {total_in:,} in + {total_out:,} out"
    )
    print(f"File hasil tersimpan di: {CHAPTERS_OUT_DIR}")
    if failed:
        print("Ada bab yang gagal; jalankan ulang perintah yang sama untuk otomatis melanjutkan bab yang belum selesai.")
        return 1

    if args.build_epub and args.volume:
        print("\nMembangun EPUB otomatis...")
        epub_args = argparse.Namespace(
            volume=args.volume,
            chapters=None,
            title=None,
            output=None,
            cover=None,
            source=settings.source_mode,
            allow_partial=True,
        )
        return cmd_epub(epub_args)
    return 0


def _translate_volumes_sequentially(
    args: argparse.Namespace,
    settings: Settings,
    catalog: NovelCatalog,
    glossary: Glossary,
    vol_nums: list[int],
) -> int:
    """Translate multiple volumes one by one, building each Kindle EPUB immediately upon completion."""
    failed_vols: list[int] = []
    t_all = time.time()
    for v_idx, vnum in enumerate(vol_nums, start=1):
        vol = catalog.get_volume(vnum)
        print(
            f"\n==================== VOLUME {vnum:02d} ({v_idx}/{len(vol_nums)}) | "
            f"Bab {vol.start_chapter}–{vol.end_chapter} ({vol.chapter_count} bab) ===================="
        )
        sub_args = argparse.Namespace(
            volume=str(vnum),
            chapters=None,
            provider=args.provider,
            model=args.model,
            source=settings.source_mode,
            force=args.force,
            workers=args.workers,
            build_epub=True,
        )
        rc = cmd_translate(sub_args)
        if rc != 0:
            # One automatic recovery pass for any transient chapter error in this volume
            print(f"Mencoba ulang bab yang gagal di Volume {vnum:02d}...")
            sub_args.force = False
            rc = cmd_translate(sub_args)
        if rc != 0:
            failed_vols.append(vnum)

    elapsed_min = (time.time() - t_all) / 60.0
    print(f"\n==================== RINGKASAN BATCH ({elapsed_min:.1f} menit) ====================")
    print(f"Total volume diproses : {len(vol_nums)}")
    print(f"Volume gagal          : {failed_vols if failed_vols else 'Tidak ada (100% sukses!)'}")
    return 0 if not failed_vols else 1


def cmd_epub(args: argparse.Namespace) -> int:
    settings = Settings.from_env(source_override=args.source)
    catalog = NovelCatalog(settings.source_mode)
    cover_path = Path(args.cover) if args.cover else None

    # Mode 1: Build per-volume EPUB(s) when --volume is specified without --chapters
    if args.volume and not args.chapters:
        from .catalog import parse_number_spec

        vol_nums = parse_number_spec(args.volume)
        built = 0
        for vnum in vol_nums:
            vol = catalog.get_volume(vnum)
            loaded = []
            missing = []
            for cnum in range(vol.start_chapter, vol.end_chapter + 1):
                item = load_translated_chapter(cnum)
                if item is not None:
                    loaded.append(item)
                else:
                    missing.append(cnum)

            if not loaded:
                print(f"Volume {vnum:02d}: belum ada bab yang diterjemahkan (Bab {vol.start_chapter}–{vol.end_chapter}).")
                continue
            if missing and not args.allow_partial:
                print(
                    f"Volume {vnum:02d}: kurang {len(missing)} bab ({missing[:5]}...). "
                    "Terjemahkan sisanya dulu atau tambahkan flag --allow-partial."
                )
                continue

            out_path = Path(args.output) if (args.output and len(vol_nums) == 1) else default_volume_epub_path(vnum)
            book_title = args.title or f"Infinite Mage — Volume {vnum:02d}"
            subtitle = f"Volume {vnum:02d} (Bab {loaded[0].chapter}–{loaded[-1].chapter})"
            build_kindle_epub(
                chapters=loaded,
                output_path=out_path,
                book_title=book_title,
                subtitle=subtitle,
                cover_path=cover_path,
            )
            size_kb = out_path.stat().st_size / 1024
            partial_note = f" (parsial: {len(loaded)}/{vol.chapter_count} bab)" if missing else ""
            print(f"EPUB Kindle dibuat: {out_path} ({size_kb:.1f} KB, {len(loaded)} bab){partial_note}")
            built += 1
        return 0 if built > 0 else 1

    # Mode 2: Custom chapter range EPUB
    chapters_nums = catalog.resolve_chapters(args.chapters, args.volume)
    if not chapters_nums:
        print("Pilih target dengan --volume (mis. --volume 1) atau --chapters (mis. --chapters 1-10).")
        return 1

    loaded = []
    missing = []
    for cnum in chapters_nums:
        item = load_translated_chapter(cnum)
        if item is not None:
            loaded.append(item)
        else:
            missing.append(cnum)

    if not loaded:
        print("Belum ada satu pun bab di rentang tersebut yang diterjemahkan.")
        return 1
    if missing and not args.allow_partial:
        print(f"Ada {len(missing)} bab belum diterjemahkan ({missing[:5]}...). Tambahkan --allow-partial untuk tetap membuat EPUB.")
        return 1

    first_c, last_c = loaded[0].chapter, loaded[-1].chapter
    out_path = (
        Path(args.output)
        if args.output
        else EPUB_OUT_DIR / f"Infinite_Mage_Bab_{first_c:04d}-{last_c:04d}_ID.epub"
    )
    book_title = args.title or f"Infinite Mage (Bab {first_c}–{last_c})"
    subtitle = f"Bab {first_c}–{last_c}"
    build_kindle_epub(
        chapters=loaded,
        output_path=out_path,
        book_title=book_title,
        subtitle=subtitle,
        cover_path=cover_path,
    )
    print(f"EPUB Kindle dibuat: {out_path} ({out_path.stat().st_size / 1024:.1f} KB, {len(loaded)} bab)")
    return 0


DEFAULT_SEASONS = [
    (1, 1, 10, "Sekolah Sihir Alpheas"),
    (2, 11, 20, "Ujian & Rahasia Cahaya"),
    (3, 21, 30, "Pulau Galliant & Penyihir Agung"),
    (4, 31, 40, "Alam Surga & Para Transenden"),
    (5, 41, 51, "Cakrawala Tak Terbatas"),
]


def cmd_seasons(args: argparse.Namespace) -> int:
    settings = Settings.from_env(source_override=args.source)
    catalog = NovelCatalog(settings.source_mode)
    out_dir = Path(args.output_dir) if args.output_dir else SEASONS_OUT_DIR

    selected = set(range(1, 6))
    if args.season:
        from .catalog import parse_number_spec

        selected = set(parse_number_spec(args.season))

    built = 0
    for snum, v_start, v_end, arc_name in DEFAULT_SEASONS:
        if snum not in selected:
            continue
        vol_groups = []
        missing_chs = []
        for vnum in range(v_start, v_end + 1):
            vol = catalog.get_volume(vnum)
            chs = []
            for cnum in range(vol.start_chapter, vol.end_chapter + 1):
                item = load_translated_chapter(cnum)
                if item is not None:
                    chs.append(item)
                else:
                    missing_chs.append(cnum)
            if chs:
                vol_groups.append((vnum, chs))

        if not vol_groups:
            print(f"Season {snum:02d}: belum ada bab yang diterjemahkan.")
            continue
        if missing_chs and not args.allow_partial:
            print(f"Season {snum:02d}: kurang {len(missing_chs)} bab. Gunakan --allow-partial jika ingin tetap dibuat.")
            continue

        cover_candidate = COVERS_DIR / f"season_{snum:02d}.jpg"
        cover_path = cover_candidate if cover_candidate.exists() else None
        out_path = out_dir / f"Infinite_Mage_Season_{snum:02d}_Vol_{v_start:02d}-{v_end:02d}_ID.epub"
        book_title = f"Infinite Mage — Season {snum:02d}: {arc_name}"
        subtitle = f"Season {snum:02d} • {arc_name} (Volume {v_start:02d}–{v_end:02d})"

        build_kindle_omnibus_epub(
            volume_groups=vol_groups,
            output_path=out_path,
            book_title=book_title,
            subtitle=subtitle,
            cover_path=cover_path,
        )
        total_chs = sum(len(chs) for _, chs in vol_groups)
        size_mb = out_path.stat().st_size / (1024 * 1024)
        cov_note = "custom cover" if cover_path else "auto cover"
        print(
            f"Season {snum:02d} EPUB dibuat: {out_path} "
            f"({size_mb:.2f} MB, {len(vol_groups)} vol / {total_chs} bab, {cov_note})"
        )
        built += 1
    return 0 if built > 0 else 1


def cmd_check(args: argparse.Namespace) -> int:
    settings = Settings.from_env(source_override=args.source)
    catalog = NovelCatalog(settings.source_mode)
    glossary = Glossary()
    if args.volume and not args.chapters and args.build_epub:
        from .catalog import parse_number_spec

        vol_nums = parse_number_spec(args.volume)
        if len(vol_nums) > 1:
            return _translate_volumes_sequentially(args, settings, catalog, glossary, vol_nums)

    chapters = catalog.resolve_chapters(args.chapters, args.volume)
    if not chapters:
        if CHAPTERS_OUT_DIR.exists():
            chapters = sorted(int(p.stem.split("_")[1]) for p in CHAPTERS_OUT_DIR.glob("ch_*.json"))
    if not chapters:
        print("Belum ada bab terjemahan untuk diperiksa.")
        return 0

    total_issues = 0
    checked = 0
    for cnum in chapters:
        item = load_translated_chapter(cnum)
        if item is None:
            continue
        checked += 1
        text = f"{item.title_id}\n" + "\n".join(item.paragraphs)
        warnings = glossary.check_consistency(text)
        if warnings:
            print(f"Bab {cnum:04d} ({item.title_id}):")
            for w in warnings:
                print(f"  - {w}")
            total_issues += len(warnings)

    print(f"\nPemeriksaan selesai: {checked} bab diperiksa, {total_issues} catatan ditemukan.")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="translate.py",
        description="Project Terjemahan Novel Infinite Mage (Bahasa Indonesia -> Kindle EPUB)",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_cat = sub.add_parser("catalog", help="Tampilkan daftar volume dan rentang bab novel")
    p_cat.add_argument("--source", choices=["korean", "faqwiki", "english_mtl"], default=None)
    p_cat.add_argument("--limit", type=int, default=15, help="Jumlah volume yang ditampilkan (default: 15)")
    p_cat.set_defaults(func=cmd_catalog)

    p_stat = sub.add_parser("status", help="Lihat progress terjemahan per volume")
    p_stat.add_argument("--source", choices=["korean", "faqwiki", "english_mtl"], default=None)
    p_stat.add_argument("--all", action="store_true", help="Tampilkan semua 51 volume")
    p_stat.set_defaults(func=cmd_status)

    p_est = sub.add_parser("estimate", help="Hitung estimasi token & perkiraan biaya API sebelum menerjemahkan")
    p_est.add_argument("--volume", help="Nomor/rentang volume, mis. 1 atau 1-3")
    p_est.add_argument("--chapters", help="Nomor/rentang bab, mis. 1-5 atau 1,2,10-15")
    p_est.add_argument("--source", choices=["korean", "faqwiki", "english_mtl"], default=None)
    p_est.add_argument("--force", action="store_true", help="Hitung ulang termasuk bab yang sudah selesai")
    p_est.set_defaults(func=cmd_estimate)

    p_tr = sub.add_parser("translate", help="Terjemahkan bab/volume menggunakan AI LLM + Glosarium")
    p_tr.add_argument("--volume", help="Nomor/rentang volume, mis. 1 atau 1-2")
    p_tr.add_argument("--chapters", help="Nomor/rentang bab, mis. 1-5")
    p_tr.add_argument("--provider", choices=["gemini", "openai", "deepseek", "claude", "openai_compatible"])
    p_tr.add_argument("--model", help="Nama model override, mis. gemini-2.5-flash atau deepseek-chat")
    p_tr.add_argument("--source", choices=["korean", "faqwiki", "english_mtl"], default=None)
    p_tr.add_argument("--force", action="store_true", help="Terjemahkan ulang walau hasil sudah ada")
    p_tr.add_argument("--workers", type=int, default=1, help="Jumlah worker paralel (mis. 4 untuk terjemahan cepat per volume)")
    p_tr.add_argument("--build-epub", action="store_true", help="Otomatis buat EPUB setelah selesai (untuk --volume)")
    p_tr.set_defaults(func=cmd_translate)

    p_epub = sub.add_parser("epub", help="Bangun file .epub siap baca di Kindle")
    p_epub.add_argument("--volume", help="Nomor/rentang volume, mis. 1 atau 1-3")
    p_epub.add_argument("--chapters", help="Nomor/rentang bab kustom, mis. 1-10")
    p_epub.add_argument("--title", help="Judul buku kustom pada metadata EPUB")
    p_epub.add_argument("--output", help="Path file output .epub kustom")
    p_epub.add_argument("--cover", help="Path gambar cover kustom (.jpg/.png); default auto-generate")
    p_epub.add_argument("--source", choices=["korean", "faqwiki", "english_mtl"], default=None)
    p_epub.add_argument("--allow-partial", action="store_true", help="Tetap buat EPUB meski belum semua bab diterjemahkan")
    p_epub.set_defaults(func=cmd_epub)

    p_seas = sub.add_parser("seasons", help="Bangun 5 EPUB Omnibus (Season 1–5, 10 volume per buku) siap Kindle")
    p_seas.add_argument("--season", help="Nomor/rentang season, mis. 1 atau 1-5 (default: semua 1–5)")
    p_seas.add_argument("--output-dir", help="Folder output kustom (default: translated/epub_seasons)")
    p_seas.add_argument("--source", choices=["korean", "faqwiki", "english_mtl"], default=None)
    p_seas.add_argument("--allow-partial", action="store_true", help="Tetap buat EPUB meski ada bab yang belum diterjemahkan")
    p_seas.set_defaults(func=cmd_seasons)

    p_chk = sub.add_parser("check", help="Audit konsistensi glosarium pada bab hasil terjemahan")
    p_chk.add_argument("--volume", help="Nomor/rentang volume")
    p_chk.add_argument("--chapters", help="Nomor/rentang bab")
    p_chk.add_argument("--source", choices=["korean", "faqwiki", "english_mtl"], default=None)
    p_chk.set_defaults(func=cmd_check)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    sys.exit(main())
