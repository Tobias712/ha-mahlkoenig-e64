"""Minimal black/white icons: upper part of an E64-style grinder.

Hopper, lid and housing with display. Usage:
    python tools/draw_icons.py preview out.png
    python tools/draw_icons.py write a custom_components/mahlkoenig_e64_local/brand
"""

import sys

from PIL import Image, ImageDraw

SS = 4  # supersampling factor
BASE = 512


def s(v):
    return round(v * SS)


def poly(d, pts, **kw):
    d.polygon([(s(x), s(y)) for x, y in pts], **kw)


def rrect(d, box, r, **kw):
    x0, y0, x1, y1 = box
    d.rounded_rectangle([s(x0), s(y0), s(x1), s(y1)], radius=s(r), **kw)


def bezier(p0, c, p1, n=40):
    return [
        (
            (1 - t) ** 2 * p0[0] + 2 * (1 - t) * t * c[0] + t**2 * p1[0],
            (1 - t) ** 2 * p0[1] + 2 * (1 - t) * t * c[1] + t**2 * p1[1],
        )
        for t in (i / n for i in range(n + 1))
    ]


def hopper(top_y, bottom_y, top_half, bottom_half, bulge, cx=256):
    """Hopper with slightly rounded (outward-bulging) sides."""
    mid_y = (top_y + bottom_y) / 2
    left = bezier(
        (cx - top_half, top_y),
        (cx - (top_half + bottom_half) / 2 - bulge, mid_y + 20),
        (cx - bottom_half, bottom_y),
    )
    right = bezier(
        (cx + bottom_half, bottom_y),
        (cx + (top_half + bottom_half) / 2 + bulge, mid_y + 20),
        (cx + top_half, top_y),
    )
    return left + right


def buttons(d, colour):
    """Three round buttons as on the E64.

    Two at the left edge of the display, one centred at the right edge.
    """
    for cx, cy in ((170, 336), (170, 380), (342, 358)):
        d.ellipse([s(cx - 12), s(cy - 12), s(cx + 12), s(cy + 12)], fill=colour)


def body_top(d, ink, bg):
    # housing: rounded top corners, flat cut at the bottom (only the upper part is shown)
    rrect(d, (118, 286, 394, 640), 46, fill=ink)  # runs off the bottom edge
    # display window
    rrect(d, (196, 314, 316, 402), 14, fill=bg)
    buttons(d, bg)


def variant_a(d, ink, bg):
    """Solid silhouette with thin gaps between the parts."""
    rrect(d, (128, 38, 384, 70), 14, fill=ink)  # lid
    poly(d, hopper(80, 246, 118, 60, 16), fill=ink)  # hopper
    d.rectangle([s(204), s(254), s(308), s(278)], fill=ink)  # collar
    body_top(d, ink, bg)
    # bean-level highlight in the hopper
    poly(d, [(160, 134), (352, 134), (348, 150), (164, 150)], fill=bg)


def variant_b(d, ink, bg):
    """Line art with a solid display."""
    w = 20
    rrect(d, (128, 38, 384, 70), 14, outline=ink, width=s(w) // 1)
    poly(d, hopper(80, 246, 118, 60, 16), fill=ink)
    poly(d, hopper(100, 226, 96, 44, 14), fill=bg)
    d.rectangle([s(204), s(254), s(308), s(278)], fill=ink)
    rrect(d, (118, 286, 394, 640), 46, outline=ink, width=s(w))  # runs off the bottom edge
    rrect(d, (196, 314, 316, 402), 14, fill=ink)
    buttons(d, ink)


def variant_c(d, ink, bg):
    """Outlined hopper with beans, solid lid and housing."""
    rrect(d, (128, 38, 384, 70), 14, fill=ink)
    poly(d, hopper(80, 246, 118, 60, 16), fill=ink)
    poly(d, hopper(100, 226, 96, 44, 14), fill=bg)
    for cx, cy in ((226, 190), (286, 190), (256, 160), (210, 150), (302, 150)):
        d.ellipse([s(cx - 20), s(cy - 13), s(cx + 20), s(cy + 13)], fill=ink)
    d.rectangle([s(204), s(254), s(308), s(278)], fill=ink)
    body_top(d, ink, bg)


VARIANTS = {"a": variant_a, "b": variant_b, "c": variant_c}


def render(name, ink, size):
    """Draw on a white or black work canvas, then turn the background transparent."""
    bg = (255, 255, 255) if ink == (0, 0, 0) else (0, 0, 0)
    img = Image.new("RGB", (s(BASE), s(BASE)), bg)
    VARIANTS[name](ImageDraw.Draw(img), ink, bg)
    img = img.resize((size, size), Image.LANCZOS)
    # alpha = distance from background, colour = ink
    lum = img.convert("L")
    alpha = lum.point(lambda v: 255 - v) if ink == (0, 0, 0) else lum
    out = Image.new("RGBA", (size, size), (*ink, 0))
    out.putalpha(alpha)
    return out


if __name__ == "__main__":
    mode = sys.argv[1]
    if mode == "preview":
        sheet = Image.new("RGBA", (3 * 280, 2 * 280), (255, 255, 255, 255))
        dark = Image.new("RGBA", (3 * 280, 280), (28, 28, 30, 255))
        sheet.alpha_composite(dark, (0, 280))
        for i, name in enumerate("abc"):
            sheet.alpha_composite(render(name, (0, 0, 0), 256), (i * 280 + 12, 12))
            sheet.alpha_composite(render(name, (255, 255, 255), 256), (i * 280 + 12, 292))
        sheet.save(sys.argv[2])
    else:  # write the four brand files for one variant
        name, folder = sys.argv[2], sys.argv[3]
        for size, suffix in ((256, ""), (512, "@2x")):
            render(name, (0, 0, 0), size).save(f"{folder}/icon{suffix}.png")
            render(name, (255, 255, 255), size).save(f"{folder}/dark_icon{suffix}.png")
