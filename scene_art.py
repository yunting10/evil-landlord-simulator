"""現場看屋場景插圖（方案 A：程式繪製的扁平風 SVG）。

依 scenario.SCENES 的場景設定畫出背景插圖，存成 static/scenes/a/ 底下的 .svg 檔：
  room_<建物>.svg、bath_<建物>.svg、common_<建物>.svg（各 6 張）、kitchen_<建物>.svg（家庭式才有）、street_<街景>.svg（7 張）
  overlays/<種類>.svg：狀態圖層（水痕、蟑螂、狗毛…），看到線索後由前端疊在錨點上
重新產生：python scene_art.py （tests/test_scene_art.py 會檢查檔案與程式一致）

規則（見 docs/設計說明.md §5.4）：
  - 只畫「這棟建物每一局都一樣」的東西；水痕、蟑螂、隔間材質、電表、熱水器等依風險版本而變的，一律不畫（之後由狀態圖層疊上）。
  - 房間家具只畫物件卡「設備」寫到的；不畫文字、人物、品牌。
  - 畫布 1600×900（16:9），之後熱區用百分比座標對齊。
"""
import random
from pathlib import Path

from scenario import EQUIPMENT_ITEMS, LISTINGS, RISK_VARIANTS, SCENES

W, H = 1600, 900
OUT_DIR = Path(__file__).with_name("static") / "scenes" / "a"

# 室內一點透視：消失點與後牆
VP = (800, 300)
BACK = (224, 84, 1376, 732)          # 後牆 x1, y1, x2, y2

INK = "#5B5F63"
LINE = "#8F8A80"


# ---------- 基本工具 ----------
def pts(points):
    return " ".join(f"{x:.0f},{y:.0f}" for x, y in points)


def poly(points, fill, stroke=None, sw=2, extra=""):
    s = f' stroke="{stroke}" stroke-width="{sw}" stroke-linejoin="round"' if stroke else ""
    return f'<polygon points="{pts(points)}" fill="{fill}"{s}{extra}/>'


def rect(x, y, w, h, fill, stroke=None, sw=2, rx=0, extra=""):
    s = f' stroke="{stroke}" stroke-width="{sw}"' if stroke else ""
    r = f' rx="{rx}"' if rx else ""
    return f'<rect x="{x:.0f}" y="{y:.0f}" width="{w:.0f}" height="{h:.0f}"{r} fill="{fill}"{s}{extra}/>'


def line(x1, y1, x2, y2, stroke=LINE, sw=2, extra=""):
    return f'<line x1="{x1:.0f}" y1="{y1:.0f}" x2="{x2:.0f}" y2="{y2:.0f}" stroke="{stroke}" stroke-width="{sw}"{extra}/>'


def circle(cx, cy, r, fill, stroke=None, sw=2, extra=""):
    s = f' stroke="{stroke}" stroke-width="{sw}"' if stroke else ""
    return f'<circle cx="{cx:.0f}" cy="{cy:.0f}" r="{r:.0f}" fill="{fill}"{s}{extra}/>'


def ellipse(cx, cy, rx, ry, fill, extra=""):
    return f'<ellipse cx="{cx:.0f}" cy="{cy:.0f}" rx="{rx:.0f}" ry="{ry:.0f}" fill="{fill}"{extra}/>'


def path(d, fill="none", stroke=None, sw=2, extra=""):
    s = f' stroke="{stroke}" stroke-width="{sw}" stroke-linecap="round" stroke-linejoin="round"' if stroke else ""
    return f'<path d="{d}" fill="{fill}"{s}{extra}/>'


def group(cls, *parts):
    return f'<g class="{cls}">' + "".join(parts) + "</g>"


def shadow(cx, cy, rx, ry, opacity=0.14):
    return ellipse(cx, cy, rx, ry, "#000", f' opacity="{opacity}"')


def toward(point, s):
    """從消失點往 point 方向，比例 s（1＝point 本身）。"""
    return (VP[0] + (point[0] - VP[0]) * s, VP[1] + (point[1] - VP[1]) * s)


def svg(title, body, defs=""):
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}" '
            f'role="img" aria-label="{title}">'
            f'<defs>{DEFS}{defs}</defs>{body}</svg>\n')


DEFS = (
    '<linearGradient id="g-wall" x1="0" y1="0" x2="0" y2="1">'
    '<stop offset="0" stop-color="#F1EBE0"/><stop offset="1" stop-color="#E6DDCE"/></linearGradient>'
    '<linearGradient id="g-sky" x1="0" y1="0" x2="0" y2="1">'
    '<stop offset="0" stop-color="#BFDCEB"/><stop offset="1" stop-color="#E7F1F3"/></linearGradient>'
    '<linearGradient id="g-glass" x1="0" y1="0" x2="1" y2="1">'
    '<stop offset="0" stop-color="#FFFFFF" stop-opacity=".45"/><stop offset=".5" stop-color="#FFFFFF" stop-opacity="0"/>'
    '</linearGradient>'
    '<linearGradient id="g-road" x1="0" y1="0" x2="0" y2="1">'
    '<stop offset="0" stop-color="#A3A6A6"/><stop offset="1" stop-color="#7E8284"/></linearGradient>'
    '<linearGradient id="g-walk" x1="0" y1="0" x2="0" y2="1">'
    '<stop offset="0" stop-color="#D8D2C6"/><stop offset="1" stop-color="#C2BAAB"/></linearGradient>'
    '<linearGradient id="g-steel" x1="0" y1="0" x2="1" y2="0">'
    '<stop offset="0" stop-color="#B8BEC2"/><stop offset=".5" stop-color="#DADFE2"/><stop offset="1" stop-color="#B3B9BD"/>'
    '</linearGradient>'
)


# ---------- 室內殼：天花板、牆、地板 ----------
def shell(wall="url(#g-wall)", side="#E3D9C9", ceiling="#F5F0E8", floor_fill="#D8D0C2"):
    x1, y1, x2, y2 = BACK
    return "".join([
        poly([(0, 0), (W, 0), (x2, y1), (x1, y1)], ceiling),
        poly([(0, 0), (x1, y1), (x1, y2), (0, H)], side),
        poly([(W, 0), (x2, y1), (x2, y2), (W, H)], side),
        rect(x1, y1, x2 - x1, y2 - y1, wall),
        poly([(0, H), (x1, y2), (x2, y2), (W, H)], floor_fill),
        # 牆角陰影與踢腳板
        poly([(x1, y1), (x1 + 26, y1), (x1 + 26, y2), (x1, y2)], "#000", extra=' opacity=".04"'),
        poly([(x2 - 26, y1), (x2, y1), (x2, y2), (x2 - 26, y2)], "#000", extra=' opacity=".04"'),
        rect(x1, y2 - 16, x2 - x1, 16, "#CFC5B4"),
        poly([(0, H - 22), (x1, y2 - 16), (x1, y2), (0, H)], "#C9BEAC"),
        poly([(W, H - 22), (x2, y2 - 16), (x2, y2), (W, H)], "#C9BEAC"),
        line(x1, y1, x1, y2, "#D2C7B6"), line(x2, y1, x2, y2, "#D2C7B6"),
    ])


def floor_clip(cid):
    x1, _, x2, y2 = BACK
    return f'<clipPath id="{cid}"><polygon points="{pts([(0, H), (x1, y2), (x2, y2), (W, H)])}"/></clipPath>'


def floor_pattern(kind, cid="floor"):
    """地板材質：磁磚、木紋地板、磨石子、水泥。"""
    x1, _, x2, y2 = BACK
    parts = []
    if kind == "tile":
        for x in range(-1600, 3300, 200):
            parts.append(line(*toward((x, H), 0.72), x, H, "#BDB4A4", 2))
        for y in (748, 770, 800, 840, 900):
            parts.append(line(0, y, W, y, "#BDB4A4", 2))
    elif kind == "laminate":
        for x in range(-1600, 3300, 110):
            parts.append(line(*toward((x, H), 0.72), x, H, "#B08B62", 2))
        rng = random.Random(3)
        for _ in range(26):
            x = rng.randint(0, W)
            y = rng.choice([750, 772, 800, 838, 880])
            parts.append(line(x, y, x + 60, y, "#B08B62", 2))
    elif kind == "terrazzo":
        rng = random.Random(5)
        for _ in range(420):
            x, y = rng.uniform(0, W), rng.uniform(y2, H)
            parts.append(circle(x, y, rng.choice([2, 2, 3, 4]), rng.choice(["#A9A398", "#8F8B82", "#E9E4DA", "#B8A38E"])))
        for x in range(-1600, 3300, 400):
            parts.append(line(*toward((x, H), 0.72), x, H, "#B8B2A6", 2))
    elif kind == "concrete":
        rng = random.Random(9)
        for _ in range(120):
            x, y = rng.uniform(0, W), rng.uniform(y2, H)
            parts.append(ellipse(x, y, rng.uniform(4, 16), rng.uniform(1, 3), "#9C9890", ' opacity=".35"'))
    return floor_clip(cid) + f'<g clip-path="url(#{cid})">' + "".join(parts) + "</g>"


FLOOR_FILL = {"tile": "#D8D0C2", "laminate": "#C9A47C", "terrazzo": "#CDC7BB", "concrete": "#B9B5AD"}


def ceiling_light(cx=800, y=84):
    return group("ceiling-light", ellipse(cx, y - 30, 120, 16, "#FFFFFF", ' stroke="#D9D2C5" stroke-width="2"'),
                 ellipse(cx, y - 32, 90, 9, "#FFF9E6"))


def metal_ceiling():
    """頂加鐵皮斜屋頂：波浪板條紋＋鋼樑。"""
    x1, y1, x2, _ = BACK
    parts = [poly([(0, 0), (W, 0), (x2, y1), (x1, y1)], "#C4CACD")]
    for i in range(0, 41):
        x = i * 40
        bx = x1 + (x2 - x1) * i / 40
        parts.append(line(x, 0, bx, y1, "#A7AFB3", 3))
    parts.append(poly([(0, 30), (W, 30), (W, 44), (0, 44)], "#8D969B"))
    parts.append(line(x1, y1, x2, y1, "#8D969B", 6))
    return group("metal-ceiling", *parts)


def insulation_panels():
    """頂加牆面隔熱板接縫。"""
    x1, y1, x2, y2 = BACK
    parts = [line(x, y1, x, y2 - 16, "#D4CBBB", 2) for x in range(x1 + 192, x2, 192)]
    parts += [line(x1, y, x2, y, "#D4CBBB", 2) for y in (300, 520)]
    return group("panels", *parts)


def outlet(x, y):
    return rect(x, y, 26, 34, "#F8F6F2", "#C9C1B3", 2, 3) + circle(x + 9, y + 17, 2, INK) + circle(x + 17, y + 17, 2, INK)


def switch(x, y):
    return rect(x, y, 30, 44, "#F8F6F2", "#C9C1B3", 2, 3) + rect(x + 9, y + 10, 12, 24, "#ECE7DE", "#C9C1B3", 1, 2)


