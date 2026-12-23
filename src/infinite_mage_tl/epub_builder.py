"""Kindle-optimized EPUB 3 + NCX builder with automatic cover generation."""

from __future__ import annotations

import html
import io
import uuid
import zipfile
from datetime import datetime, timezone
from pathlib import Path

from .config import EPUB_OUT_DIR
from .translator import TranslatedChapter

try:
    from PIL import Image, ImageDraw, ImageFont
except ImportError:  # pragma: no cover
    Image = None  # type: ignore[assignment]
    ImageDraw = None  # type: ignore[assignment]
    ImageFont = None  # type: ignore[assignment]


KINDLE_CSS = """@charset "UTF-8";

/* Biarkan font & warna dasar mengikuti pengaturan Kindle (Bookerly, Dark Mode, ukuran huruf) */
body {
  line-height: 1.55;
  margin: 0;
  padding: 0;
}

h1, h2, h3 {
  font-weight: bold;
  line-height: 1.25;
  page-break-after: avoid;
  break-after: avoid;
}

.chapter-header {
  text-align: center;
  margin: 1.8em 0 2.0em 0;
  padding-bottom: 0.8em;
  border-bottom: 1px solid #999999;
}

.chapter-label {
  font-size: 0.85em;
  letter-spacing: 0.16em;
  text-transform: uppercase;
  margin: 0 0 0.35em 0;
  text-indent: 0;
}

.chapter-title {
  font-size: 1.45em;
  margin: 0;
  text-indent: 0;
}

p {
  margin: 0 0 0.55em 0;
  text-indent: 1.4em;
  text-align: justify;
  widows: 2;
  orphans: 2;
}

p.first-para,
p.dialogue {
  text-indent: 0;
}

p.scene-break {
  text-indent: 0;
  text-align: center;
  margin: 1.3em 0;
  letter-spacing: 0.35em;
  font-size: 0.95em;
}

.titlepage {
  text-align: center;
  margin-top: 22%;
}

.titlepage .series {
  font-size: 0.95em;
  letter-spacing: 0.2em;
  text-transform: uppercase;
  margin-bottom: 0.8em;
  text-indent: 0;
}

.titlepage h1 {
  font-size: 2.0em;
  margin: 0.2em 0 0.5em 0;
}

.titlepage .subtitle {
  font-size: 1.15em;
  margin: 0.4em 0 1.8em 0;
  text-indent: 0;
}

.titlepage .author {
  font-size: 1.05em;
  margin: 0.5em 0;
  text-indent: 0;
}

.titlepage .edition {
  font-size: 0.85em;
  margin-top: 3em;
  text-indent: 0;
}

nav#toc ol {
  list-style-type: none;
  padding-left: 0;
  margin: 1em 0;
}

nav#toc li {
  margin: 0.45em 0;
}

nav#toc a {
  text-decoration: none;
}

.cover-page {
  text-align: center;
  margin: 0;
  padding: 0;
}

.cover-page img {
  max-width: 100%;
  max-height: 100%;
}
"""


def _load_font(size: int, bold: bool = False):
    if ImageFont is None:
        return None
    candidates = (
        [
            "C:/Windows/Fonts/georgiab.ttf",
            "C:/Windows/Fonts/timesbd.ttf",
            "C:/Windows/Fonts/arialbd.ttf",
        ]
        if bold
        else [
            "C:/Windows/Fonts/georgia.ttf",
            "C:/Windows/Fonts/times.ttf",
            "C:/Windows/Fonts/arial.ttf",
        ]
    )
    for path in candidates:
        if Path(path).exists():
            try:
                return ImageFont.truetype(path, size=size)
            except OSError:
                continue
    return ImageFont.load_default()


