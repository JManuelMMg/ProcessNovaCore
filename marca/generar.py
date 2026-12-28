"""Genera las piezas de marca a partir de icono-original.webp."""
import pathlib
import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageFilter

D = pathlib.Path(__file__).parent
NAVY, BLUE, CYAN, WHITE = (8, 22, 56), (21, 101, 216), (86, 214, 255), (255, 255, 255)
BOLD, REG = "C:/Windows/Fonts/bahnschrift.ttf", "C:/Windows/Fonts/segoeui.ttf"

src = np.asarray(Image.open(D / "icono-original.webp").convert("RGB"), np.float32)

# fondo blanco -> transparencia (conserva brillos); las perlas y el centro quedan solidos
a = np.clip((255 - src.min(axis=2) - 3) / 252, 0, 1)
a = np.clip(a * 1.35, 0, 1)
solid = Image.new("L", (1024, 1024), 0)
d = ImageDraw.Draw(solid)
for x, y, r in ((513, 101, 38), (233, 255, 40), (792, 255, 40), (512, 490, 34)):
    d.ellipse([x - r, y - r, x + r, y + r], fill=255)
a = np.maximum(a, np.asarray(solid.filter(ImageFilter.GaussianBlur(4)), np.float32) / 255)
safe = np.maximum(a, 1e-3)[..., None]
rgb = np.clip((src - 255 * (1 - safe)) / safe, 0, 255)
rgba = Image.fromarray(np.dstack((rgb, a * 255)).astype(np.uint8), "RGBA")
box = rgba.getchannel("A").point(lambda v: 255 if v > 10 else 0).getbbox()
cx, cy = (box[0] + box[2]) // 2, (box[1] + box[3]) // 2
h = max(box[2] - box[0], box[3] - box[1]) // 2 + 6
icon = rgba.crop((cx - h, cy - h, cx + h, cy + h))
icon.save(D / "icono-transparente.png")

# version para fondos oscuros: aros y trazos aclarados, nucleo intacto
yy, xx = np.mgrid[0:1024, 0:1024]
out_core = np.clip((np.hypot(xx - 512, yy - 490) - 185) / 50, 0, 1)[..., None]
k = 0.5 * out_core
d_rgb = rgb * (1 - k) + np.array((190, 228, 255)) * k
d_a = a * (1 - out_core[..., 0]) + np.clip(a ** 0.72 * 1.1, 0, 1) * out_core[..., 0]
dark = Image.fromarray(np.dstack((d_rgb, d_a * 255)).astype(np.uint8), "RGBA").crop((cx - h, cy - h, cx + h, cy + h))
dark.save(D / "icono-para-fondo-oscuro.png")

# version pequena: solo el nucleo de cristal, legible a 16-64 px
core = rgba.crop((512 - 215, 490 - 215, 512 + 215, 490 + 215))
m = Image.new("L", core.size, 0)
ImageDraw.Draw(m).ellipse([3, 3, 426, 426], fill=255)
base = Image.open(D / "icono-original.webp").convert("RGBA").crop((297, 275, 727, 705))
base.putalpha(m.filter(ImageFilter.GaussianBlur(1.5)))
core = base

R = Image.LANCZOS
def fit(im, s): return im.resize((s, s), R)
def paste(c, im, x, y): c.alpha_composite(im, (int(x), int(y)))

def app(size, scale, bg=WHITE, radius=0.22):
    c = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    ImageDraw.Draw(c).rounded_rectangle([0, 0, size - 1, size - 1], int(size * radius), fill=bg + (255,))
    s = int(size * scale); paste(c, fit(icon, s), (size - s) / 2, (size - s) / 2)
    return c

fit(core, 64).save(D / "favicon.png")
fit(core, 256).save(D / "favicon.ico", sizes=[(16, 16), (32, 32), (48, 48)])
app(192, 0.94).save(D / "icon-192.png")
app(512, 0.94).save(D / "icon-512.png")
app(512, 0.74, radius=0).save(D / "icon-maskable-512.png")
app(180, 0.92, radius=0).save(D / "apple-touch-icon.png")
fit(icon, 128).save(D / "logo.webp", quality=95)

def font(p, s): return ImageFont.truetype(p, s)
def word(c, x, y, size, c1, c2):
    f = font(BOLD, size); dr = ImageDraw.Draw(c)
    dr.text((x, y), "Process", font=f, fill=c1, anchor="ls")
    dr.text((x + dr.textlength("Process", font=f), y), "Nova", font=f, fill=c2, anchor="ls")
    return dr.textlength("ProcessNova", font=f)
W = int(ImageDraw.Draw(icon).textlength("ProcessNova", font=font(BOLD, 190)))

for name, c1, c2 in (("claro", NAVY, BLUE), ("oscuro", WHITE, CYAN)):
    c = Image.new("RGBA", (400 + W + 80, 400), (0, 0, 0, 0))
    paste(c, fit(dark if name == "oscuro" else icon, 360), 20, 20); word(c, 420, 265, 190, c1, c2)
    c.save(D / f"logo-horizontal-{name}.png")
    v = Image.new("RGBA", (W + 120, 1000), (0, 0, 0, 0))
    paste(v, fit(dark if name == "oscuro" else icon, 700), (v.width - 700) / 2, 20); word(v, 60, 920, 190, c1, c2)
    v.save(D / f"logo-vertical-{name}.png")

def horizontal(name, width):
    im = Image.open(D / f"logo-horizontal-{name}.png")
    return im.resize((width, int(im.height * width / im.width)), R)