# ---------- 窗戶與窗外景 ----------
def window_view(view, x, y, w, h):
    rng = random.Random(len(view))
    parts = [rect(x, y, w, h, "url(#g-sky)")]
    if view == "alley_houses":
        for i, (bx, bw, bh, color) in enumerate([(x - 20, w * .42, h * .75, "#D9CDBB"), (x + w * .4, w * .35, h * .6, "#C9D2CF"),
                                                 (x + w * .72, w * .4, h * .82, "#E2D6C2")]):
            top = y + h - bh
            parts.append(rect(bx, top, bw, bh, color))
            for row in range(3):
                for col in range(2):
                    wx = bx + 14 + col * bw / 2
                    wy = top + 18 + row * 52
                    if wy + 30 < y + h:
                        parts.append(rect(wx, wy, bw / 2 - 28, 30, "#9FB7C4", "#8C9AA2", 1))
                        parts += [line(wx + k, wy, wx + k, wy + 30, "#6E777C", 1) for k in range(6, int(bw / 2 - 28), 10)]
            parts.append(rect(bx + bw * .55, top + 60, 40, 26, "#ECECEA", "#A9ADAF", 1))
        parts.append(path(f"M{x} {y + 40} Q{x + w / 2} {y + 70} {x + w} {y + 30}", stroke="#4E5357", sw=2))
    elif view == "city_high":
        for i in range(9):
            bw = rng.uniform(40, 90)
            bx = x + i * w / 8 - 20
            bh = rng.uniform(h * .2, h * .45)
            parts.append(rect(bx, y + h - bh, bw, bh, rng.choice(["#AFC0C9", "#C2CDD2", "#9FB2BC"])))
            for wy in range(int(y + h - bh + 10), int(y + h), 18):
                parts.append(line(bx + 8, wy, bx + bw - 8, wy, "#DCE6EA", 2))
        parts.append(ellipse(x + w * .3, y + h * .2, 60, 16, "#FFFFFF", ' opacity=".8"'))
        parts.append(ellipse(x + w * .75, y + h * .3, 80, 18, "#FFFFFF", ' opacity=".7"'))
    elif view == "townhouse_roofs":
        for i in range(4):
            bx = x + i * w / 4 - 10
            top = y + h * rng.uniform(.45, .6)
            parts.append(rect(bx, top, w / 4 + 4, y + h - top, rng.choice(["#D8C9B4", "#CFC3B0", "#DDD2C0"])))
            parts.append(rect(bx, top - 6, w / 4 + 4, 8, "#B4A894"))
            if i % 2 == 0:
                parts.append(rect(bx + 20, top - 46, 34, 40, "#7F9AA8", "#5F7380", 1, 4))
        parts.append(ellipse(x + w * .6, y + h * .18, 70, 15, "#FFFFFF", ' opacity=".8"'))
    elif view == "rooftops_sky":
        parts.append(ellipse(x + w * .3, y + h * .3, 70, 16, "#FFFFFF", ' opacity=".85"'))
        for i in range(5):
            bx = x + i * w / 5
            top = y + h * rng.uniform(.68, .8)
            parts.append(rect(bx, top, w / 5 + 2, y + h - top, rng.choice(["#C9C0B2", "#BFB8AC"])))
        parts.append(rect(x + w * .62, y + h * .5, 26, 40, "#7F9AA8"))
    elif view == "fire_lane":
        parts.append(rect(x, y, w, h, "#B9B6AE"))
        parts.append(rect(x, y, w, h * .12, "#DDE6E8"))
        parts += [line(x + w * f, y, x + w * f, y + h, "#8C8A84", 6) for f in (.25, .7)]
        parts.append(line(x, y + h * .55, x + w, y + h * .55, "#8C8A84", 5))
        parts.append(rect(x + w * .4, y + h * .3, 50, 36, "#A7A49C", "#8C8A84", 1))
    return "".join(parts)


def window(style, view, ac_in_window=False):
    if style == "large_curtain":
        x, y, w, h = 380, 130, 560, 560
    elif style == "small":
        x, y, w, h = 500, 210, 260, 200
    else:
        x, y, w, h = 400, 190, 380, 290
    cid = f"win-{style}"
    parts = [f'<clipPath id="{cid}"><rect x="{x}" y="{y}" width="{w}" height="{h}"/></clipPath>',
             rect(x - 16, y - 16, w + 32, h + 32, "#F7F4EE", "#CFC5B4", 2),
             f'<g clip-path="url(#{cid})">' + window_view(view, x, y, w, h) + "</g>",
             rect(x, y, w, h, "url(#g-glass)"),
             rect(x, y, w, h, "none", "#A7A9A4", 6)]
    if style == "large_curtain":
        parts.append(line(x + w / 2, y, x + w / 2, y + h, "#A7A9A4", 6))
        parts.append(line(x, y + h * .78, x + w, y + h * .78, "#A7A9A4", 4))
        parts.append(rect(x - 70, y - 40, w + 140, 16, "#B9AE9E", rx=6))
        for side, cx in (("l", x - 56), ("r", x + w + 6)):
            parts.append(path(f"M{cx} {y - 26} h50 q-14 {h / 2} 6 {h + 40} h-60 q14 -{h / 2} 4 -{h + 40}z",
                              "#D7C6AE", "#C3B095", 2))
            parts += [line(cx + k, y - 20, cx + k + 3, y + h + 10, "#C3B095", 2) for k in (16, 32)]
    else:
        parts.append(line(x + w / 2, y, x + w / 2, y + h, "#A7A9A4", 5))
        parts.append(rect(x - 24, y + h + 14, w + 48, 14, "#EAE4D9", "#CFC5B4", 2))       # 窗台
    if style == "iron_bars":
        parts += [line(x + k, y - 4, x + k, y + h + 4, "#55595C", 4) for k in range(24, w, 38)]
        parts += [line(x - 4, y + k, x + w + 4, y + k, "#55595C", 4) for k in (h * .33, h * .66)]
    if style in ("plain", "small", "iron_bars"):
        parts.append(rect(x + w + 20, y - 30, 70, h + 70, "#E3D5BE", "#CDBB9E", 2, 8))   # 收起的窗簾
        parts += [line(x + w + 36 + k, y - 24, x + w + 36 + k, y + h + 34, "#CDBB9E", 2) for k in (0, 18, 36)]
    return group(f"item-window window-{style}", *parts)


# ---------- 家具與設備 ----------
def ac(style):
    if style == "split":
        return group("item-ac ac-split",
                     shadow(1130, 200, 160, 10, .08),
                     rect(990, 120, 290, 78, "#FBFBF9", "#C9CBC8", 2, 16),
                     rect(1006, 176, 258, 10, "#E6E8E5", rx=4),
                     line(1010, 160, 1260, 160, "#D7D9D6", 2),
                     circle(1250, 136, 4, "#7FBF8E"))
    return group("item-ac ac-window",
                 rect(1000, 128, 210, 128, "#ECEBE6", "#B9B9B2", 2, 6),
                 rect(1016, 146, 120, 92, "#D9D8D1", "#B9B9B2", 1, 3),
                 *[line(1020, y, 1132, y, "#B9B9B2", 2) for y in range(156, 236, 10)],
                 rect(1150, 150, 44, 60, "#E2E1DA", "#B9B9B2", 1, 3),
                 circle(1172, 170, 8, "#CFCEC6"), circle(1172, 196, 6, "#CFCEC6"))


def bed():
    return group("item-bed",
                 shadow(330, 862, 330, 26),
                 rect(236, 548, 380, 150, "#B99773", "#9E7D5B", 2, 10),                  # 床頭板
                 rect(252, 566, 348, 40, "#C9A985", rx=8),
                 poly([(236, 664), (616, 664), (676, 800), (110, 800)], "#F4F1EA", "#D6D0C4"),   # 床墊
                 poly([(110, 800), (676, 800), (676, 848), (110, 848)], "#E5DED1", "#D6D0C4"),
                 rect(282, 640, 140, 44, "#FFFFFF", "#D6D0C4", 2, 18),                    # 枕頭
                 rect(440, 640, 140, 44, "#FFFFFF", "#D6D0C4", 2, 18),
                 poly([(186, 722), (644, 722), (686, 806), (100, 806)], "#9FB8C9", "#89A3B5"),  # 被子
                 poly([(100, 806), (686, 806), (686, 846), (100, 846)], "#8EA9BB", "#89A3B5"),
                 path("M190 740 Q 400 760 640 736", stroke="#B6CAD7", sw=3),
                 rect(116, 848, 16, 30, "#8C6E50"), rect(654, 848, 16, 30, "#8C6E50"))


def desk():
    return group("item-desk",
                 shadow(1020, 742, 190, 16),
                 rect(860, 548, 320, 22, "#C7A37C", "#A98560", 2, 4),                     # 桌面
                 rect(872, 570, 14, 168, "#A98560"), rect(1154, 570, 14, 168, "#A98560"),
                 rect(1040, 570, 112, 70, "#D2B18D", "#A98560", 2, 3),                    # 抽屜
                 rect(1086, 600, 22, 6, "#8C6E50", rx=3),
                 path("M930 548 v-70 l40 -30", stroke="#6C7074", sw=6),                     # 檯燈
                 path("M948 456 l50 -22 l16 34 l-50 18z", "#E8C97A", "#C9A85A", 2),
                 rect(900, 540, 60, 10, "#6C7074", rx=4),
                 rect(1000, 520, 110, 28, "#E8E4DC", "#CFC7B8", 2, 3),                    # 書
                 # 椅子
                 shadow(1010, 852, 90, 12),
                 rect(950, 600, 120, 120, "#7C8F86", "#66786F", 2, 14),
                 rect(940, 712, 140, 26, "#8DA096", "#66786F", 2, 8),
                 rect(950, 738, 12, 110, "#55625C"), rect(1058, 738, 12, 110, "#55625C"))


def wardrobe():
    return group("item-wardrobe",
                 shadow(1272, 742, 110, 12),
                 rect(1194, 250, 160, 484, "#DCCBB2", "#B9A383", 2, 4),
                 rect(1194, 236, 160, 20, "#CDB99B", "#B9A383", 2, 3),
                 line(1274, 256, 1274, 730, "#B9A383", 2),
                 rect(1258, 470, 6, 40, "#8C7A63", rx=3), rect(1284, 470, 6, 40, "#8C7A63", rx=3),
                 rect(1194, 690, 160, 4, "#B9A383"))


def fridge():
    return group("item-fridge",
                 shadow(760, 742, 70, 10),
                 rect(700, 590, 120, 146, "#F2F4F3", "#BFC4C2", 2, 10),
                 line(700, 630, 820, 630, "#BFC4C2", 2),
                 rect(800, 600, 6, 22, "#9EA5A2", rx=3), rect(800, 640, 6, 40, "#9EA5A2", rx=3))


def side_door(wall, near, far, color="#C2A27D", cls="room-door"):
    """側牆上的門（near、far 為門在牆上的前後位置，0＝後牆角，1＝畫面邊緣）。"""
    x1, y1, x2, y2 = BACK
    if wall == "left":
        top = lambda f: (x1 - x1 * f, y1 - y1 * f)
        bottom = lambda f: (x1 - x1 * f, y2 + (H - y2) * f)
    else:
        top = lambda f: (x2 + (W - x2) * f, y1 - y1 * f)
        bottom = lambda f: (x2 + (W - x2) * f, y2 + (H - y2) * f)

    def at(f, k):           # k：從地板往上的比例
        (tx, ty), (bx, by) = top(f), bottom(f)
        return (bx, by - (by - ty) * k)
    frame = [at(near, 0), at(near, .74), at(far, .74), at(far, 0)]
    inner_near, inner_far = near + (far - near) * .08, far - (far - near) * .08
    panel = [at(inner_near, 0), at(inner_near, .70), at(inner_far, .70), at(inner_far, 0)]
    knob = at(inner_far - (inner_far - inner_near) * .15, .36)
    return group(cls, poly(frame, "#E9E1D2", "#C9BBA4", 2), poly(panel, color, "#9E8263", 2),
                 circle(knob[0], knob[1], 7, "#D9C08A", "#9E8263", 2))


def room_svg(building):
    scene = SCENES[building]["room"]
    items = [EQUIPMENT_ITEMS[e] for e in LISTINGS[building]["equipment"]]
    rooftop = scene["ceiling"] == "metal_slope"
    parts = [shell(floor_fill=FLOOR_FILL[scene["floor"]],
                   ceiling="#C4CACD" if rooftop else "#F5F0E8"),
             floor_pattern(scene["floor"])]
    if rooftop:
        parts += [metal_ceiling(), insulation_panels()]
    else:
        parts.append(ceiling_light())
    parts.append(side_door("left", .18, .52))                                    # 房門
    if scene.get("door") == "bathroom":
        parts.append(side_door("right", .14, .40, "#E8E2D6", "bath-door"))      # 套房浴室門
    parts += [switch(150, 430), outlet(1100, 660), outlet(300, 700)]
    drawers = {"window": lambda: window(scene["window"], scene["view"]), "ac": lambda: ac(scene["ac"]),
               "wardrobe": wardrobe, "desk": desk, "fridge": fridge, "bed": bed}
    for item in ("window", "ac", "wardrobe", "desk", "fridge", "bed"):        # 由後往前畫
        if item in items:
            parts.append(drawers[item]())
    return svg(f"{LISTINGS[building]['title']}・房間", "".join(parts))


# ---------- 浴室 ----------
def tile_wall(x1, y1, x2, y2, size, color, grout):
    parts = [rect(x1, y1, x2 - x1, y2 - y1, color)]
    parts += [line(x, y1, x, y2, grout, 2) for x in range(int(x1) + size, int(x2), size)]
    parts += [line(x1, y, x2, y, grout, 2) for y in range(int(y1) + size, int(y2), size)]
    return "".join(parts)


