"""Generate the integration's generic brand images (no Defined Networking artwork).

Run from the repository root: .venv/bin/python scripts/make_brand.py
"""

from pathlib import Path

from PIL import Image, ImageDraw

BRAND = Path("custom_components/defined_networking/brand")
TEAL = (0, 128, 128, 255)
WHITE = (255, 255, 255, 255)
SUPERSAMPLE = 4


def draw_mark(draw: ImageDraw.ImageDraw, cx: float, cy: float, size: float) -> None:
    """Draw three connected nodes on a teal circle, centred on (cx, cy)."""
    r = size / 2
    draw.ellipse((cx - r, cy - r, cx + r, cy + r), fill=TEAL)
    nodes = [
        (cx, cy - r * 0.48),
        (cx - r * 0.44, cy + r * 0.30),
        (cx + r * 0.44, cy + r * 0.30),
    ]
    line = max(1, round(size * 0.05))
    for i, start in enumerate(nodes):
        draw.line((start, nodes[(i + 1) % 3]), fill=WHITE, width=line)
    node_r = size * 0.11
    for x, y in nodes:
        draw.ellipse((x - node_r, y - node_r, x + node_r, y + node_r), fill=WHITE)


def render(width: int, height: int, path: Path, trim: bool = False) -> None:
    """Render the mark centred in a transparent width x height image.

    trim crops the image to the mark, as Home Assistant's brand rules ask of logos.
    """
    big = Image.new("RGBA", (width * SUPERSAMPLE, height * SUPERSAMPLE), (0, 0, 0, 0))
    size = min(big.size) * (1.0 if trim else 0.94)
    draw_mark(ImageDraw.Draw(big), big.width / 2, big.height / 2, size)
    image = big.resize((width, height), Image.Resampling.LANCZOS)
    if trim:
        # Ignore the faint resampling fringe when finding the edges of the mark.
        alpha = image.getchannel("A").point(lambda a: 255 if a > 8 else 0)
        image = image.crop(alpha.getbbox())
    image.save(path, optimize=True)


def main() -> None:
    """Write icon.png, icon@2x.png, logo.png and logo@2x.png."""
    BRAND.mkdir(parents=True, exist_ok=True)
    render(256, 256, BRAND / "icon.png")
    render(512, 512, BRAND / "icon@2x.png")
    # The logo is the bare mark, trimmed: no wordmark, no empty sides.
    render(256, 128, BRAND / "logo.png", trim=True)
    render(512, 256, BRAND / "logo@2x.png", trim=True)


if __name__ == "__main__":
    main()
