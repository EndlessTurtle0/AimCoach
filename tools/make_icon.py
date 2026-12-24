"""Draw the game icon (assets/icon.ico). Run automatically by BUILD_EXE.bat."""
import os

from PIL import Image, ImageDraw

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def draw(size):
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    r = size // 5
    d.rounded_rectangle([0, 0, size - 1, size - 1], radius=r, fill=(12, 20, 33, 255), outline=(25, 198, 230, 255),
                        width=max(1, size // 32))
    c = size / 2
    cyan = (25, 198, 230, 255)
    ring = size * 0.30
    d.ellipse([c - ring, c - ring, c + ring, c + ring], outline=cyan, width=max(2, size // 20))
    gap, ln, th = size * 0.10, size * 0.16, max(2, size // 22)
    for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
        x0, y0 = c + dx * gap, c + dy * gap
        x1, y1 = c + dx * (gap + ln + ring * 0.9), c + dy * (gap + ln + ring * 0.9)
        d.line([x0, y0, x1, y1], fill=cyan, width=th)
    dot = size * 0.045
    d.ellipse([c - dot, c - dot, c + dot, c + dot], fill=(255, 138, 61, 255))
    return img


def main():
    os.makedirs(os.path.join(ROOT, "assets"), exist_ok=True)
    big = draw(256)
    big.save(os.path.join(ROOT, "assets", "icon.ico"), sizes=[(16, 16), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
    big.save(os.path.join(ROOT, "assets", "icon.png"))
    print("wrote assets/icon.ico")


if __name__ == "__main__":
    main()
