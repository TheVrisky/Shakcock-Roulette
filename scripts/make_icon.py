"""Generate assets/icon.ico — retro crosshair/target on dark background."""
import os

from PIL import Image, ImageDraw

SIZE = 256
img = Image.new("RGBA", (SIZE, SIZE), (10, 12, 14, 255))
d = ImageDraw.Draw(img)
cx = cy = SIZE // 2

# subtle vignette rings
for r, alpha in ((120, 28), (100, 22), (80, 16)):
    d.ellipse([cx - r, cy - r, cx + r, cy + r], outline=(51, 255, 102, alpha))

# outer + inner rings of the crosshair target
d.ellipse([cx - 96, cy - 96, cx + 96, cy + 96],
          outline=(51, 255, 102, 255), width=10)
d.ellipse([cx - 52, cy - 52, cx + 52, cy + 52],
          outline=(255, 179, 71, 255), width=8)

# center dot (the "bullet hole")
d.ellipse([cx - 18, cy - 18, cx + 18, cy + 18], fill=(255, 68, 85, 255))

# crosshair ticks
for (x1, y1, x2, y2) in (
    (cx, 16, cx, 76), (cx, SIZE - 76, cx, SIZE - 16),
    (16, cy, 76, cy), (SIZE - 76, cy, SIZE - 16, cy),
):
    d.line([x1, y1, x2, y2], fill=(215, 221, 227, 255), width=10)

os.makedirs(os.path.join(os.path.dirname(__file__), "..", "assets"),
            exist_ok=True)
out = os.path.join(os.path.dirname(__file__), "..", "assets", "icon.ico")
img.save(out, sizes=[(256, 256), (128, 128), (64, 64), (48, 48),
                     (32, 32), (16, 16)])
img.save(os.path.join(os.path.dirname(__file__), "..", "assets", "icon.png"))
print("icon written:", os.path.abspath(out))