def bath_svg(building):
    bath = SCENES[building]["bathroom"]
    kind = bath["type"]
    x1, y1, x2, y2 = BACK
    if kind == "rooftop":
        parts = [shell("#C9D0D3", "#B7BFC3", "#C4CACD", "#B9B5AD"), floor_pattern("concrete", "bfloor"),
                 metal_ceiling()]
        parts += [line(x, y1, x, y2, "#AEB6BA", 3) for x in range(x1 + 30, x2, 60)]        # 鐵皮牆
    else:
        tile = "#E4EEF0" if kind == "suite_small" else "#DCE5DD"
        grout = "#C3CFD1" if kind == "suite_small" else "#BFCBC0"
        parts = [shell(tile, "#CFDAD0" if kind == "shared_old" else "#D3DEE0", "#F3F2EE", "#C9CFCC"),
                 tile_wall(x1, y1 + 260, x2, y2, 64, tile, grout),
                 rect(x1, y1, x2 - x1, 260, "#F1EFE9"),
                 floor_pattern("tile", "bfloor")]
        parts += [line(*toward((x, H), 0.72), x, H, "#B4BCB8", 2) for x in range(-800, 2600, 120)]
        parts.append(ceiling_light(800, 84))
    if bath["window"]:
        # 對外小窗：左扇霧面玻璃、右扇推開一半看得到外面的天空和對面的牆
        wx, wy, ww, wh = BATH_WINDOW
        half = ww // 2
        parts.append(group("item-window",
                           rect(wx - 12, wy - 12, ww + 24, wh + 24, "#F4F2EC", "#C5C8C2", 2),
                           rect(wx, wy, ww, wh, "url(#g-sky)"),
                           rect(wx + half, wy + wh * .55, half, wh * .45, "#C9C2B4"),          # 窗外對面的牆
                           *[line(wx + half + 8 + k, wy + wh * .62, wx + half + 8 + k, wy + wh - 6, "#B5AD9E", 2)
                             for k in range(0, half - 12, 18)],
                           rect(wx, wy, half + 22, wh, "#E3EAEC", "#A7A9A4", 3),               # 霧面那扇（往右推開疊在前面）
                           *[line(wx + 6, wy + k, wx + half + 16, wy + k, "#D0D9DB", 3) for k in range(12, wh, 14)],
                           rect(wx, wy, ww, wh, "none", "#A7A9A4", 5),
                           rect(wx + half + 12, wy + wh / 2 - 14, 6, 28, "#8E9396", rx=2),     # 窗扣
                           rect(wx - 18, wy + wh + 12, ww + 36, 10, "#E8E5DE", "#C5C8C2", 1)))   # 窗台
    if bath["fan"]:
        # 抽風機：方形面板＋圓形格柵，看得出是會轉的扇葉；旁邊牆上有開關
        fx, fy, fw, fh = BATH_FAN
        cx, cy = fx + fw / 2, fy + fh / 2
        parts.append(group("item-fan",
                           shadow(cx, fy + fh + 6, fw / 2, 5, .08),
                           rect(fx, fy, fw, fh, "#F7F7F4", "#BFC2BE", 2, 8),
                           circle(cx, cy, 44, "#E9EBE8", "#B9BDB9", 2),
                           *[path(f"M{cx} {cy} q{dx} {dy} {ex} {ey}", stroke="#B3B8B4", sw=7)
                             for dx, dy, ex, ey in ((30, -24, 36, 8), (-24, -30, -8, -36), (-30, 24, -36, -8), (24, 30, 8, 36))],
                           *[circle(cx, cy, r, "none", "#C4C8C4", 2) for r in (18, 30, 42)],
                           circle(cx, cy, 7, "#D3D6D2", "#B3B8B4", 2),
                           rect(fx + fw + 24, fy + fh - 30, 26, 40, "#F7F7F4", "#BFC2BE", 2, 4),     # 開關
                           rect(fx + fw + 32, fy + fh - 22, 10, 14, "#D7DAD6", rx=2)))
    # 洗手台與鏡子
    parts.append(group("item-sink",
                       rect(560, 300, 200, 180, "#DDE8EC", "#B9C3C6", 3, 6), rect(560, 300, 200, 180, "url(#g-glass)"),
                       shadow(660, 742, 90, 10),
                       rect(600, 560, 20, 176, "#E9ECEA", "#C3C7C4", 2),
                       path("M548 520 h224 q0 52 -112 52 q-112 0 -112 -52z", "#FFFFFF", "#C3C7C4", 2),
                       rect(650, 494, 12, 28, "#B8BEC2", rx=3), path("M656 498 q24 0 24 14", stroke="#B8BEC2", sw=6)))
    # 馬桶
    parts.append(group("item-toilet",
                       shadow(420, 840, 110, 14),
                       rect(340, 520, 150, 120, "#FFFFFF", "#C3C7C4", 2, 10),
                       path("M320 700 q0 -40 100 -40 q100 0 100 40 q0 70 -60 90 v40 h-80 v-40 q-60 -20 -60 -90z",
                            "#FFFFFF", "#C3C7C4", 2),
                       ellipse(420, 700, 76, 22, "#EEF1F0", ' stroke="#C3C7C4" stroke-width="2"')))
    # 淋浴區
    shower_x = 1020
    parts.append(group("item-shower",
                       path(f"M{shower_x + 180} 560 v-250 q0 -30 -30 -30 h-40", stroke="#B8BEC2", sw=8),
                       ellipse(shower_x + 104, 282, 26, 12, "#C9CED1"),
                       path(f"M{shower_x + 180} 560 q-40 60 -120 40", stroke="#9FA6AA", sw=5),
                       rect(shower_x + 166, 540, 30, 40, "#C9CED1", rx=6),
                       ellipse(shower_x + 110, 800, 26, 8, "#8D9497"),                       # 排水孔
                       *[line(shower_x + 92 + k, 796, shower_x + 92 + k, 804, "#5E6366", 2) for k in range(4, 36, 7)]))
    if kind == "suite_small":
        parts.append(group("item-glass", poly([(980, 190), (1340, 190), (1420, 840), (940, 840)], "#D7EAF0",
                                              "#A9B6BA", 4, ' opacity=".55"'),
                           line(1160, 190, 1180, 840, "#A9B6BA", 4)))
    else:
        # 浴簾拉到右邊收著，看得到蓮蓬頭與排水孔
        parts.append(group("item-curtain", line(960, 200, 1376, 200, "#B8BEC2", 6),
                           *[circle(x, 206, 6, "none", "#A9B0B4", 2) for x in (1268, 1290, 1312, 1334, 1356)],
                           path("M1262 210 q-14 300 6 596 h56 q-16 -300 4 -596z", "#C9DDE3", "#A9C0C7", 2),
                           path("M1318 210 q-10 300 8 596 h48 q-12 -300 2 -596z", "#BBD3DA", "#A9C0C7", 2),
                           *[path(f"M{x} 230 q-6 280 4 560", stroke="#A9C0C7", sw=2) for x in (1290, 1346)],
                           path("M960 812 h416", stroke="#C9CFCC", sw=6)))                             # 淋浴區擋水條
    parts.append(group("item-towel", line(250, 360, 330, 360, "#B8BEC2", 6),
                       rect(258, 364, 60, 120, "#E8C8A8", "#D2AE8A", 2, 6)))
    return svg(f"{LISTINGS[building]['title']}・浴室", "".join(parts))


# ---------- 公共區 ----------
def mailboxes(x, y, cols=3, rows=2):
    parts = [rect(x - 8, y - 8, cols * 70 + 16, rows * 54 + 16, "#8C969B", rx=4)]
    for r in range(rows):
        for c in range(cols):
            bx, by = x + c * 70, y + r * 54
            parts += [rect(bx, by, 62, 46, "#B9C3C7", "#7E888D", 2, 3), rect(bx + 14, by + 10, 34, 6, "#5F686C", rx=3)]
    return group("item-mailbox", *parts)


def shoe_cabinet(x, y, w=200):
    return group("item-shoes", shadow(x + w / 2, y + 128, w / 2 + 10, 10),
                 rect(x, y, w, 126, "#C7AE8E", "#A68B69", 2, 4), line(x + w / 2, y + 6, x + w / 2, y + 120, "#A68B69", 2),
                 *[rect(x + k, y + 52, 6, 24, "#7E664C", rx=3) for k in (w / 2 - 16, w / 2 + 10)],
                 path(f"M{x + 20} {y + 126} q10 -24 40 -14 l20 14z", "#6E7A84"),            # 鞋子
                 path(f"M{x + 96} {y + 126} q10 -20 34 -12 l18 12z", "#A46A5A"))


def trash_bin(x, y):
    return group("item-trash", shadow(x + 40, y + 114, 50, 8),
                 path(f"M{x} {y} h80 l-8 110 h-64z", "#7E9C88", "#61806C", 2), rect(x - 6, y - 14, 92, 18, "#6C8C77", rx=6))


def extinguisher(x, y):
    return group("item-extinguisher", rect(x, y, 34, 80, "#C8453A", "#9E3329", 2, 10), rect(x + 6, y - 16, 22, 18, "#3F4447", rx=4),
                 path(f"M{x + 26} {y - 8} q22 4 18 40", stroke="#3F4447", sw=4), rect(x + 6, y + 24, 22, 20, "#F3E9E7", rx=3))


def exit_sign(x, y):
    return group("item-exit", rect(x, y, 120, 46, "#3E9A5C", "#2E7445", 2, 4),
                 path(f"M{x + 20} {y + 23} h56 m-16 -12 l16 12 l-16 12", stroke="#FFFFFF", sw=5),
                 circle(x + 96, y + 14, 6, "#FFFFFF"), path(f"M{x + 96} {y + 20} l-6 14 l8 6", stroke="#FFFFFF", sw=4))


def utility_box(x, y):
    """關著的公共電箱（每一局都一樣；裡面有什麼由觀察結果說明）。"""
    return group("item-utility", shadow(x + 40, y + 118, 44, 6, .08),
                 rect(x, y, 80, 110, "#A9B0B3", "#858C90", 2, 4),
                 *[line(x + 14, y + k, x + 66, y + k, "#8E969A", 2) for k in (16, 24, 32)],
                 rect(x + 62, y + 50, 8, 18, "#5F686C", rx=3))


def stairs(x, y, steps=7, step_w=70, step_h=58, color="#CFC8BB"):
    parts = []
    for i in range(steps):
        sx, sy = x + i * step_w, y - i * step_h
        parts.append(rect(sx, sy, W, step_h, color, "#ADA595", 2))
        parts.append(rect(sx, sy, W, 8, "#B9B1A2"))
    parts.append(path(f"M{x - 10} {y - 60} L{x + steps * step_w} {y - 60 - steps * step_h}", stroke="#6B5A48", sw=8))
    parts += [line(x + i * step_w + 20, y - i * step_h, x + i * step_w + 20, y - i * step_h - 60, "#6B5A48", 4)
              for i in range(steps)]
    return group("item-stairs", *parts)


