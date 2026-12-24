"""Render the PNG assets the email uses (header banner + type icons), in the site's own fonts,
so the brand looks the same even in Gmail, which strips web fonts.

    uv run python scripts/email_assets.py --fonts DIR --out ../site/public/email
DIR must hold the Google Fonts (OFL) variable TTFs for Bricolage Grotesque and Atkinson Hyperlegible Next.
"""

from __future__ import annotations

import argparse
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont
from svg.path import parse_path

TYPES = {
    "consultation": ("#2257D6", "#FFFFFF", "M4 5h16v11H9.5L5 20v-4H4z M8 9h8 M8 12.5h5"),
    "planning": ("#17805A", "#FFFFFF", "M5 20V9.5L12 4l7 5.5V20 M9.5 20v-6h5v6 M2.5 20h19"),
    "roadworks": ("#F5B83D", "#3D2600", "M10.3 4h3.4L18.5 19h-13z M8.6 10h6.8 M7 14.5h10 M3 19.5h18"),
    "policing": ("#3B3A8F", "#FFFFFF", "M12 3l8 3v6c0 5-3.5 7.8-8 9.3C7.5 19.8 4 17 4 12V6z M8.8 12l2.3 2.3L15.3 10"),
    "council_meeting": ("#7446DB", "#FFFFFF", "M3 9l9-5.5L21 9z M5.5 9v8 M10 9v8 M14 9v8 M18.5 9v8 M3 20h18"),
    "event": ("#C94A2A", "#FFFFFF", "M4 6h16v14H4z M4 10.5h16 M8 3v4 M16 3v4 M9 15.2h6"),
    "funding": ("#0E7C85", "#FFFFFF", "M16.8 7.8A4 4 0 0 0 9.2 9v5.5c0 2.2-1 3.9-2.7 4.5H17.3 M6.5 13H14"),
}
SS = 4  # supersampling


def stroke_path(
    draw: ImageDraw.ImageDraw, d: str, scale: float, ox: float, oy: float, width: float, colour: str
) -> None:
    path = parse_path(d)
    polylines: list[list[tuple[float, float]]] = []
    cur: list[tuple[float, float]] = []
    last = None
    for seg in path:
        if type(seg).__name__ == "Move":
            if len(cur) > 1:
                polylines.append(cur)
            cur, last = [], None
            continue
        n = 1 if type(seg).__name__ in ("Line", "Close") else 24
        for k in range(n + 1):
            p = seg.point(k / n)
            pt = (ox + p.real * scale, oy + p.imag * scale)
            if last is None or pt != last:
                cur.append(pt)
                last = pt
    if len(cur) > 1:
        polylines.append(cur)
    r = width / 2
    for pl in polylines:
        draw.line(pl, fill=colour, width=round(width), joint="curve")
        for x, y in (pl[0], pl[-1]):
            draw.ellipse((x - r, y - r, x + r, y + r), fill=colour)


def icon(kind: str, px: int = 84) -> Image.Image:
    bg, fg, d = TYPES[kind]
    big = px * SS
    im = Image.new("RGBA", (big, big), (0, 0, 0, 0))
    dr = ImageDraw.Draw(im)
    dr.rounded_rectangle((0, 0, big - 1, big - 1), radius=round(big * 0.32), fill=bg)
    g = big * 0.54
    stroke_path(dr, d, g / 24, (big - g) / 2, (big - g) / 2, 2 * g / 24, fg)
    return im.resize((px, px), Image.Resampling.LANCZOS)


def logo(px: int) -> Image.Image:
    big = px * SS
    im = Image.new("RGBA", (big, big), (0, 0, 0, 0))
    dr = ImageDraw.Draw(im)
    s = big / 40
    blob = "M21 1.5c8 .3 16 5 17.3 13.2 1.2 7.6-1.6 12.4-5.6 17.5-4.2 5.3-11.2 7.6-18 5.8C7.6 36.1 1.9 30 1.5 21.8 1.1 13.9 5 8.6 10.3 5 13.6 2.7 17 1.3 21 1.5z"
    pts = [(p.real * s, p.imag * s) for seg in parse_path(blob) for p in (seg.point(t / 20) for t in range(21))]
    dr.polygon(pts, fill="#FFFFFF")
    stroke_path(dr, "M27.5 14.5a9.3 9.3 0 1 0 0 11", s, 0, 0, 4.4 * s, "#2257D6")
    r = 2.9 * s
    dr.ellipse((28.6 * s - r, 20 * s - r, 28.6 * s + r, 20 * s + r), fill="#F5B83D")
    return im.resize((px, px), Image.Resampling.LANCZOS)


def font(path: Path, size: int, weight: int, opsz: int | None = None) -> ImageFont.FreeTypeFont:
    f = ImageFont.truetype(str(path), size)
    axes = {a["name"].decode() if isinstance(a["name"], bytes) else a["name"]: a for a in f.get_variation_axes()}
    vals: list[float] = []
    for name, a in axes.items():
        n = name.lower()
        vals.append(
            float(weight)
            if "weight" in n
            else float(opsz or size)
            if "optical" in n
            else 100.0
            if "width" in n
            else float(a["default"] or 0)
        )
    f.set_variation_by_axes(vals)
    return f


def header(fonts: Path, w: int = 1280, h: int = 300) -> Image.Image:
    im = Image.new("RGB", (w, h), "#2257D6")
    glow = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    gd = ImageDraw.Draw(glow)
    for (x0, y0, x1, y1), c in [
        ((900, -120, 1240, 170), (126, 220, 178, 235)),
        ((1060, 110, 1380, 380), (249, 206, 112, 235)),
        ((780, 150, 1000, 360), (164, 140, 245, 200)),
        ((-160, 190, 260, 470), (90, 140, 240, 220)),
    ]:
        gd.ellipse((x0, y0, x1, y1), fill=c)
    glow = glow.filter(ImageFilter.GaussianBlur(34))
    im.paste(glow, (0, 0), glow)
    lg = logo(120)
    im.paste(lg, (64, (h - 120) // 2 - 8), lg)
    dr = ImageDraw.Draw(im)
    brico = next(fonts.glob("Bricolage*.ttf"))
    atk = next(fonts.glob("Atkinson*.ttf"))
    dr.text((212, 92), "Cervitas NI", font=font(brico, 76, 700, 72), fill="#FFFFFF")
    dr.text((216, 184), "What’s happening where you live", font=font(atk, 30, 500), fill="#DCE6FB")
    return im


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--fonts", required=True, type=Path)
    ap.add_argument("--out", default=Path("../site/public/email"), type=Path)
    a = ap.parse_args()
    a.out.mkdir(parents=True, exist_ok=True)
    header(a.fonts).save(a.out / "header.png", optimize=True)
    for k in TYPES:
        icon(k).save(a.out / f"icon-{k}.png", optimize=True)
    print("wrote", sorted(p.name for p in a.out.iterdir()))


if __name__ == "__main__":
    main()
