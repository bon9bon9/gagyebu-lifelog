# -*- coding: utf-8 -*-
"""데모용 사진 아틀라스를 그립니다 — 전부 코드로 그린 가상 일러스트.

실제 인스타그램 사진은 한 장도 쓰지 않습니다. 앱은 사진을 아틀라스(격자로 이어 붙인
그림 한 장)에 담고 칸 좌표만큼 잘라 보여 주므로, 여기서도 같은 방식으로 그립니다.

    python tools/make_sample_photos.py

docs/photos/atlas-t-00.jpg  (1920x1920, 240px 칸)  — 목록용 썸네일
docs/photos/atlas-f-00.jpg  (2430x2160, 405x720 칸) — 크게 볼 때
"""

import json
import os

from PIL import Image, ImageDraw, ImageFilter

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "docs", "photos")

IDS = ["demo-photo-1", "demo-photo-2", "demo-photo-3",
       "demo-photo-4", "demo-photo-5", "demo-photo-6"]

T_CELL, T_COLS = 240, 8
F_W, F_H, F_COLS = 405, 720, 6


def _vgrad(size, top, bottom):
    w, h = size
    img = Image.new("RGB", (1, h))
    for y in range(h):
        k = y / max(1, h - 1)
        img.putpixel((0, y), tuple(round(top[i] + (bottom[i] - top[i]) * k) for i in range(3)))
    return img.resize((w, h))


def _soft(img, radius=1.2):
    return img.filter(ImageFilter.GaussianBlur(radius))