def common_svg(building):
    kind = SCENES[building]["common"]
    x1, y1, x2, y2 = BACK
    parts = [shell("url(#g-wall)", "#E0D6C5", "#F2EDE4", "#CFC9BD")]
    if kind == "elevator_hall":
        parts[0] = shell("#EEEBE5", "#E2DED6", "#F5F3EF", "#DAD6CE")
        parts.append(floor_pattern("tile", "cfloor"))
        parts += [rect(x, 26, 90, 18, "#FFFDF4", "#DAD6CE", 2, 6) for x in (520, 760, 1000)]
        parts.append(group("item-elevator",
                           rect(640, 230, 320, 502, "#C9C4BA", "#A9A399", 2),
                           rect(660, 250, 140, 482, "url(#g-steel)", "#9AA1A5", 2),
                           rect(800, 250, 140, 482, "url(#g-steel)", "#9AA1A5", 2),
                           rect(990, 430, 40, 80, "#D7D3CB", "#A9A399", 2, 6),
                           circle(1010, 456, 9, "#F4F1EA", "#8E949A", 2), circle(1010, 486, 9, "#F4F1EA", "#8E949A", 2),
                           rect(740, 196, 120, 26, "#3F4447", rx=4)))
        parts.append(side_door("left", .12, .42, "#7C5A44", "unit-door"))
        parts.append(side_door("right", .12, .42, "#7C5A44", "unit-door"))
        parts += [mailboxes(300, 300, 3, 3), shoe_cabinet(1120, 606, 180), extinguisher(1310, 560), exit_sign(740, 120),
                  utility_box(1100, 300), trash_bin(1000, 620), washer(*COMMON_WASHER["elevator_hall"])]
    elif kind == "townhouse_stairs":
        parts.append(floor_pattern("terrazzo", "cfloor"))
        parts.append(ceiling_light(800, 84))
        parts.append(group("item-roomdoors",
                           rect(330, 300, 170, 432, "#C2A27D", "#9E8263", 2), circle(478, 520, 8, "#D9C08A"),
                           rect(560, 300, 170, 432, "#C2A27D", "#9E8263", 2), circle(708, 520, 8, "#D9C08A")))
        parts.append(f'<clipPath id="stairclip"><rect x="{x1 + 640}" y="{y1}" width="{x2 - x1 - 640}" height="{y2 - y1}"/></clipPath>'
                     '<g clip-path="url(#stairclip)">' + stairs(x1 + 660, y2 - 58, 9, 60, 62) + "</g>")
        parts.append(rect(940, 150, 140, 110, "url(#g-sky)", "#A7A9A4", 5))
        parts += [shoe_cabinet(250, 606, 160), extinguisher(1300, 640), utility_box(760, 320), trash_bin(1180, 620),
                  washer(*COMMON_WASHER["townhouse_stairs"])]
    else:   # apartment_stairs
        parts.append(floor_pattern("terrazzo", "cfloor"))
        parts.append(ceiling_light(800, 84))
        parts.append(f'<clipPath id="stairclip"><rect x="{x1 + 420}" y="{y1}" width="{x2 - x1 - 420}" height="{y2 - y1}"/></clipPath>'
                     '<g clip-path="url(#stairclip)">' + stairs(x1 + 460, y2 - 58, 10, 66, 60) + "</g>")
        parts.append(side_door("left", .12, .42, "#6F7F84", "unit-door"))            # 鐵門
        parts += [mailboxes(290, 300, 3, 2), shoe_cabinet(300, 606, 200), trash_bin(694, 620), extinguisher(1310, 640),
                  utility_box(550, 300)]
        if not SCENES[building].get("kitchen"):    # 家庭式的洗衣機在自己的後陽台，樓梯間沒有
            parts.append(washer(*COMMON_WASHER["apartment_stairs"]))
        parts.append(rect(1040, 130, 160, 120, "url(#g-sky)", "#A7A9A4", 5))
        parts += [line(1040 + k, 130, 1040 + k, 250, "#55595C", 3) for k in range(20, 160, 30)]
    return svg(f"{LISTINGS[building]['title']}・公共區", "".join(parts))


# ---------- 客廳廚房（家庭式才有）----------
def washer(x, y):
    """直立式洗衣機（正面），(x, y) 為左上角，寬 110、高 160。"""
    return group("item-washer", shadow(x + 55, y + 162, 62, 8),
                 rect(x, y, 110, 160, "#F4F5F3", "#B9BEBC", 2, 8),
                 rect(x, y, 110, 34, "#E4E7E5", "#B9BEBC", 2, 8),
                 rect(x + 12, y + 10, 46, 14, "#9FB8C9", rx=3),
                 circle(x + 84, y + 17, 8, "#D2D6D4", "#9EA5A2", 2),
                 rect(x + 10, y + 46, 90, 8, "#E8EBE9", rx=4),
                 rect(x + 10, y + 144, 90, 10, "#E2E5E3", rx=3))


def water_heater(x, y):
    """壁掛瓦斯熱水器（開放式後陽台外牆上，每一局都一樣）：(x, y) 左上角，寬 80、高 126。"""
    return group("item-water-heater",
                 rect(x + 30, y - 46, 20, 48, "#B8BEC2", "#9AA1A5", 2, 3),               # 排氣管
                 rect(x, y, 80, 126, "#F7F7F4", "#BFC2BE", 2, 8),
                 rect(x + 14, y + 16, 52, 30, "#E2E5E3", "#BFC2BE", 1, 4),
                 circle(x + 28, y + 70, 7, "#D2D6D4", "#9EA5A2", 2), circle(x + 52, y + 70, 7, "#D2D6D4", "#9EA5A2", 2),
                 *[line(x + 16, y + k, x + 64, y + k, "#D8DBD8", 2) for k in (92, 100, 108)],
                 path(f"M{x + 20} {y + 126} v40 M{x + 40} {y + 126} v54 M{x + 60} {y + 126} v40", stroke="#A9B0B3", sw=5))


def balcony_door(x1, x2, top, bottom):
    """通往後陽台的落地鋁門（開放式陽台，看得到欄杆和天空；洗衣機、熱水器在陽台上）。"""
    mid = (x1 + x2) / 2
    rail_y, floor_y = bottom - 170, bottom - 96
    view = [rect(x1, top, x2 - x1, bottom - top, "url(#g-sky)"),
            rect(x1, floor_y, x2 - x1, bottom - floor_y, "#C9C4BA"),                       # 陽台地板
            *[line(x1, y, x2, y, "#B8B2A6", 2) for y in (floor_y + 30, floor_y + 64)],
            rect(x1, rail_y, x2 - x1, floor_y - rail_y, "#DAD3C6"),                          # 陽台矮牆
            rect(x1, rail_y - 8, x2 - x1, 10, "#C7BFB0"),
            *[line(x, rail_y - 90, x, rail_y - 8, "#6E7579", 3) for x in range(int(x1) + 14, int(x2), 22)],   # 鐵欄杆
            line(x1, rail_y - 90, x2, rail_y - 90, "#6E7579", 4),
            path(f"M{x1 + 20} {top + 110} q40 -22 80 0 q30 -16 60 4z", "#FFFFFF", extra=' opacity=".7"'),   # 雲
            line(x1, top + 60, mid + 20, top + 60, "#9AA1A5", 4),                            # 曬衣桿
            # 陽台右邊是大樓外牆（熱水器掛在這面牆上，室外）
            rect(mid + 20, top, x2 - mid - 20, floor_y - top, "#E2DACB"),
            *[line(mid + 20, y, x2, y, "#D3CABA", 2) for y in range(int(top) + 40, int(floor_y), 40)],
            line(mid + 20, top, mid + 20, floor_y, "#CBBFAD", 3),
            water_heater(mid + 36, top + 150),
            washer(x1 + 16, floor_y - 64)]
    frame = [rect(x1 - 12, top - 12, x2 - x1 + 24, bottom - top + 12, "none", "#A9B0B3", 12),
             line(mid, top, mid, bottom, "#A9B0B3", 8),
             rect(x1, top, mid - x1, bottom - top, "url(#g-glass)"), rect(mid, top, x2 - mid, bottom - top, "url(#g-glass)"),
             rect(mid - 24, top + (bottom - top) * .5, 6, 40, "#7E868A", rx=3)]
    return group("item-balcony", *view, *frame)


def dispenser(x, y):
    """落地型飲水機：(x, y) 左上角，寬 76、高 262（底部貼地）。"""
    return group("item-dispenser", shadow(x + 38, y + 264, 46, 8),
                 rect(x, y, 76, 262, "#F2F4F3", "#B9BEBC", 2, 8),
                 rect(x + 8, y + 14, 60, 36, "#DDE3E6", "#B9BEBC", 1, 4),
                 circle(x + 22, y + 32, 5, "#C8453A"), circle(x + 38, y + 32, 5, "#4C7FB0"), circle(x + 54, y + 32, 5, "#7FBF8E"),
                 rect(x + 10, y + 64, 56, 70, "#C9CFD1", rx=6),                                     # 取水區
                 rect(x + 22, y + 66, 8, 16, "#7E868A", rx=2), rect(x + 46, y + 66, 8, 16, "#7E868A", rx=2),
                 rect(x + 14, y + 124, 48, 8, "#9EA5A2", rx=3),                                     # 接水盤
                 *[line(x + 12, y + k, x + 64, y + k, "#DADFE0", 2) for k in range(160, 250, 12)])


def kitchen_counter(x1, x2, top=570, bottom=732):
    sink_x, stove_x = x1 + 40, x1 + 290
    doors = [rect(x, top + 22, 106, bottom - top - 30, "#E9E3D6", "#C9BFAE", 2, 3) for x in range(int(x1) + 6, int(x2) - 100, 112)]
    knobs = [rect(x + 48, top + 40, 10, 4, "#9E9384", rx=2) for x in range(int(x1) + 6, int(x2) - 100, 112)]
    return group("item-kitchen",
                 tile_wall(x1, 384, x2, top, 32, "#F6F5F0", "#DCD9D0"),                         # 流理台牆面磁磚
                 rect(x1, 170, 240, 150, "#E9E3D6", "#C9BFAE", 2, 4),                           # 吊櫃
                 line(x1 + 120, 176, x1 + 120, 314, "#C9BFAE", 2),
                 rect(x1 + 104, 296, 10, 4, "#9E9384", rx=2), rect(x1 + 126, 296, 10, 4, "#9E9384", rx=2),
                 # 抽油煙機
                 rect(stove_x + 50, 84, 60, 220, "#D9DDDF", "#AEB4B7", 2),
                 poly([(stove_x + 4, 300), (stove_x + 156, 300), (stove_x + 176, 376), (stove_x - 16, 376)], "#E3E6E8", "#AEB4B7", 2),
                 rect(stove_x - 16, 376, 192, 14, "#C9CED1", "#AEB4B7", 2),
                 rect(x1, top + 18, x2 - x1, bottom - top - 18, "#E2DCCE", "#C9BFAE", 2),     # 下櫃
                 *doors, *knobs,
                 rect(x1 - 8, top, x2 - x1 + 16, 22, "#BFB8AC", "#A39C90", 2, 3),               # 檯面
                 # 水槽與水龍頭
                 path(f"M{sink_x} {top + 2} h170 l-10 14 h-150z", "#C9CED1", "#A9B0B3", 2),
                 path(f"M{sink_x + 120} {top} v-58 q0 -16 -16 -16 h-24", stroke="#A9B0B3", sw=7),
                 rect(sink_x + 128, top - 18, 22, 10, "#A9B0B3", rx=3),
                 # 瓦斯爐
                 rect(stove_x, top - 14, 160, 16, "#3F4447", "#2F3336", 2, 4),
                 ellipse(stove_x + 42, top - 14, 26, 6, "#2F3336"), ellipse(stove_x + 118, top - 14, 26, 6, "#2F3336"),
                 rect(stove_x + 10, top + 4, 140, 10, "#5B6166", rx=3),
                 # 檯面上的東西（每一局都一樣）
                 path(f"M{x2 - 74} {top} v-30 q0 -14 14 -14 h40 q14 0 14 14 v30z", "#D9DDDF", "#AEB4B7", 2))   # 電鍋


def big_fridge(x, y, w=150, bottom=732):
    return group("item-bigfridge", shadow(x + w / 2, bottom + 2, w / 2 + 10, 8),
                 rect(x, y, w, bottom - y, "#E9EEEE", "#B9C1C2", 2, 10),
                 line(x, y + (bottom - y) * .38, x + w, y + (bottom - y) * .38, "#B9C1C2", 2),
                 rect(x + 14, y + 40, 6, 60, "#9EA5A2", rx=3), rect(x + 14, y + (bottom - y) * .42, 6, 90, "#9EA5A2", rx=3))


def dining_table():
    chair = lambda cx: group("chair", rect(cx - 50, 650, 100, 110, "#B08A64", "#8E6B48", 2, 10),
                             rect(cx - 40, 664, 80, 12, "#C29D77", rx=5))
    return group("item-dining", *[chair(cx) for cx in (900, 1080)],
                 shadow(1000, 892, 300, 14),
                 poly([(760, 760), (1240, 760), (1290, 812), (710, 812)], "#C7A37C", "#A98560", 2),
                 rect(710, 812, 580, 18, "#B48F69", "#A98560", 2),
                 rect(740, 830, 16, 70, "#8C6E50"), rect(1244, 830, 16, 70, "#8C6E50"),
                 ellipse(1000, 786, 46, 10, "#FFFFFF", ' opacity=".7"'))


def sofa():
    return group("item-sofa", shadow(150, 892, 220, 14),
                 rect(-40, 690, 380, 130, "#8FA9A0", "#728C83", 2, 22),
                 rect(-20, 700, 160, 70, "#A2BBB2", rx=16), rect(160, 700, 160, 70, "#A2BBB2", rx=16),
                 rect(-40, 800, 380, 100, "#7F988F", "#728C83", 2, 10),
                 rect(300, 710, 70, 190, "#86A096", "#728C83", 2, 18))


def kitchen_svg(building):
    """客廳（沙發、餐桌、飲水機）＋開放式廚房，左邊落地門通後陽台（洗衣機、熱水器）。"""
    parts = [shell("url(#g-wall)", "#E3D9C9", "#F5F0E8", FLOOR_FILL["tile"]), floor_pattern("tile", "kfloor"),
             ceiling_light(800, 84), ceiling_light(1160, 84), switch(600, 420), outlet(640, 690),
             circle(1160, 30, 14, "#F7F7F4", "#C9CBC8", 2),                                      # 住警器
             balcony_door(270, 540, 214, 732), dispenser(562, 470),
             kitchen_counter(670, 1200), big_fridge(1210, 300), dining_table(), sofa()]
    return svg(f"{LISTINGS[building]['title']}・客廳廚房", "".join(parts))