def text(c, xy, s, size, color, anchor="mm"):
    ImageDraw.Draw(c).text(xy, s, font=font(REG, size), fill=color, anchor=anchor)

def radial(w, h, inner, outer):
    y, x = np.mgrid[0:h, 0:w]
    t = np.clip(np.hypot((x - w / 2) / w, (y - h / 2) / h) * 1.7, 0, 1)[..., None]
    return Image.fromarray((np.array(inner) * (1 - t) + np.array(outer) * t).astype(np.uint8)).convert("RGBA")

# compartir en redes (mismo tamano que static/img/compartir.png)
c = radial(1200, 630, WHITE, (226, 238, 255))
paste(c, fit(icon, 500), 40, 65)
word(c, 570, 320, 104, NAVY, BLUE)
text(c, (573, 385), "Caja e inventario para tu tienda", 36, NAVY, "ls")
c.convert("RGB").save(D / "compartir.png")

# publicacion cuadrada e historia
for name, w, hh in (("publicacion", 1080, 1080), ("historia", 1080, 1920)):
    c = radial(w, hh, WHITE, (220, 234, 255))
    s = 760; top = (hh - 1080) // 2 + 40
    paste(c, fit(icon, s), (w - s) / 2, top)
    ww = ImageDraw.Draw(c).textlength("ProcessNova", font=font(BOLD, 140))
    word(c, (w - ww) / 2, top + 900, 140, NAVY, BLUE)
    text(c, (w / 2, top + 975), "Caja e inventario para tu tienda", 44, NAVY)
    c.convert("RGB").save(D / f"{name}.png")

# pantalla de carga
c = radial(1080, 1920, (20, 44, 100), NAVY)
paste(c, fit(dark, 760), 160, 480)
ww = ImageDraw.Draw(c).textlength("ProcessNova", font=font(BOLD, 120))
word(c, (1080 - ww) / 2, 1430, 120, WHITE, CYAN)
c.convert("RGB").save(D / "pantalla-carga.png")

# tarjeta de presentacion 9x5 cm a 300 dpi
c = Image.new("RGBA", (1063, 591), WHITE + (255,))
paste(c, horizontal("claro", 820), 120, (591 - horizontal("claro", 820).height) // 2)
c.convert("RGB").save(D / "tarjeta-frente.png")
c = Image.new("RGBA", (1063, 591), NAVY + (255,))
paste(c, horizontal("oscuro", 560), 70, 70)
for i, t in enumerate(("[Nombre]  ·  [Puesto]", "[Teléfono]", "[Correo]", "[Sitio web]")):
    text(c, (90, 340 + i * 58), t, 34, WHITE, "ls")
c.convert("RGB").save(D / "tarjeta-reverso.png")

# hoja membretada carta a 150 dpi y encabezado de ticket
c = Image.new("RGBA", (1275, 1650), WHITE + (255,))
paste(c, horizontal("claro", 460), 80, 60)
dr = ImageDraw.Draw(c); dr.rectangle([90, 250, 1185, 254], fill=BLUE)
wm = fit(icon, 760); wm.putalpha(wm.getchannel("A").point(lambda v: v // 14)); paste(c, wm, 257, 550)
dr.rectangle([0, 1600, 1275, 1650], fill=NAVY)
c.convert("RGB").save(D / "hoja-membretada.png")
t = Image.new("L", (384, 300), 255)
g = app(220, 0.98, radius=0).convert("L"); t.paste(g, (82, 0))
dr = ImageDraw.Draw(t); dr.text((192, 262), "ProcessNova", font=font(BOLD, 52), fill=0, anchor="mm")
t.save(D / "ticket-58mm.png")

# hoja de muestra
sheet = Image.new("RGB", (2400, 1900), (203, 213, 225))
def put(name, x, y, w, h, bg=None):
    im = Image.open(D / name).convert("RGBA"); im.thumbnail((w, h), R)
    cell = Image.new("RGBA", (w, h), (bg + (255,)) if bg else (0, 0, 0, 0))
    paste(cell, im, (w - im.width) / 2, (h - im.height) / 2)
    sheet.paste(cell.convert("RGB"), (x, y), cell)
put("icono-transparente.png", 40, 40, 560, 560, WHITE)
put("icono-para-fondo-oscuro.png", 620, 40, 560, 560, NAVY)
put("logo-horizontal-claro.png", 1200, 40, 1160, 270, WHITE)
put("logo-horizontal-oscuro.png", 1200, 330, 1160, 270, NAVY)
put("compartir.png", 40, 620, 900, 473)
put("publicacion.png", 960, 620, 473, 473)
put("historia.png", 1453, 620, 266, 473)
put("pantalla-carga.png", 1739, 620, 266, 473)
put("logo-vertical-claro.png", 2025, 620, 335, 473, WHITE)
put("tarjeta-frente.png", 40, 1120, 600, 334)
put("tarjeta-reverso.png", 40, 1470, 600, 334)
put("hoja-membretada.png", 660, 1120, 530, 686)
put("ticket-58mm.png", 1210, 1120, 384, 300)
for i, (n, s) in enumerate((("icon-512.png", 300), ("icon-maskable-512.png", 300))):
    put(n, 1610 + i * 320, 1120, s, s)
put("apple-touch-icon.png", 2250, 1120, 110, 110)
for i, s in enumerate((64, 32, 16)):
    f = fit(core, s); cell = Image.new("RGB", (110, 110), WHITE); cell.paste(f, ((110 - s) // 2,) * 2, f)
    sheet.paste(cell, (1610 + i * 130, 1470))
sheet.save(D / "hoja-de-muestra.png")
