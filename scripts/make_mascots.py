#!/usr/bin/env python3
"""Build the web mascot assets from the IEEE Ege "Icarus" artwork (needs Pillow, dev only).

Usage:
    python scripts/make_mascots.py --group GROUP.webp --aess "AESS Logolu.png" --singles DIR

* ``--group``: the group picture (transparent background) -> ``group.webp``; with
  ``--aess`` the rightmost bird is replaced by the AESS mascot (family photo).
* ``--singles``: a folder with the individual mascot PNGs (transparent background).
  Only the files listed in ``SINGLES`` are used; each is trimmed and resized.

Outputs go to ``app/static/img/``. The large source files are not committed.
"""

from __future__ import annotations

import argparse
from pathlib import Path

from PIL import Image, ImageDraw

OUT = Path(__file__).resolve().parent.parent / "app" / "static" / "img"

# kaynak dosya adı -> web adı (arayüzdeki kullanım yeri)
SINGLES = {
    "WhatsApp Görsel 2025-09-23 saat 21.16.45_308bf527 - Düzenlendi.png": "icarus.webp",
    "wie not.png": "not.webp",  # etkinlik bilgileri
    "embs takım elbise.png": "konusmaci.webp",  # konuşmacılar
    "ea kalem.png": "kalem.webp",  # dilekçe / imza
    "cs gözlüklü.png": "gozetmen.webp",  # gözetmen
    "grafik.png": "grafik.webp",  # katılımcılar / CSV
    "wie soru işareti.png": "soru.webp",  # hata / yardım
    "cs party.png": "parti.webp",  # başarılı indirme
    "AESS uçak uçuran.png": "ucak.webp",  # hazırlanıyor
    "tt baybay.png": "baybay.webp",  # çıkış
}


def save(img: Image.Image, name: str, size: int) -> None:
    img = img.convert("RGBA")
    img = img.crop(img.getbbox())
    img.thumbnail((size, size), Image.LANCZOS)
    img.save(OUT / name, "WEBP", quality=85, method=6)


def with_aess(group: Image.Image, aess: Image.Image) -> Image.Image:
    """Aile fotoğrafı: en sağdaki turkuaz kuşun yerine AESS maskotu."""
    mask = Image.new("L", group.size, 255)
    ImageDraw.Draw(mask).rectangle((1052, 0, group.width, group.height), fill=0)
    group.putalpha(Image.composite(group.getchannel("A"), Image.new("L", group.size, 0), mask))
    aess = aess.crop(aess.getbbox())
    h = 215
    aess = aess.resize((round(aess.width * h / aess.height), h), Image.LANCZOS)
    x, y = 1004, 728 - h  # ayaklar diğerleriyle aynı hizada; kanat kesiği örter
    canvas = Image.new("RGBA", (max(group.width, x + aess.width + 4), group.height))
    canvas.alpha_composite(group)
    canvas.alpha_composite(aess, (x, y))
    return canvas


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--group", type=Path)
    ap.add_argument("--aess", type=Path, help="AESS maskotu (aile fotoğrafının sağ ucu)")
    ap.add_argument("--singles", type=Path)
    args = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)

    if args.group:
        im = Image.open(args.group).convert("RGBA")
        if args.aess:
            im = with_aess(im, Image.open(args.aess).convert("RGBA"))
        save(im, "group.webp", 900)

    if args.singles:
        found = {p.name.split("_", 1)[-1] if p.name.startswith("z") and "_" in p.name[:4]
                 else p.name: p for p in args.singles.iterdir()}
        for src, dst in SINGLES.items():
            if src not in found:
                print(f"bulunamadı: {src}")
                continue
            save(Image.open(found[src]), dst, 240)


if __name__ == "__main__":
    main()