# ---------- 街景 ----------
SVP = (800, 470)            # 街道消失點


def street_base(narrow=True):
    road_l, road_r = (560, 1040) if narrow else (300, 1300)
    parts = [rect(0, 0, W, H, "url(#g-sky)"),
             ellipse(300, 120, 120, 26, "#FFFFFF", ' opacity=".8"'), ellipse(380, 104, 70, 20, "#FFFFFF", ' opacity=".7"'),
             ellipse(1250, 90, 150, 28, "#FFFFFF", ' opacity=".75"'), ellipse(1150, 76, 80, 22, "#FFFFFF", ' opacity=".6"'),
             poly([(0, H), (road_l, H), (SVP[0] - 40, SVP[1]), (SVP[0] - 60, SVP[1])], "url(#g-walk)"),   # 左側人行／騎樓
             poly([(road_l, H), (road_r, H), (SVP[0] + 40, SVP[1]), (SVP[0] - 40, SVP[1])], "url(#g-road)"),  # 路面
             poly([(road_r, H), (W, H), (SVP[0] + 60, SVP[1]), (SVP[0] + 40, SVP[1])], "url(#g-walk)")]
    # 人行道磚縫（往消失點收斂）與路緣
    for side, edge in ((-1, road_l), (1, road_r)):
        outer = 0 if side < 0 else W
        for k in range(1, 6):
            x0 = edge + (outer - edge) * k / 6
            parts.append(line(x0, H, SVP[0] + side * (40 + 20 * k / 6), SVP[1], "#00000014", 2))
        parts.append(poly([(edge - side * 14, H), (edge + side * 6, H), (SVP[0] + side * 41, SVP[1]),
                           (SVP[0] + side * 39, SVP[1])], "#E9E4DA"))
        parts.append(line(edge - side * 34, H, SVP[0] + side * 37, SVP[1], "#F5F3EC", 4))        # 路邊白線
    # 路面的補丁、水溝蓋、人孔蓋
    parts += [poly([(700, 760), (860, 752), (880, 800), (690, 812)], "#00000010"),
              poly([(760, 600), (840, 596), (846, 620), (756, 626)], "#00000012"),
              ellipse(860, 700, 46, 12, "#6E7376", ' stroke="#5A5F62" stroke-width="2"'),
              ellipse(860, 700, 30, 7, "none", ' stroke="#5A5F62" stroke-width="2"'),
              poly([(road_r - 70, 880), (road_r - 18, 880), (road_r - 26, 848), (road_r - 72, 848)], "#5D6366")]
    parts += [line(road_r - 70 + k * 9, 848, road_r - 66 + k * 9, 880, "#3F4447", 2) for k in range(6)]
    if not narrow:
        parts += [poly([(800 - 8, H), (800 + 8, H), (801, SVP[1]), (799, SVP[1])], "#F2EEE2")]
    return parts


def _facade_frame(side, near, far):
    """立面四邊形的座標函式：P(u, v)，u 0＝靠近畫面邊緣、1＝靠近消失點方向；v 0＝地面、1＝屋頂。"""
    def edge(f):
        x = SVP[0] + ((0 if side == "left" else W) - SVP[0]) * f
        return x, SVP[1] + (H - SVP[1]) * f, SVP[1] - (SVP[1] + 40) * f
    xn, gn, tn = edge(far)       # 畫面邊緣那一側（比較大）
    xf, gf, tf = edge(near)      # 消失點那一側
    def P(u, v):
        g = gn + (gf - gn) * u
        top = tn + (tf - tn) * u
        return xn + (xf - xn) * u, g + (top - g) * v
    return P


def _quad(P, u1, u2, v1, v2, fill, stroke=None, sw=1):
    return poly([P(u1, v1), P(u1, v2), P(u2, v2), P(u2, v1)], fill, stroke, sw)


SIGN_COLORS = ["#C8453A", "#2F6E9E", "#E6A93B", "#3E8E5E", "#7B5EA7"]


def facade(side, near, far, color, floors=4, shop=None, seed=0):
    """路邊的建物立面（near、far：0＝消失點，1＝畫面邊緣），含鐵窗、冷氣室外機、陽台欄杆、騎樓、直立招牌、水塔。"""
    P = _facade_frame(side, near, far)
    fl = 1 / floors
    parts = [_quad(P, 0, 1, 0, 1, color, "#00000026", 1),
             _quad(P, 0, 1, .97, 1, "#00000018")]                                         # 女兒牆
    for k in range(1, floors):
        parts.append(_quad(P, 0, 1, k * fl - .008, k * fl + .008, "#00000014"))           # 樓板線
        for i, (u1, u2) in enumerate(((.1, .4), (.55, .85))):
            v1, v2 = (k + .28) * fl, (k + .78) * fl
            parts.append(_quad(P, u1, u2, v1, v2, "#9FB7C4", "#5E676C", 1))                # 玻璃
            parts.append(_quad(P, u1, u2, v1, v2, "url(#g-glass)"))
            parts += [line(*P(u1 + (u2 - u1) * s, v1), *P(u1 + (u2 - u1) * s, v2), "#4F575C", 1)
                      for s in (.2, .4, .6, .8)]                                           # 鐵窗直條
            parts.append(line(*P(u1, (v1 + v2) / 2), *P(u2, (v1 + v2) / 2), "#4F575C", 1))
            parts.append(_quad(P, u1 - .01, u2 + .01, v2, v2 + .025 * fl, "#7E8589"))   # 鐵窗頂
            if (k + i + seed) % 3 == 0:                                                     # 冷氣室外機
                parts.append(_quad(P, u2 - .12, u2, v1 - .14 * fl, v1 - .02 * fl, "#E4E6E3", "#9AA1A5", 1))
                parts += [line(*P(u2 - .11 + s * .1, v1 - .12 * fl), *P(u2 - .11 + s * .1, v1 - .04 * fl), "#A9B0B3", 1)
                          for s in (.2, .5, .8)]
        if (k + seed) % 2 == 1:                                                              # 陽台欄杆
            parts.append(_quad(P, .02, .98, k * fl + .01, k * fl + .2 * fl, "#00000010"))
            parts += [line(*P(u, k * fl + .01), *P(u, k * fl + .2 * fl), "#00000030", 1) for u in
                      [j / 24 for j in range(1, 24)]]
    # 一樓：騎樓（深色內部、柱子、鐵捲門或店面）
    parts.append(_quad(P, 0, 1, 0, fl, "#5E5A55"))
    parts.append(_quad(P, 0, 1, 0, fl * .88, shop or "#8F8A82"))
    if not shop:
        parts += [line(*P(0, fl * .88 * s), *P(1, fl * .88 * s), "#7A766F", 1) for s in [j / 10 for j in range(1, 10)]]
    for u in (0, .32, .64, .96):                                                             # 騎樓柱
        parts.append(_quad(P, u, u + .04, 0, fl, "#D9D0C1", "#00000022", 1))
    # 直立招牌（正對畫面，掛在柱子外側）
    for j, u in enumerate((.18, .5, .8)):
        x, y_top = P(u, fl * 2.6)
        _, y_bot = P(u, fl * 1.15)
        h = y_bot - y_top
        w = max(10, h * .26)
        c = SIGN_COLORS[(j + seed) % len(SIGN_COLORS)]
        parts.append(rect(x - w / 2, y_top, w, h, c, "#00000033", 1, 2))
        parts.append(rect(x - w / 2 + w * .18, y_top + h * .06, w * .64, h * .88, "#FFFFFF", extra=' opacity=".18"'))
        parts += [rect(x - w * .22, y_top + h * (.12 + s * .2), w * .44, h * .1, "#FFFFFF", extra=' opacity=".85"')
                  for s in range(4)]                                                         # 字的色塊（不寫字）
    return "".join(parts)


def pole_and_wires():
    return group("pole",
                 poly([(1436, 830), (1464, 830), (1458, 110), (1442, 110)], "#9A9C95", "#7E807A", 2),       # 水泥電線桿
                 rect(1392, 160, 116, 12, "#7E807A", rx=3), rect(1410, 220, 80, 10, "#7E807A", rx=3),
                 *[rect(x, 146, 8, 16, "#E9E4DA", "#A9A399", 1, 2) for x in (1398, 1424, 1470, 1496)],       # 礙子
                 rect(1466, 240, 46, 70, "#8E9499", "#6F767B", 2, 8),                                        # 變壓器
                 line(1489, 240, 1489, 222, "#3F4447", 2),
                 rect(1436, 600, 28, 60, "#E6C84B", extra=' opacity=".9"'),                                  # 黃黑警示
                 *[rect(1436, 606 + k * 14, 28, 6, "#3F4447") for k in range(4)],
                 path("M1402 154 Q 1100 300 800 330", stroke="#3F4447", sw=2),
                 path("M1428 154 Q 1000 330 600 320", stroke="#3F4447", sw=2),
                 path("M1474 154 Q 1200 260 960 300", stroke="#3F4447", sw=2),
                 path("M1398 160 Q 600 300 0 230", stroke="#3F4447", sw=2),
                 path("M1416 226 Q 900 380 0 330", stroke="#3F4447", sw=3))


def scooter(x, y, color="#C9564A", flip=False, s=1.0):
    """機車側面（車頭朝右；flip 朝左）。(x, y) 是兩輪中間的地面。"""
    t = f' transform="translate({x},{y}) scale({-s if flip else s},{s})"'
    def wheel(cx):
        return (circle(cx, -28, 28, "#2F3336") + circle(cx, -28, 16, "#B8BEC2", "#8E959A", 2) +
                circle(cx, -28, 6, "#5F686C") + "".join(line(cx, -28, cx + 14 * dx, -28 + 14 * dy, "#8E959A", 2)
                                                         for dx, dy in ((1, 0), (-.5, .87), (-.5, -.87))))
    return (f'<g class="scooter"{t}>' + ellipse(0, 0, 120, 10, "#000", ' opacity=".16"') +
            rect(-122, -48, 66, 12, "#A9B0B3", "#7E868A", 1, 6) +                                  # 排氣管
            wheel(-70) + wheel(72) +
            path("M-112 -44 Q -118 -96 -60 -100 L14 -100 Q 30 -98 30 -78 L 26 -56 L-24 -50 Q -70 -46 -112 -44 Z",
                 color, "#00000033", 2) +                                                          # 後車殼
            path("M-104 -58 Q -60 -66 -10 -62", stroke="#FFFFFF", sw=3, extra=' opacity=".45"') +
            rect(-24, -58, 64, 10, "#4A4F52", rx=3) +                                               # 踏板
            path("M30 -52 L 48 -128 Q 54 -146 72 -142 L 82 -138 Q 70 -96 76 -62 L 66 -48 Z", color, "#00000033", 2) +   # 前擋板
            path("M44 -48 Q 72 -80 100 -48", stroke=color, sw=9) +                                  # 前土除
            line(74, -130, 72, -30, "#5F686C", 6) +                                                 # 前叉
            path("M-104 -100 Q -100 -118 -66 -118 L 6 -116 Q 22 -114 20 -100 Z", "#2F3336") +       # 座墊
            rect(-122, -84, 12, 14, "#D9483B", rx=3) +                                              # 尾燈
            line(60, -146, 98, -154, "#3F4447", 6) + rect(92, -160, 20, 10, "#2F3336", rx=4) +       # 把手
            line(82, -152, 90, -186, "#5F686C", 3) + ellipse(92, -190, 10, 7, "#BFD6E6", ' stroke="#5F686C" stroke-width="2"') +
            ellipse(86, -120, 10, 8, "#FFF3C4", ' stroke="#B9AE8A" stroke-width="2"') +              # 大燈
            "</g>")


def plant(x, y, s=1.0):
    return (rect(x - 24 * s, y - 40 * s, 48 * s, 40 * s, "#B9774F", "#97603F", 2, 4) +
            circle(x, y - 70 * s, 38 * s, "#7FA37A") + circle(x - 26 * s, y - 56 * s, 26 * s, "#6E9469") +
            circle(x + 26 * s, y - 56 * s, 26 * s, "#8CB287"))


