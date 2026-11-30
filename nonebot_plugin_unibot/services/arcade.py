"""Shared Native Arcade styling for UniBot's image renderers."""
from PIL import Image, ImageDraw, ImageOps

from .image_components import cover, rounded, ui

MARGIN = 20
INK = "#253447"
GOLD = "#ffce59"
FRAME = "#202f42"


def panel(canvas, box, radius, color, outline=None):
    x, y, right, bottom = map(int, box)
    if canvas.mode != "RGB" or right - x < 96 or bottom - y < 30:
        rounded(canvas, box, min(radius, 3), color, outline)
        return
    bevel = min(9, (bottom - y) // 5)
    draw = ImageDraw.Draw(canvas)
    draw.polygon(((x + bevel, y), (right, y), (right, bottom - bevel),
                  (right - bevel, bottom), (x, bottom), (x, y + bevel)),
                 fill=color, outline=outline or color)
    if outline:
        draw.line((x + bevel, y + 1, right - 2, y + 1), fill=INK, width=2)
        draw.polygon(((x, y + bevel), (x + bevel, y), (x + bevel + 20, y),
                      (x, y + bevel + 20)), fill="#e4bb60")


def header(canvas, height):
    foil = ui("arcade", "header")
    if foil is not None:
        surface = ImageOps.fit(foil.convert("RGB"), (canvas.width, height),
                               method=Image.Resampling.BICUBIC)
        canvas.paste(surface, (0, 0))
    else:
        ImageDraw.Draw(canvas).rectangle((0, 0, canvas.width, height - 1), fill="#fff7dc")
    draw = ImageDraw.Draw(canvas)
    draw.rectangle((0, height - 5, canvas.width, height - 1), fill=INK)
    draw.polygon(((0, height - 8), (canvas.width // 3, height - 8),
                  (canvas.width // 3 - 9, height - 1), (0, height - 1)), fill=GOLD)


def jacket_frame(jacket, difficulty, side):
    frame = ui("arcade", f"jacket-{difficulty}")
    if frame is None:
        return cover(jacket, side)
    frame = frame.copy()
    frame.paste(cover(jacket, 316), (24, 24))
    return frame.resize((side, side), Image.Resampling.LANCZOS).convert("RGB")


def border(canvas):
    out = ImageOps.expand(canvas, border=MARGIN, fill=FRAME)
    tile = ui("arcade", "pattern")
    if tile is not None:
        tile = tile.convert("RGB")
        rail = tile.crop((0, 0, tile.width, MARGIN))
        for x in range(0, out.width, tile.width):
            out.paste(rail, (x, 0))
            out.paste(rail, (x, out.height - MARGIN))
        for y in range(MARGIN, out.height - MARGIN, tile.height):
            height = min(tile.height, out.height - MARGIN - y)
            out.paste(tile.crop((0, 0, MARGIN, height)), (0, y))
            out.paste(tile.crop((0, 0, MARGIN, height)), (out.width - MARGIN, y))
    ImageDraw.Draw(out).line((MARGIN, MARGIN - 2, out.width - MARGIN, MARGIN - 2), fill=GOLD, width=3)
    return out