def draw_books(w, h):
    """서점 — 책등이 꽂힌 선반."""
    img = _vgrad((w, h), (40, 44, 78), (24, 26, 46))
    d = ImageDraw.Draw(img)
    shelf_y = int(h * 0.62)
    d.rectangle([0, shelf_y, w, h], fill=(52, 38, 30))
    palette = [(196, 120, 84), (232, 197, 120), (140, 168, 196), (198, 132, 150),
               (150, 190, 160), (206, 150, 96)]
    x = int(w * 0.08)
    i = 0
    while x < w * 0.92:
        bw = int(w * (0.035 + 0.012 * (i % 3)))
        bh = int(h * (0.18 + 0.04 * ((i * 7) % 5) / 4))
        d.rectangle([x, shelf_y - bh, x + bw, shelf_y - 4], fill=palette[i % len(palette)])
        d.rectangle([x + bw // 4, shelf_y - bh + int(bh * 0.2),
                     x + bw - bw // 4, shelf_y - bh + int(bh * 0.24)],
                    fill=(255, 255, 255))
        x += bw + int(w * 0.012)
        i += 1
    # 위쪽 따뜻한 조명
    glow = Image.new("RGB", (w, h), (0, 0, 0))
    gd = ImageDraw.Draw(glow)
    gd.ellipse([w * 0.2, -h * 0.1, w * 0.8, h * 0.5], fill=(120, 90, 60))
    img = Image.blend(img, _soft(glow, 30), 0.35)
    return img


def draw_bakery(w, h):
    """베이커리 — 크루아상과 식빵."""
    img = _vgrad((w, h), (247, 233, 208), (226, 200, 164))
    d = ImageDraw.Draw(img)
    d.ellipse([w * 0.1, h * 0.16, w * 0.9, h * 0.19], fill=(226, 196, 156))  # 접시
    for cx, cy, s, col in ((0.36, 0.34, 0.20, (196, 132, 74)),
                           (0.62, 0.30, 0.16, (214, 156, 96)),
                           (0.50, 0.44, 0.13, (170, 112, 62))):
        d.ellipse([w * (cx - s), h * cy - h * s * 0.62,
                   w * (cx + s), h * cy + h * s * 0.62], fill=col)
        d.arc([w * (cx - s * 0.8), h * cy - h * s * 0.5,
               w * (cx + s * 0.8), h * cy + h * s * 0.5], 200, 340,
              fill=(246, 224, 196), width=max(2, w // 90))
    d.rectangle([0, h * 0.66, w, h], fill=(178, 140, 100))
    d.rectangle([0, h * 0.66, w, h * 0.675], fill=(206, 168, 126))
    return img


def draw_cafe(w, h):
    """카페 — 김이 오르는 잔."""
    img = _vgrad((w, h), (74, 56, 46), (36, 28, 24))
    d = ImageDraw.Draw(img)
    d.ellipse([w * 0.16, h * 0.60, w * 0.84, h * 0.72], fill=(96, 72, 58))  # 받침
    d.rounded_rectangle([w * 0.28, h * 0.34, w * 0.68, h * 0.62],
                        radius=int(w * 0.08), fill=(238, 226, 206))
    d.rounded_rectangle([w * 0.31, h * 0.36, w * 0.65, h * 0.40],
                        radius=int(w * 0.04), fill=(150, 106, 74))
    d.arc([w * 0.64, h * 0.40, w * 0.80, h * 0.54], -90, 90, fill=(238, 226, 206),
          width=max(3, w // 40))
    for i, sx in enumerate((0.36, 0.48, 0.60)):
        d.arc([w * sx, h * (0.16 + 0.03 * i), w * (sx + 0.08), h * (0.32 + 0.03 * i)],
              250, 470, fill=(214, 200, 184), width=max(2, w // 90))
    return img


def draw_travel(w, h):
    """여행 — 산과 해."""
    img = _vgrad((w, h), (120, 176, 214), (232, 206, 168))
    d = ImageDraw.Draw(img)
    d.ellipse([w * 0.58, h * 0.14, w * 0.82, h * 0.38], fill=(250, 232, 186))
    d.polygon([(0, h * 0.78), (w * 0.34, h * 0.42), (w * 0.62, h * 0.78)], fill=(88, 108, 120))
    d.polygon([(w * 0.36, h * 0.80), (w * 0.72, h * 0.50), (w, h * 0.80)], fill=(60, 78, 92))
    d.polygon([(w * 0.26, h * 0.48), (w * 0.34, h * 0.42), (w * 0.42, h * 0.48)], fill=(246, 246, 250))
    d.rectangle([0, h * 0.78, w, h], fill=(44, 56, 60))
    return img


def draw_night(w, h):
    """새벽 — 달과 골목 불빛."""
    img = _vgrad((w, h), (18, 22, 44), (44, 36, 62))
    d = ImageDraw.Draw(img)
    d.ellipse([w * 0.62, h * 0.10, w * 0.86, h * 0.30], fill=(246, 240, 214))
    d.ellipse([w * 0.58, h * 0.08, w * 0.80, h * 0.26], fill=(20, 24, 46))
    for i in range(26):
        x = (i * 37 % 100) / 100
        y = (i * 61 % 40) / 100
        r = 1 + (i % 3)
        d.ellipse([w * x, h * y, w * x + r, h * y + r], fill=(226, 226, 240))
    d.rectangle([0, h * 0.72, w, h], fill=(26, 26, 38))
    for i in range(5):
        x = w * (0.10 + i * 0.18)
        d.rectangle([x, h * (0.60 - 0.04 * (i % 3)), x + w * 0.09, h * 0.74], fill=(32, 32, 46))
        d.rectangle([x + w * 0.02, h * (0.64 - 0.04 * (i % 3)), x + w * 0.06,
                     h * (0.68 - 0.04 * (i % 3))], fill=(248, 214, 132))
    return img


def draw_cinema(w, h):
    """영화관 — 어두운 상영관."""
    img = _vgrad((w, h), (22, 20, 30), (8, 8, 12))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([w * 0.10, h * 0.20, w * 0.90, h * 0.56], radius=int(w * 0.03),
                        fill=(214, 220, 236))
    d.rounded_rectangle([w * 0.13, h * 0.235, w * 0.87, h * 0.525], radius=int(w * 0.03),
                        fill=(84, 118, 168))
    d.polygon([(w * 0.30, h * 0.46), (w * 0.50, h * 0.30), (w * 0.70, h * 0.46)],
              fill=(232, 196, 120))
    for row in range(3):
        for col in range(4):
            x = w * (0.08 + col * 0.22)
            y = h * (0.66 + row * 0.10)
            d.rounded_rectangle([x, y, x + w * 0.18, y + h * 0.075],
                                radius=int(w * 0.03), fill=(34, 30, 44))
    return img


DRAW = [draw_books, draw_bakery, draw_cafe, draw_travel, draw_night, draw_cinema]


def _thumb(img):
    w, h = img.size
    side = min(w, h)
    img = img.crop(((w - side) // 2, (h - side) // 2, (w + side) // 2, (h + side) // 2))
    return img.resize((T_CELL, T_CELL), Image.LANCZOS)


def main():
    os.makedirs(OUT, exist_ok=True)

    t_cols = T_COLS
    t_rows = (len(IDS) + t_cols - 1) // t_cols
    t_img = Image.new("RGB", (t_cols * T_CELL, max(1, t_rows) * T_CELL), (28, 30, 38))

    f_cols = F_COLS
    f_rows = (len(IDS) + f_cols - 1) // f_cols
    f_img = Image.new("RGB", (f_cols * F_W, max(1, f_rows) * F_H), (18, 20, 26))

    t_cells, f_cells = {}, {}
    for i, ig in enumerate(IDS):
        art = DRAW[i % len(DRAW)](F_W * 2, F_H * 2)
        art = art.resize((F_W, F_H), Image.LANCZOS)

        col, row = i % t_cols, i // t_cols
        t_img.paste(_thumb(art), (col * T_CELL, row * T_CELL))
        t_cells[ig] = [0, col * T_CELL, row * T_CELL, T_CELL, T_CELL]

        col, row = i % f_cols, i // f_cols
        f_img.paste(art, (col * F_W, row * F_H))
        f_cells[ig] = [1, col * F_W, row * F_H, F_W, F_H, F_W, F_H]

    t_path = os.path.join(OUT, "atlas-t-00.jpg")
    f_path = os.path.join(OUT, "atlas-f-00.jpg")
    t_img.save(t_path, "JPEG", quality=86, optimize=True, progressive=True)
    f_img.save(f_path, "JPEG", quality=84, optimize=True, progressive=True)

    mapping = {
        "n": [["atlas-t-00.jpg", t_img.width, t_img.height],
              ["atlas-f-00.jpg", f_img.width, f_img.height]],
        "t": t_cells,
        "f": f_cells,
    }
    print("written", t_path, t_img.size, round(os.path.getsize(t_path) / 1024), "KB")
    print("written", f_path, f_img.size, round(os.path.getsize(f_path) / 1024), "KB")
    print(json.dumps(mapping, ensure_ascii=False)[:300], "…")
    return mapping


if __name__ == "__main__":
    main()