def car_rear(cx, bottom, w, color="#5C7FA3"):
    """汽車背面（往前開、背對我們）。cx：中心 x；bottom：輪胎底部 y；w：車寬。"""
    h = w * .62
    x, y = cx - w / 2, bottom - h
    return group("car",
                 ellipse(cx, bottom, w * .56, w * .05, "#000", ' opacity=".2"'),
                 rect(x + w * .08, bottom - w * .14, w * .16, w * .14, "#2F3336", rx=w * .03),          # 輪胎
                 rect(x + w * .76, bottom - w * .14, w * .16, w * .14, "#2F3336", rx=w * .03),
                 path(f"M{x + w * .14} {y + h * .42} Q {x + w * .2} {y} {cx} {y} Q {x + w * .8} {y} {x + w * .86} {y + h * .42} Z",
                      color, "#00000033", 2),                                                           # 車頂
                 path(f"M{x + w * .22} {y + h * .4} Q {x + w * .27} {y + h * .1} {cx} {y + h * .1} "
                      f"Q {x + w * .73} {y + h * .1} {x + w * .78} {y + h * .4} Z", "#3E4F5C"),           # 後擋風玻璃
                 path(f"M{x + w * .3} {y + h * .34} L {x + w * .42} {y + h * .14}", stroke="#FFFFFF", sw=3,
                      extra=' opacity=".35"'),
                 rect(x, y + h * .4, w, h * .46, color, "#00000033", 2, w * .06),                       # 車身
                 rect(x + w * .04, y + h * .5, w * .2, h * .12, "#D9483B", "#A9362C", 1, 4),            # 尾燈
                 rect(x + w * .76, y + h * .5, w * .2, h * .12, "#D9483B", "#A9362C", 1, 4),
                 rect(cx - w * .14, y + h * .58, w * .28, h * .14, "#F4F1EA", "#7E868A", 1, 3),          # 車牌（不寫字）
                 *[rect(cx - w * .1 + k * w * .06, y + h * .63, w * .04, h * .04, "#5F686C") for k in range(4)],
                 rect(x + w * .02, y + h * .8, w * .96, h * .08, "#3F4447", rx=4))                       # 保險桿


def bus_rear(cx, bottom, w, color="#3E8E5E"):
    """公車背面。"""
    h = w * 1.0
    x, y = cx - w / 2, bottom - h
    return group("bus",
                 ellipse(cx, bottom, w * .56, w * .05, "#000", ' opacity=".2"'),
                 rect(x + w * .1, bottom - w * .12, w * .18, w * .12, "#2F3336", rx=4),
                 rect(x + w * .72, bottom - w * .12, w * .18, w * .12, "#2F3336", rx=4),
                 rect(x, y, w, h * .9, "#F2F0EA", "#00000033", 2, w * .05),
                 rect(x, y + h * .5, w, h * .4, color, rx=w * .05),
                 rect(x + w * .1, y + h * .08, w * .8, h * .3, "#3E4F5C", rx=w * .03),                    # 後窗
                 rect(x + w * .1, y + h * .02, w * .8, h * .05, "#2F3336", rx=3),                         # 路線看板
                 *[rect(x + w * (.14 + k * .14), y + h * .03, w * .08, h * .03, "#F2A93B") for k in range(5)],
                 rect(x + w * .06, y + h * .56, w * .12, h * .1, "#D9483B", rx=3),
                 rect(x + w * .82, y + h * .56, w * .12, h * .1, "#D9483B", rx=3),
                 rect(cx - w * .14, y + h * .7, w * .28, h * .09, "#F4F1EA", "#7E868A", 1, 3),
                 rect(x, y + h * .84, w, h * .06, "#3F4447", rx=4))


def traffic_light(x, y):
    return group("traffic-light", rect(x - 7, y, 14, 420, "#5B5F63"),
                 rect(x - 4, y + 10, 150, 10, "#5B5F63"),
                 rect(x + 80, y - 10, 110, 44, "#2F3336", rx=8),
                 circle(x + 100, y + 12, 12, "#C8453A"), circle(x + 135, y + 12, 12, "#4A4F52"), circle(x + 170, y + 12, 12, "#4A4F52"))


def construction_site():
    """工地：施工中的大樓骨架（一半包著綠色安全網）、塔式起重機、沿著人行道的施工圍籬。"""
    parts = []
    # 大樓骨架（正對畫面，在圍籬後面）
    bx, by, bw, bh, floors = 960, 150, 520, 470, 7
    parts.append(rect(bx, by, bw, bh, "#6B6E70"))
    fh = bh / floors
    for k in range(floors + 1):
        parts.append(rect(bx - 6, by + k * fh - 8, bw + 12, 14, "#C9C5BB", "#A9A399", 1))                # 樓板
    for c in range(6):
        parts.append(rect(bx + c * (bw - 22) / 5, by, 22, bh, "#BDB9AF", "#A09B91", 1))                   # 柱子
    parts += [line(bx, by + k * fh + 20, bx + bw, by + k * fh + 20, "#8A8C86", 2) for k in range(floors)]  # 鋼筋
    # 鷹架與安全網（右半邊）
    nx = bx + bw * .45
    parts.append(rect(nx, by - 20, bx + bw - nx + 20, bh + 20, "#4F8A63", extra=' opacity=".6"'))
    parts += [line(nx + k, by - 20, nx + k, by + bh, "#3B6B4B", 2) for k in range(0, int(bx + bw - nx) + 21, 36)]
    parts += [line(nx, by - 20 + k, bx + bw + 20, by - 20 + k, "#3B6B4B", 2) for k in range(0, bh + 21, 34)]
    parts += [line(nx - 14, by - 30, nx - 14, by + bh, "#8A8C86", 4), line(nx - 34, by - 30, nx - 34, by + bh, "#8A8C86", 4)]
    parts += [line(nx - 34, by + k * fh, nx - 14, by + k * fh + fh, "#8A8C86", 2) for k in range(floors)]
    # 塔式起重機
    mx, top = 1220, 40
    parts += [line(mx, top, mx, by + 40, "#E6C84B", 5), line(mx + 30, top, mx + 30, by + 40, "#E6C84B", 5)]
    parts += [line(mx, top + k, mx + 30, top + k + 22, "#D9B93A", 2) for k in range(0, by - top + 20, 22)]
    jy = top
    parts += [line(760, jy, 1560, jy, "#E6C84B", 6), line(760, jy + 22, 1250, jy + 22, "#E6C84B", 4)]
    parts += [line(760 + k, jy + 22, 760 + k + 22, jy, "#D9B93A", 2) for k in range(0, 480, 22)]
    parts += [rect(1470, jy + 2, 80, 46, "#7E807A", "#5F625E", 2),                                        # 配重
              path(f"M{mx + 15} {jy - 50} L 900 {jy} M{mx + 15} {jy - 50} L 1500 {jy}", stroke="#5B5F63", sw=2),
              poly([(mx, jy), (mx + 30, jy), (mx + 15, jy - 52)], "#E6C84B", "#C9A93A", 2),
              rect(mx + 32, jy + 8, 40, 34, "#F2F0EA", "#A9A399", 2, 4), rect(mx + 38, jy + 14, 28, 16, "#9FB7C4"),
              rect(900, jy + 4, 30, 12, "#5B5F63", rx=2),                                                      # 吊車小車
              line(915, jy + 16, 915, 230, "#3F4447", 2), path("M907 230 q8 18 16 0", stroke="#3F4447", sw=3),
              rect(860, 236, 110, 12, "#B8443C"), rect(866, 250, 100, 10, "#9E3329")]                        # 吊著的鋼梁
    # 施工圍籬（沿著右側人行道，透視）
    P = _facade_frame("right", .5, 1.0)
    for j in range(9):
        u1, u2 = j / 9, (j + 1) / 9 - .004
        parts.append(_quad(P, u1, u2, 0, .2, "#F2F4F3", "#A9B6BA", 1))
        parts.append(_quad(P, u1, u2, 0, .035, "#3E8E5E"))
        parts.append(_quad(P, u1, u2, .175, .2, "#2F6E9E"))
        if j % 3 == 1:                                                                                       # 安全標誌（無文字）
            cx, cy = P((u1 + u2) / 2, .11)
            r = abs(P((u1 + u2) / 2, .2)[1] - P((u1 + u2) / 2, 0)[1]) * .16
            parts.append(poly([(cx, cy - r), (cx + r, cy + r * .8), (cx - r, cy + r * .8)], "#E6C84B", "#3F4447", 2))
        x, y = P(u1, .2)
        parts.append(circle(x, y - 6, 5, "#F2A93B"))                                                         # 警示燈
    g1, g2 = 5 / 9, 6 / 9                                                                                    # 工地大門
    parts.append(_quad(P, g1, g2, 0, .19, "#8A8C86", "#6F726E", 1))
    parts += [line(*P(g1 + (g2 - g1) * s, 0), *P(g1 + (g2 - g1) * s, .19), "#6F726E", 2) for s in (.25, .5, .75)]
    parts += [poly([(1210, 820), (1236, 760), (1262, 820)], "#F28C38", "#C96A20", 2),                       # 三角錐
              rect(1206, 816, 60, 8, "#3F4447", rx=2), rect(1222, 784, 28, 8, "#FFFFFF")]
    return group("landmark-construction", *parts)


def parking_stalls():
    """右邊人行道上畫白線的機車停車格（每一種街景都一樣，熱區「看機車停車格」）：後緣、前緣與分隔線。"""
    x, y, w, h = PARKING_BOX
    back_l, back_r, front_l, front_r = x + 40, x + w - 6, x + 4, x + w
    parts = [poly([(back_l, y + 8), (back_r, y + 8), (front_r, y + h - 4), (front_l, y + h - 4)], "#00000010"),
             line(back_l, y + 8, back_r, y + 8, "#F7F5EE", 6), line(front_l, y + h - 4, front_r, y + h - 4, "#F7F5EE", 6)]
    for k in range(6):
        t = k / 5
        parts.append(line(back_l + (back_r - back_l) * t, y + 8, front_l + (front_r - front_l) * t, y + h - 4, "#F7F5EE", 6))
    return group("item-parking", *parts)