def generate_cover_jpeg(title: str, subtitle: str, author: str = "Kim Chi-woo") -> bytes | None:
    """Generate a crisp 1600x2560 Kindle cover JPEG (standard 1:1.6 Kindle cover ratio)."""
    if Image is None or ImageDraw is None:
        return None

    w, h = 1600, 2560
    img = Image.new("RGB", (w, h), (13, 18, 36))
    draw = ImageDraw.Draw(img)

    # Vertical deep night-sky gradient
    for y in range(h):
        t = y / h
        r = int(12 + 18 * (1 - abs(t - 0.45)))
        g = int(18 + 26 * (1 - abs(t - 0.45)))
        b = int(38 + 54 * (1 - abs(t - 0.45)))
        draw.line([(0, y), (w, y)], fill=(r, g, b))

    # Decorative geometric magic circles in center-top
    cx, cy = w // 2, 1080
    gold_dim = (128, 104, 54)
    gold = (224, 188, 108)
    gold_bright = (247, 224, 158)
    for radius, width, color in [
        (420, 3, gold_dim),
        (385, 2, gold),
        (295, 2, gold_dim),
        (190, 3, gold),
        (85, 2, gold_bright),
    ]:
        draw.ellipse([cx - radius, cy - radius, cx + radius, cy + radius], outline=color, width=width)

    # Subtle radiant lines (Spirit Zone motif)
    draw.line([(cx - 460, cy), (cx + 460, cy)], fill=gold_dim, width=2)
    draw.line([(cx, cy - 460), (cx, cy + 460)], fill=gold_dim, width=2)
    draw.polygon([(cx, cy - 385), (cx + 333, cy + 192), (cx - 333, cy + 192)], outline=gold_dim)
    draw.polygon([(cx, cy + 385), (cx + 333, cy - 192), (cx - 333, cy - 192)], outline=gold_dim)

    # Elegant double border frame
    draw.rectangle([72, 72, w - 72, h - 72], outline=gold, width=4)
    draw.rectangle([96, 96, w - 96, h - 96], outline=gold_dim, width=2)

    font_tag = _load_font(44, bold=False)
    font_title = _load_font(128, bold=True)
    font_sub = _load_font(62, bold=True)
    font_author = _load_font(54, bold=False)
    font_footer = _load_font(38, bold=False)

    def draw_centered(y_pos: int, text: str, font, fill) -> None:
        bbox = draw.textbbox((0, 0), text, font=font)
        tw = bbox[2] - bbox[0]
        draw.text(((w - tw) / 2, y_pos), text, font=font, fill=fill)

    draw_centered(210, "EDISI BAHASA INDONESIA", font_tag, gold)
    draw_centered(310, title.upper(), font_title, gold_bright)
    draw.line([(360, 490), (w - 360, 490)], fill=gold, width=3)

    draw_centered(1650, subtitle, font_sub, (242, 240, 232))
    draw.line([(540, 1775), (w - 540, 1775)], fill=gold_dim, width=2)
    draw_centered(1830, f"Karya {author}", font_author, gold)
    draw_centered(2290, "INFINITE MAGE  •  KINDLE EDITION", font_footer, gold_dim)

    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=92, optimize=True)
    return buf.getvalue()


def _escape(text: str) -> str:
    return html.escape(text, quote=True)


def _format_chapter_xhtml(ch: TranslatedChapter) -> str:
    body_parts: list[str] = [
        '<div class="chapter-header">',
        f'  <p class="chapter-label">Bab {ch.chapter}</p>',
        f'  <h1 class="chapter-title">{_escape(ch.title_id)}</h1>',
        "</div>",
    ]

    is_first = True
    for raw_p in ch.paragraphs:
        p = raw_p.strip()
        if not p:
            continue
        if p in ("***", "---", "* * *", "✦ ✦ ✦"):
            body_parts.append('<p class="scene-break">✦ ✦ ✦</p>')
            is_first = True
            continue

        classes: list[str] = []
        if is_first:
            classes.append("first-para")
            is_first = False
        elif p.startswith(('"', "“", "‘", "'", "—", "-")):
            classes.append("dialogue")

        cls_attr = f' class="{" ".join(classes)}"' if classes else ""
        body_parts.append(f"<p{cls_attr}>{_escape(p)}</p>")

    body_html = "\n".join(body_parts)
    return f"""<?xml version="1.0" encoding="utf-8"?>
<!DOCTYPE html>
<html xmlns="http://www.w3.org/1999/xhtml" xml:lang="id" lang="id">
<head>
  <meta charset="utf-8"/>
  <title>Bab {ch.chapter}: {_escape(ch.title_id)}</title>
  <link rel="stylesheet" type="text/css" href="styles.css"/>
</head>
<body>
{body_html}
</body>
</html>
"""


def _build_titlepage_xhtml(book_title: str, subtitle: str, author: str, chapter_range: str) -> str:
    return f"""<?xml version="1.0" encoding="utf-8"?>
<!DOCTYPE html>
<html xmlns="http://www.w3.org/1999/xhtml" xml:lang="id" lang="id">
<head>
  <meta charset="utf-8"/>
  <title>{_escape(book_title)}</title>
  <link rel="stylesheet" type="text/css" href="styles.css"/>
</head>
<body>
  <div class="titlepage">
    <p class="series">Infinite Mage</p>
    <h1>{_escape(book_title)}</h1>
    <p class="subtitle">{_escape(subtitle)}</p>
    <p class="author">Karya {_escape(author)}</p>
    <p class="edition">Terjemahan Bahasa Indonesia • {_escape(chapter_range)}<br/>Dioptimalkan untuk Kindle</p>
  </div>
</body>
</html>
"""


