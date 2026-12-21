"""Builds every app's logo and icons from brand/logo.png (the approved logo, 2026-12-21).

Run from the repository root: backend/.venv/Scripts/python brand/build_icons.py
- public/brand/diyneco-logo.png  the full logo (sign-in screens, link previews)
- public/brand/diyneco-icon.png  the mark alone, for headers and installed apps
- app/icon.png, app/apple-icon.png  browser tab and iOS home screen (Next.js file conventions)
"""

from pathlib import Path

from PIL import Image

NAVY = (6, 27, 70)  # the logo's own background
MARK = (150, 108, 874, 596)  # the D, bell and ribbon, without the wordmark
APPS = ("admin", "guest", "kitchen", "marketplace", "merchant", "room-service", "website")

root = Path(__file__).resolve().parent.parent
logo = Image.open(root / "brand" / "logo.png").convert("RGBA")
mark = logo.crop(MARK)
side = round(max(mark.size) * 1.16)
icon = Image.new("RGB", (side, side), NAVY)
icon.paste(mark, ((side - mark.width) // 2, (side - mark.height) // 2), mark)


def save(image: Image.Image, size: int, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    image.resize((size, size), Image.Resampling.LANCZOS).save(path, optimize=True)


save(icon, 1024, root / "brand" / "app-icon.png")
for app in APPS:
    folder = root / "apps" / app
    save(logo, 640, folder / "public" / "brand" / "diyneco-logo.png")
    save(icon, 512, folder / "public" / "brand" / "diyneco-icon.png")
    save(icon, 192, folder / "app" / "icon.png")
    save(icon, 180, folder / "app" / "apple-icon.png")