def street_svg(key):
    narrow = key != "street_main_road"
    parts = street_base(narrow) + [parking_stalls()]     # 機車格畫在地面上，植物、桌椅、機車蓋在上面
    parts += [facade("left", .0, .45, "#E2D6C2", seed=1), facade("left", .45, 1.0, "#D9CDBB", 4, seed=2),
              facade("right", .0, .5, "#D5D9D2", seed=3)]
    if key != "street_construction":
        parts.append(facade("right", .5, 1.0, "#E6DCCB", 4, seed=4))
    if key == "street_railway":
        parts.append(group("landmark-railway",
                           rect(560, 452, 480, 30, "#7B6E61"),
                           *[line(560, y, 1040, y, "#4A4E51", 4) for y in (458, 476)],
                           rect(620, 300, 12, 170, "#F4F1EA", "#3F4447", 2),
                           path("M606 300 l40 40 m0 -40 l-40 40", stroke="#E6C84B", sw=8),
                           circle(610, 360, 10, "#C8453A"), circle(642, 360, 10, "#C8453A"),
                           *[rect(632 + i * 40, 410, 40, 12, "#C8453A" if i % 2 == 0 else "#F4F1EA") for i in range(8)],
                           rect(940, 300, 12, 170, "#F4F1EA", "#3F4447", 2),
                           *[rect(640 + i * 40, 290, 4, 160, "#6C6F70") for i in (0, 8)],
                           path("M560 300 L1040 300", stroke="#3F4447", sw=3)))
    elif key == "street_breakfast":
        scallops = "".join(f"q20 26 40 0 " for _ in range(9))
        parts.append(group("landmark-breakfast",
                           rect(10, 470, 380, 360, "#F1E6D3", "#C9B89C", 2),                       # 店面
                           rect(30, 560, 340, 270, "#5E5148"),                                      # 開著的店內
                           path(f"M0 470 h400 v60 {scallops.replace('q20 26 40 0', 'q-22 26 -44 0')}z", "#E59A4A",
                                "#C67E33", 2),
                           *[rect(18 + i * 88, 470, 44, 60, "#F4EEE2") for i in range(5)],
                           rect(40, 680, 320, 90, "#D9D2C5", "#B9B1A2", 2),                         # 櫃台
                           rect(70, 664, 200, 20, "#5F686C", rx=4),                                 # 煎台
                           rect(290, 600, 60, 64, "#E8E4DC", "#B9B1A2", 2, 4),                      # 保溫箱
                           path("M110 650 q10 -30 0 -60 M160 650 q10 -30 0 -60 M210 650 q10 -30 0 -60",
                                stroke="#FFFFFF", sw=4, extra=' opacity=".7"'),
                           *[group("stool", rect(430 + i * 70, 790, 46, 12, "#D9534A", rx=4),
                                   rect(438 + i * 70, 800, 6, 46, "#B8443C"), rect(462 + i * 70, 800, 6, 46, "#B8443C"))
                             for i in range(2)]))
    elif key == "street_night_market":
        parts.append(group("landmark-stirfry",
                           path("M1000 470 Q 1200 420 1600 380", stroke="#5B5F63", sw=2),
                           *[circle(1040 + i * 60, 465 - i * 9, 8, "#F6D77A") for i in range(10)],
                           *[group("table", ellipse(1140 + i * 150, 760 - i * 30, 70, 18, "#E9E4DA", ' stroke="#B9B1A2" stroke-width="2"'),
                                   rect(1136 + i * 150, 770 - i * 30, 8, 60, "#B9B1A2")) for i in range(3)],
                           *[rect(1080 + i * 76, 820 - (i % 3) * 20, 40, 14, "#D9534A", rx=4) for i in range(6)],
                           *[rect(1090 + i * 76, 834 - (i % 3) * 20, 20, 36, "#B8443C") for i in range(6)],
                           rect(1460, 640, 90, 160, "#9FB0B8", "#7E8F96", 2, 10),                      # 瓦斯桶
                           ellipse(1340, 860, 60, 26, "#4E5357"), ellipse(1410, 870, 44, 20, "#3F4447")))      # 垃圾袋
    elif key == "street_temple":
        parts.append(group("landmark-temple",
                           rect(680, 330, 240, 140, "#C8453A", "#9E3329", 2),
                           path("M650 336 Q 800 290 950 336 L960 316 Q 800 262 640 316 Z", "#7C8E6E", "#5D6C52", 2),
                           path("M640 316 q-14 -30 -30 -34 M960 316 q14 -30 30 -34", stroke="#7C8E6E", sw=8),
                           circle(800, 270, 12, "#E6C84B"),
                           rect(760, 380, 80, 90, "#7A2E26"),
                           circle(700, 360, 16, "#E64B3C"), circle(900, 360, 16, "#E64B3C"),
                           path("M770 520 h60 l-10 40 h-40 z", "#8B7A4A", "#6B5D38", 2),               # 香爐
                           path("M790 520 v-24 M800 520 v-30 M810 520 v-22", stroke="#7A2E26", sw=3)))
    elif key == "street_construction":
        parts.append(construction_site())
    elif key == "street_main_road":
        parts.append(group("landmark-road",
                           *[poly([(800 + k * 260 - 6, H), (800 + k * 260 + 6, H), (800 + k * 30, SVP[1] + 2),
                                   (800 + k * 30, SVP[1] + 2)], "#F2EEE2") for k in (-1, 1)],
                           bus_rear(1060, 690, 210, "#3E8E5E"), car_rear(640, 720, 190, "#5C7FA3"),
                           car_rear(745, 560, 90, "#E8E2D4"), car_rear(890, 548, 70, "#C9564A"),
                           traffic_light(250, 250)))
    else:   # street_quiet
        parts.append(group("landmark-quiet", plant(140, 860, 1.2), plant(330, 800), plant(1420, 820, 1.1),
                           circle(1260, 340, 70, "#7FA37A"), circle(1210, 380, 50, "#6E9469"), rect(1250, 380, 16, 120, "#8C6E50")))
    if key != "street_construction":   # 工地那一側的電線桿被圍籬和鷹架擋住
        parts.append(pole_and_wires())
    parts += [scooter(560 if key == "street_breakfast" else 230, 860, "#5C7FA3"),
              scooter(1300, 872, "#C9564A", True)]
    if key != "street_main_road":
        parts.append(scooter(470 if key != "street_breakfast" else 700, 760, "#E8E2D4", False, .7))
    return svg(f"街景・{key}", "".join(parts))


# ---------- 熱區（規格 §3）----------
# 像素座標 (x, y, w, h)，對應上面畫的位置；送到瀏覽器時換成百分比。每一棟建物固定，不隨風險版本改變。
# 熱區只框住那個東西本身（使用者回饋：範圍太大）。窗戶框下半部（窗框下緣、窗台、牆角一帶）。
WINDOW_BOX = {"large_curtain": (360, 110, 600, 430), "small": (480, 190, 300, 240),
              "plain": (380, 170, 420, 350), "iron_bars": (380, 170, 420, 350)}
AC_BOX = {"split": (975, 108, 320, 104), "window_type": (988, 116, 234, 152)}
COMMON_WASHER = {"apartment_stairs": (568, 572), "elevator_hall": (340, 572), "townhouse_stairs": (752, 572)}   # 公共洗衣機左上角
PARKING_BOX = (1150, 792, 446, 104)                             # 街景右下角的機車格
BATH_WINDOW = (262, 206, 176, 112)                             # 浴室對外窗玻璃（左牆上方，避開天花板水漬的錨點）
BATH_FAN = (712, 112, 112, 112)                                # 抽風機面板
BATH_HOTSPOTS = {"hot_water": (1100, 256, 130, 334),          # 蓮蓬頭與水龍頭
                 "check_drain": (1076, 766, 110, 64),          # 排水孔
                 "check_water": (540, 484, 240, 96)}           # 洗手台
# 房間家具（每一棟都有床、書桌、衣櫃）；大落地窗的熱區比較高，床和書桌的熱區避開它
ROOM_FURNITURE = {"open_wardrobe": (1204, 380, 140, 220),    # 衣櫃門
                  "check_bed": (250, 636, 350, 120),           # 枕頭和床墊
                  "test_signal": (990, 500, 150, 80)}          # 書桌桌面（坐下來用手機測網速）
KNOCK_BOX = (104, 262, 100, 540)                               # 房門與旁邊的隔間牆
COMMON_HOTSPOTS = {
    "apartment_stairs": {"check_hallway": (290, 596, 220, 150), "check_meter": (540, 290, 100, 130),
                         "check_trash": (690, 596, 100, 150), "check_fire": (1298, 614, 60, 114)},
    "elevator_hall": {"check_hallway": (286, 286, 238, 188), "check_meter": (1090, 290, 100, 130),
                      "check_trash": (988, 596, 104, 150), "check_fire": (1298, 534, 60, 114)},
    "townhouse_stairs": {"check_hallway": (240, 596, 180, 150), "check_meter": (750, 310, 100, 130),
                         "check_trash": (1168, 596, 104, 150), "check_fire": (1288, 614, 60, 114)},
}
KITCHEN_HOTSPOTS = {"family_kitchen": {"check_laundry": (296, 330, 240, 400),     # 後陽台的熱水器與洗衣機
                                        "check_dispenser": (556, 462, 90, 272),     # 飲水機
                                        "check_kitchen": (700, 520, 220, 200)}}     # 水槽與下面的櫃子
TOOL_ACTIONS = ["listen", "read_contract", "electric_bill"]   # 不綁在圖上，以場景上方的按鈕呈現
STREET_ACTION = "walk_around"                                  # 街景分頁「還沒下樓看」裡的按鈕


def bath_vent_box(building):
    """「開抽風機、聞聞味道」的位置：有抽風機就框抽風機（含開關），沒有就框對外窗。"""
    bath = SCENES[building]["bathroom"]
    if bath["fan"]:
        x, y, w, h = BATH_FAN
        return (x - 8, y - 8, w + 66, h + 18)
    x, y, w, h = BATH_WINDOW
    return (x - 16, y - 16, w + 32, h + 32)


def hotspot_boxes(building):
    """{場景: {動作: (x, y, w, h) 像素}}"""
    scene = SCENES[building]
    gx, gy, gw, gh = WINDOW_GLASS[scene["room"]["window"]]
    lower = (gx - 20, gy + gh * .45, gw + 40, gh * .55 + 16)        # 窗戶下半部、窗框下緣與窗台
    room = {"check_walls": tuple(round(v) for v in lower), "knock_wall": KNOCK_BOX,
            "test_ac": AC_BOX[scene["room"]["ac"]], **ROOM_FURNITURE}
    upper = (gx, gy - 10, gw, gh * .45 - 4)                          # 窗戶上半部：打開窗戶
    room["open_window"] = tuple(round(v) for v in upper)
    common = dict(COMMON_HOTSPOTS[scene["common"]])
    if not scene.get("kitchen"):                                      # 家庭式的洗衣機在後陽台（廚房場景）
        wx, wy = COMMON_WASHER[scene["common"]]
        common["check_washer"] = (wx - 6, wy - 6, 122, 172)
    out = {"room": room, "bathroom": {**BATH_HOTSPOTS, "check_vent": bath_vent_box(building)},
           "common": common, "street": {"check_parking": PARKING_BOX}}
    if scene.get("kitchen"):
        out["kitchen"] = dict(KITCHEN_HOTSPOTS[scene["kitchen"]])
    return out


def hotspots(building):
    """送到瀏覽器的熱區（百分比座標）。"""
    return [{"id": action, "scene": scene, "x": round(x * 100 / W, 2), "y": round(y * 100 / H, 2),
             "w": round(w * 100 / W, 2), "h": round(h * 100 / H, 2)}
            for scene, boxes in hotspot_boxes(building).items() for action, (x, y, w, h) in boxes.items()]


# ---------- 狀態圖層的錨點（規格 §4）----------
WINDOW_GLASS = {"large_curtain": (380, 130, 560, 400), "small": (500, 210, 260, 200),
                "plain": (400, 190, 380, 290), "iron_bars": (400, 190, 380, 290)}
AC_LABEL = {"split": (1176, 132, 70, 44), "window_type": (1090, 208, 54, 40)}
LEFT_DOOR = (122, 250, 84, 520)
COMMON_ANCHORS = {
    "apartment_stairs": {"utility": (540, 290, 100, 130), "hallway": (300, 520, 200, 90),
                         "hallway_floor": (270, 736, 280, 70), "door": LEFT_DOOR,
                         "mailbox": (282, 292, 226, 124), "trash": (670, 596, 140, 150)},
    "elevator_hall": {"utility": (1090, 290, 100, 130), "hallway": (1120, 520, 180, 90),
                      "hallway_floor": (1060, 736, 280, 70), "door": LEFT_DOOR,
                      "mailbox": (292, 292, 226, 178), "trash": (930, 660, 220, 82)},
    "townhouse_stairs": {"utility": (750, 310, 100, 130), "hallway": (250, 520, 160, 90),
                         "hallway_floor": (230, 736, 260, 70), "door": (548, 296, 44, 440),
                         "mailbox": (360, 380, 110, 64), "trash": (1110, 660, 220, 90)},
}

KITCHEN_ANCHORS = {"family_kitchen": {"kitchen_counter": (880, 500, 120, 64),     # 水槽和瓦斯爐之間的檯面
                                      "kitchen_cabinet": (714, 598, 90, 128)}}    # 水槽下的櫃門


def anchor_pixels(building):
    """{錨點: (場景, (x, y, w, h) 像素)}；每一棟建物固定。"""
    scene = SCENES[building]
    style = scene["room"]["window"]
    x, y, w, h = WINDOW_GLASS[style]
    sill = (x, y + h - 34, w, 34) if style == "large_curtain" else (x - 24, y + h + 4, w + 48, 34)
    back = (1030, 300, 140, 120) if style == "large_curtain" else (880, 300, 100, 120)
    anchors = {"window_bottom": ("room", (x - 10, y + h - 56, w + 20, 66)), "window_sill": ("room", sill),
               "wall_corner": ("room", (1274, 90, 100, 146)), "wall_back": ("room", back),
               "ac": ("room", AC_LABEL[scene["room"]["ac"]]), "desk": ("room", (1116, 506, 60, 40)),
               "bath_ceiling": ("bathroom", (380, 96, 240, 90)), "drain": ("bathroom", (1060, 760, 140, 72)),
               "bath_vent": ("bathroom", (BATH_FAN[0] - 22, BATH_FAN[1] - 14, BATH_FAN[2] + 44, BATH_FAN[3] + 30))}   # 抽風機四周
    anchors.update({name: ("common", box) for name, box in COMMON_ANCHORS[scene["common"]].items()})
    if scene.get("kitchen"):
        anchors.update({name: ("kitchen", box) for name, box in KITCHEN_ANCHORS[scene["kitchen"]].items()})
    return anchors


def _percent(box):
    x, y, w, h = box
    return {"x": round(x * 100 / W, 2), "y": round(y * 100 / H, 2), "w": round(w * 100 / W, 2), "h": round(h * 100 / H, 2)}