def _build_cover_xhtml(book_title: str) -> str:
    return f"""<?xml version="1.0" encoding="utf-8"?>
<!DOCTYPE html>
<html xmlns="http://www.w3.org/1999/xhtml" xml:lang="id" lang="id">
<head>
  <meta charset="utf-8"/>
  <title>Sampul — {_escape(book_title)}</title>
  <link rel="stylesheet" type="text/css" href="styles.css"/>
</head>
<body class="cover-page">
  <div class="cover-page">
    <img src="cover.jpg" alt="Sampul {_escape(book_title)}"/>
  </div>
</body>
</html>
"""


def _build_nav_xhtml(book_title: str, chapters: list[TranslatedChapter]) -> str:
    items = "\n".join(
        f'      <li><a href="ch_{ch.chapter:04d}.xhtml">Bab {ch.chapter}: {_escape(ch.title_id)}</a></li>'
        for ch in chapters
    )
    return f"""<?xml version="1.0" encoding="utf-8"?>
<!DOCTYPE html>
<html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops" xml:lang="id" lang="id">
<head>
  <meta charset="utf-8"/>
  <title>Daftar Isi — {_escape(book_title)}</title>
  <link rel="stylesheet" type="text/css" href="styles.css"/>
</head>
<body>
  <nav epub:type="toc" id="toc">
    <h1>Daftar Isi</h1>
    <ol>
{items}
    </ol>
  </nav>
</body>
</html>
"""


def _build_ncx(book_id: str, book_title: str, chapters: list[TranslatedChapter]) -> str:
    nav_points: list[str] = []
    for idx, ch in enumerate(chapters, start=1):
        nav_points.append(
            f"""    <navPoint id="navPoint-{idx}" playOrder="{idx}">
      <navLabel><text>Bab {ch.chapter}: {_escape(ch.title_id)}</text></navLabel>
      <content src="ch_{ch.chapter:04d}.xhtml"/>
    </navPoint>"""
        )
    nav_xml = "\n".join(nav_points)
    return f"""<?xml version="1.0" encoding="utf-8"?>
<ncx xmlns="http://www.daisy.org/z3986/2005/ncx/" version="2005-1">
  <head>
    <meta name="dtb:uid" content="{_escape(book_id)}"/>
    <meta name="dtb:depth" content="1"/>
    <meta name="dtb:totalPageCount" content="0"/>
    <meta name="dtb:maxPageNumber" content="0"/>
  </head>
  <docTitle><text>{_escape(book_title)}</text></docTitle>
  <navMap>
{nav_xml}
  </navMap>
</ncx>
"""


def _build_content_opf(
    book_id: str,
    book_title: str,
    author: str,
    chapters: list[TranslatedChapter],
    has_cover: bool,
) -> str:
    modified = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    manifest_items = [
        '    <item id="ncx" href="toc.ncx" media-type="application/x-dtbncx+xml"/>',
        '    <item id="nav" href="nav.xhtml" media-type="application/xhtml+xml" properties="nav"/>',
        '    <item id="css" href="styles.css" media-type="text/css"/>',
        '    <item id="titlepage" href="titlepage.xhtml" media-type="application/xhtml+xml"/>',
    ]
    spine_items = [
        '    <itemref idref="titlepage"/>',
        '    <itemref idref="nav"/>',
    ]
    guide_items = []
    cover_meta = ""

    if has_cover:
        cover_meta = '\n    <meta name="cover" content="cover-image"/>'
        manifest_items.insert(
            0,
            '    <item id="cover-image" href="cover.jpg" media-type="image/jpeg" properties="cover-image"/>',
        )
        manifest_items.insert(
            1,
            '    <item id="cover" href="cover.xhtml" media-type="application/xhtml+xml"/>',
        )
        spine_items.insert(0, '    <itemref idref="cover" linear="no"/>')
        guide_items.append('    <reference type="cover" title="Sampul" href="cover.xhtml"/>')

    for ch in chapters:
        cid = f"ch_{ch.chapter:04d}"
        manifest_items.append(
            f'    <item id="{cid}" href="{cid}.xhtml" media-type="application/xhtml+xml"/>'
        )
        spine_items.append(f'    <itemref idref="{cid}"/>')

    first_ch = f"ch_{chapters[0].chapter:04d}.xhtml"
    guide_items.append('    <reference type="toc" title="Daftar Isi" href="nav.xhtml"/>')
    guide_items.append(f'    <reference type="text" title="Mulai Membaca" href="{first_ch}"/>')

    return f"""<?xml version="1.0" encoding="utf-8"?>
<package xmlns="http://www.idpf.org/2007/opf" version="3.0" unique-identifier="bookid" xml:lang="id">
  <metadata xmlns:dc="http://purl.org/dc/elements/1.1/">
    <dc:identifier id="bookid">{_escape(book_id)}</dc:identifier>
    <dc:title>{_escape(book_title)}</dc:title>
    <dc:creator>{_escape(author)}</dc:creator>
    <dc:language>id</dc:language>
    <dc:publisher>Infinite Mage ID Project</dc:publisher>
    <meta property="dcterms:modified">{modified}</meta>{cover_meta}
  </metadata>
  <manifest>
{chr(10).join(manifest_items)}
  </manifest>
  <spine toc="ncx">
{chr(10).join(spine_items)}
  </spine>
  <guide>
{chr(10).join(guide_items)}
  </guide>
</package>
"""


