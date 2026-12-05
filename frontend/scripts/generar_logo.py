"""Genera los recursos del logo AIMA desde src/assets/aima-logo-original.jpg (uso: python scripts/generar_logo.py)."""
from PIL import Image

ORIG = "src/assets/aima-logo-original.jpg"


def a_transparente(im: Image.Image) -> Image.Image:
    """Pasa el blanco a alfa conservando el anti-aliasing (des-premultiplica contra blanco)."""
    rgb = im.convert("RGB")
    out = Image.new("RGBA", rgb.size)
    px = []
    for r, g, b in rgb.getdata():
        m = min(r, g, b)
        a = max(0.0, min(1.0, (255 - m) / 40.0))  # >= 40 de distancia al blanco: opaco
        if a <= 0.02:
            px.append((255, 255, 255, 0))
            continue
        c = [max(0, min(255, round((v - 255 * (1 - a)) / a))) for v in (r, g, b)]
        px.append((c[0], c[1], c[2], round(a * 255)))
    out.putdata(px)
    return out


im = Image.open(ORIG)
logo = a_transparente(im.crop((55, 155, 1480, 765)))
# la sombra gris queda a la izquierda (x < 640) por debajo de y = 722: se borra
sombra = Image.new("L", logo.size, 255)
sombra.paste(0, (0, 722 - 155, 640 - 55, logo.height))
logo.putalpha(Image.composite(logo.getchannel("A"), Image.new("L", logo.size, 0), sombra))
logo = logo.crop(logo.getchannel("A").point(lambda v: 255 if v > 8 else 0).getbbox())
logo = logo.resize((600, round(logo.height * 600 / logo.width)), Image.LANCZOS)
# PNG de 8 bits con alfa (paleta de 256 colores): ~6 veces mas liviano, sin diferencia visible
logo.quantize(colors=256, method=Image.Quantize.FASTOCTREE, dither=Image.Dither.NONE).save("src/assets/aima-logo.png", optimize=True)

icono = a_transparente(im.crop((55, 155, 700, 725)))
icono = icono.crop(icono.getchannel("A").point(lambda v: 255 if v > 8 else 0).getbbox())
lado = max(icono.size) + 8
cuadro = Image.new("RGBA", (lado, lado), (255, 255, 255, 0))
cuadro.paste(icono, ((lado - icono.width) // 2, (lado - icono.height) // 2))
cuadro = cuadro.resize((256, 256), Image.LANCZOS)
cuadro.quantize(colors=256, method=Image.Quantize.FASTOCTREE, dither=Image.Dither.NONE).save("src/assets/aima-icono.png", optimize=True)
fav = Image.new("RGBA", (48, 48), (255, 255, 255, 255))
fav.alpha_composite(cuadro.resize((44, 44), Image.LANCZOS), (2, 2))
fav.save("public/favicon.png")
print(logo.size, cuadro.size)