def anchor_boxes(building):
    """{錨點: (場景, 百分比座標)}（送到瀏覽器用）。"""
    return {name: (scene, _percent(box)) for name, (scene, box) in anchor_pixels(building).items()}


def window_box(building):
    """房間窗戶玻璃的位置（百分比），雨天在這裡畫雨絲。"""
    return _percent(WINDOW_GLASS[SCENES[building]["room"]["window"]])


# ---------- 聲音示意的來源位置（規格 §5；都在房間場景）----------
SOUND_DIRECTIONS = ("window", "wall", "ceiling", "hallway", "room")


def sound_points(building):
    """{方向: (x, y) 像素}：窗外、隔間牆（右牆）、天花板（樓上）、房門（走廊）、房間中央（一般環境聲）。"""
    x, y, w, _ = WINDOW_GLASS[SCENES[building]["room"]["window"]]
    return {"window": (x + w // 2, y + 40), "wall": (1470, 330), "ceiling": (800, 50),
            "hallway": (LEFT_DOOR[0] + LEFT_DOOR[2] // 2, 380), "room": (800, 470)}


def sound_point(building, direction):
    """百分比座標（送到瀏覽器用）。"""
    px, py = sound_points(building)[direction]
    return {"x": round(px * 100 / W, 2), "y": round(py * 100 / H, 2)}


# ---------- 狀態圖層圖片（每種一張小 SVG，前端疊在錨點上）----------
def sprite(w, h, body):
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}" '
            f'aria-hidden="true">{body}</svg>\n')


def _roach(x, y, angle):
    return (f'<g transform="translate({x},{y}) rotate({angle})">' + ellipse(0, 0, 13, 6, "#5A3A22") +
            ellipse(-12, 0, 5, 4, "#3E2716") +
            "".join(line(-4 + k * 6, -4, -8 + k * 6, -12, "#3E2716", 2) + line(-4 + k * 6, 4, -8 + k * 6, 12, "#3E2716", 2)
                    for k in range(3)) +
            line(-16, -2, -28, -10, "#3E2716", 1) + line(-16, 2, -28, 8, "#3E2716", 1) + "</g>")


OVERLAY_SPRITES = {
    "water_stain": lambda: sprite(400, 66, path("M20 40 q40 -30 90 -10 q50 -20 90 4 q60 -16 110 8 q40 4 60 20 q-80 30 -180 18 "
                                               "q-90 10 -170 -6z", "#B98A4E", extra=' opacity=".45"') +
                                 path("M60 46 q50 -14 110 -2 q60 -6 120 6", stroke="#9C6F37", sw=3, extra=' opacity=".5"')),
    "wet_stain": lambda: sprite(400, 66, path("M20 34 q60 -30 130 -6 q70 -24 140 0 q50 6 90 16 q-60 34 -190 26 q-100 4 -170 -14z",
                                             "#7E5A31", extra=' opacity=".55"') +
                               "".join(path(f"M{x} 40 q4 14 0 24", stroke="#6E8DA0", sw=4, extra=' opacity=".8"')
                                       for x in (90, 170, 250, 320)) +
                               ellipse(200, 28, 60, 6, "#FFFFFF", ' opacity=".35"')),
    "fresh_paint": lambda: sprite(100, 146, rect(6, 0, 94, 128, "#FBF7EE", extra=' opacity=".6"') +
                                 rect(6, 0, 94, 128, "url(#sheen)") +
                                 "".join(circle(12 + k * 9, 136 + (k % 3) * 3, 2, "#FFFFFF", "#D9D2C5", 1) for k in range(10)))
                    .replace("<svg ", '<svg ').replace('aria-hidden="true">', 'aria-hidden="true"><defs><linearGradient id="sheen" x1="0" y1="0" x2="1" y2="1">'
                             '<stop offset="0" stop-color="#FFFFFF" stop-opacity=".7"/><stop offset=".6" stop-color="#FFFFFF" stop-opacity="0"/>'
                             '</linearGradient></defs>'),
    "nail_holes": lambda: sprite(100, 120, "".join(circle(x, y, 3, "#6E6A64") for x, y in ((20, 30), (78, 34), (48, 90))) +
                                rect(10, 60, 26, 10, "#E9DFC9", extra=' opacity=".9" transform="rotate(-12 23 65)"') +
                                rect(64, 70, 24, 10, "#E9DFC9", extra=' opacity=".9" transform="rotate(10 76 75)"')),
    "dust": lambda: sprite(400, 34, "".join(circle(8 + k * 13, 14 + (k * 7) % 14, 2 + k % 3, "#8F8B84", extra=' opacity=".55"')
                                           for k in range(30)) + rect(0, 26, 400, 8, "#9C988F", extra=' opacity=".25"')),
    "cockroach": lambda: sprite(140, 72, rect(86, 30, 46, 30, "#D8B04A", "#A9862F", 2, 4) + rect(96, 40, 26, 8, "#7A5E1E", rx=3) +
                               _roach(30, 30, -20) + _roach(60, 52, 30) + ellipse(50, 60, 40, 8, "#5E4A2A", ' opacity=".2"')),
    "garbage_bags": lambda: sprite(220, 90, path("M10 88 q-6 -50 30 -58 l10 -14 l10 14 q36 8 30 58z", "#3F4447") +
                                  path("M80 88 q-4 -40 28 -48 l8 -12 l8 12 q30 8 26 48z", "#5B6166") +
                                  path("M140 88 q-4 -56 34 -64 l10 -14 l10 14 q30 10 24 64z", "#2F3336") +
                                  path("M60 60 l6 6 m4 -8 l4 8", stroke="#C8CDD0", sw=2)),
    "guitar_case": lambda: sprite(70, 90, path("M35 4 q10 0 10 10 v20 q16 6 16 26 q0 26 -26 26 q-26 0 -26 -26 q0 -20 16 -26 v-20 q0 -10 10 -10z",
                                                "#2F3336", "#1E2124", 2) + rect(30, 50, 10, 4, "#8C8F92", rx=2)),
    "damaged_doorframe": lambda: sprite(44, 440, path("M24 40 l-8 30 l12 24 l-10 40 l14 30 l-12 44 l8 26", stroke="#4A3E33", sw=4) +
                                       path("M18 80 l-10 6 M24 170 l12 8", stroke="#4A3E33", sw=3) +
                                       rect(10, 200, 22, 30, "#D9CBB4", extra=' opacity=".9"')),
    "uniform_note": lambda: sprite(180, 90, path("M20 86 v-40 l30 -16 h40 l30 16 v40z", "#4C7FB0", "#3A6690", 2) +
                                  path("M70 30 l10 18 l10 -18", stroke="#FFFFFF", sw=3) +
                                  rect(132, 52, 36, 26, "#FFFFFF", "#9AA1A5", 2, 3) + rect(138, 58, 12, 14, "#C9D3DA") +
                                  rect(124, 6, 52, 34, "#FFF4B8", "#D9C870", 1, 2) +
                                  "".join(line(130, y, 168, y, "#8C7F3E", 2) for y in (16, 24, 32))),
    "dog_hair": lambda: sprite(280, 70, "".join(path(f"M{x} {y} q8 -6 16 0 q6 6 14 -2", stroke="#C9A77A", sw=2)
                                               for x, y in ((30, 30), (90, 50), (150, 26), (210, 44), (120, 58))) +
                                ellipse(230, 56, 34, 10, "#D9C46A", ' opacity=".45"')),
    "notes": lambda: sprite(110, 64, rect(6, 6, 40, 34, "#FFF4B8", "#D9C870", 1, 2, ' transform="rotate(-6 26 23)"') +
                            rect(58, 14, 44, 36, "#FFE0E6", "#E0AEB9", 1, 2, ' transform="rotate(5 80 32)"') +
                            "".join(line(12, y, 40, y, "#8C7F3E", 2) for y in (16, 24, 32)) +
                            "".join(line(64, y, 96, y, "#9E6B77", 2) for y in (26, 34, 42))),
    "sub_meter": lambda: sprite(100, 130, rect(18, 20, 64, 84, "#F2F2EE", "#7E868A", 3, 6) + circle(50, 52, 20, "#FFFFFF", "#7E868A", 2) +
                                line(50, 52, 62, 42, "#C8453A", 3) + rect(30, 82, 40, 12, "#2F3336", rx=2) +
                                "".join(rect(33 + k * 9, 84, 6, 8, "#E6E6E0") for k in range(4))),
    "meter_note": lambda: sprite(100, 130, rect(8, 20, 56, 76, "#F2F2EE", "#7E868A", 3, 6) + circle(36, 50, 16, "#FFFFFF", "#7E868A", 2) +
                                 line(36, 50, 46, 42, "#C8453A", 3) +
                                 rect(54, 66, 42, 52, "#FFFDF4", "#C9C1B3", 1, 2, ' transform="rotate(6 75 92)"') +
                                 "".join(line(60, y, 90, y + 3, "#7E7466", 2) for y in (78, 88, 98))),
    "padlock": lambda: sprite(100, 130, path("M36 70 v-16 q0 -16 14 -16 q14 0 14 16 v16", stroke="#5F686C", sw=6) +
                             rect(28, 68, 44, 38, "#C9A94A", "#9A7D2E", 2, 6) + circle(50, 84, 5, "#5A4A1E") + rect(48, 86, 4, 10, "#5A4A1E")),
    "old_label": lambda: sprite(70, 44, rect(4, 4, 62, 36, "#EFE2B8", "#C2AE70", 2, 3) +
                               "".join(line(12, y, 58, y, "#8F7F48", 3) for y in (14, 22, 30))),
    "new_label": lambda: sprite(70, 44, rect(4, 4, 62, 36, "#FFFFFF", "#7FB28E", 2, 3) + rect(4, 4, 14, 36, "#7FB28E", rx=3) +
                               "".join(line(24, y, 58, y, "#6E7A74", 3) for y in (14, 22, 30))),
    "taped_remote": lambda: sprite(60, 40, rect(6, 8, 48, 26, "#F2F2EE", "#9AA1A5", 2, 6) +
                                  "".join(circle(16 + k * 10, 21, 3, "#7E868A") for k in range(3)) +
                                  rect(22, 4, 12, 34, "#E8DDA0", extra=' opacity=".85"')),
    "mold_spots": lambda: sprite(180, 140, "".join(circle(x, y, r, "#2F3A2E", extra=f' opacity="{o}"')
                                                   for x, y, r, o in ((20, 18, 6, .5), (34, 12, 4, .45), (150, 20, 7, .5),
                                                                      (164, 34, 4, .4), (14, 118, 5, .45), (28, 128, 7, .5),
                                                                      (160, 122, 6, .45), (146, 132, 4, .4), (90, 10, 3, .35),
                                                                      (8, 70, 4, .35), (172, 80, 5, .4), (100, 132, 3, .35))) +
                                 ellipse(28, 124, 26, 12, "#3E4A3B", ' opacity=".18"') +
                                 ellipse(156, 26, 24, 12, "#3E4A3B", ' opacity=".18"')),
    "grout_dark": lambda: sprite(140, 72, "".join(line(0, y, 140, y, "#3F4447", 3, ' opacity=".55"') for y in (12, 36, 60)) +
                                "".join(line(x, 0, x, 72, "#3F4447", 3, ' opacity=".55"') for x in (20, 60, 100))),
}


# ---------- 產生檔案 ----------
STREETS = [v["street"] for v in RISK_VARIANTS["surroundings"]]


def all_scenes():
    """{檔名: svg 文字}"""
    files = {}
    for building in SCENES:
        files[f"room_{building}.svg"] = room_svg(building)
        files[f"bath_{building}.svg"] = bath_svg(building)
        files[f"common_{building}.svg"] = common_svg(building)
        if SCENES[building].get("kitchen"):
            files[f"kitchen_{building}.svg"] = kitchen_svg(building)
    for street in STREETS:
        files[f"{street}.svg"] = street_svg(street)
    return files


def all_sprites():
    """{檔名: svg 文字}（狀態圖層，放在 overlays/）"""
    return {f"{kind}.svg": draw() for kind, draw in OVERLAY_SPRITES.items()}


def write_all(out_dir=OUT_DIR):
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "overlays").mkdir(exist_ok=True)
    for name, text in all_sprites().items():
        (out_dir / "overlays" / name).write_text(text, encoding="utf-8", newline="\n")
    files = all_scenes()
    for name, text in files.items():
        (out_dir / name).write_text(text, encoding="utf-8", newline="\n")
    return sorted(files)


if __name__ == "__main__":
    for name in write_all():
        print("寫入", OUT_DIR / name)