CONTAINER_XML = """<?xml version="1.0" encoding="UTF-8"?>
<container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">
  <rootfiles>
    <rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/>
  </rootfiles>
</container>
"""


def build_kindle_epub(
    chapters: list[TranslatedChapter],
    output_path: Path,
    book_title: str,
    subtitle: str,
    author: str = "Kim Chi-woo",
    cover_path: Path | None = None,
) -> Path:
    """Create a strictly valid Kindle-ready EPUB3 + NCX file."""
    if not chapters:
        raise ValueError("Tidak ada bab untuk dijadikan EPUB.")

    chapters = sorted(chapters, key=lambda c: c.chapter)
    book_id = f"urn:uuid:{uuid.uuid5(uuid.NAMESPACE_DNS, f'infinite-mage-id-{book_title}-{chapters[0].chapter}-{chapters[-1].chapter}')}"
    chapter_range = (
        f"Bab {chapters[0].chapter}"
        if len(chapters) == 1
        else f"Bab {chapters[0].chapter}–{chapters[-1].chapter}"
    )

    cover_bytes: bytes | None = None
    if cover_path and cover_path.exists():
        cover_bytes = cover_path.read_bytes()
    else:
        cover_bytes = generate_cover_jpeg("Infinite Mage", subtitle, author=author)
    has_cover = cover_bytes is not None

    output_path.parent.mkdir(parents=True, exist_ok=True)

    with zipfile.ZipFile(output_path, "w") as zf:
        # EPUB spec requirement: mimetype MUST be first and stored uncompressed
        zf.writestr("mimetype", "application/epub+zip", compress_type=zipfile.ZIP_STORED)
        zf.writestr("META-INF/container.xml", CONTAINER_XML, compress_type=zipfile.ZIP_DEFLATED)
        zf.writestr("OEBPS/styles.css", KINDLE_CSS, compress_type=zipfile.ZIP_DEFLATED)
        zf.writestr(
            "OEBPS/content.opf",
            _build_content_opf(book_id, book_title, author, chapters, has_cover=has_cover),
            compress_type=zipfile.ZIP_DEFLATED,
        )
        zf.writestr(
            "OEBPS/toc.ncx",
            _build_ncx(book_id, book_title, chapters),
            compress_type=zipfile.ZIP_DEFLATED,
        )
        zf.writestr(
            "OEBPS/nav.xhtml",
            _build_nav_xhtml(book_title, chapters),
            compress_type=zipfile.ZIP_DEFLATED,
        )
        zf.writestr(
            "OEBPS/titlepage.xhtml",
            _build_titlepage_xhtml(book_title, subtitle, author, chapter_range),
            compress_type=zipfile.ZIP_DEFLATED,
        )
        if has_cover and cover_bytes is not None:
            zf.writestr("OEBPS/cover.jpg", cover_bytes, compress_type=zipfile.ZIP_STORED)
            zf.writestr("OEBPS/cover.xhtml", _build_cover_xhtml(book_title), compress_type=zipfile.ZIP_DEFLATED)

        for ch in chapters:
            zf.writestr(
                f"OEBPS/ch_{ch.chapter:04d}.xhtml",
                _format_chapter_xhtml(ch),
                compress_type=zipfile.ZIP_DEFLATED,
            )

    return output_path


def default_volume_epub_path(volume_num: int, out_dir: Path | None = None) -> Path:
    base = out_dir or EPUB_OUT_DIR
    return base / f"Infinite_Mage_Vol_{volume_num:02d}_ID.epub"
