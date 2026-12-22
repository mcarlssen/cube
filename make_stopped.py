# /// script
# requires-python = ">=3.11"
# dependencies = ["numpy", "pillow", "requests"]
# ///
"""Draw stopped.png, the turntable player.py shows when Spotify is stopped: uv run make_stopped.py"""
import numpy
from PIL import Image, ImageDraw, ImageFilter

from cube import SIZE
from player import font_for

SCALE = 4  # Pillow doesn't smooth curves, so draw large and shrink.
LARGE = SIZE * SCALE
LABEL = numpy.array([242, 195, 52])
CENTER = 102
ARM_X, PIVOT_Y = 214, 38
ARM = [(ARM_X, 16), (ARM_X, 150), (206, 172)]
WEIGHT = [(ARM_X - 7, 12), (ARM_X + 7, 27)]
CARTRIDGE = [(202, 166), (211, 170), (204, 188), (195, 184)]


def scaled(points, dx=0, dy=0):
    return [((x + dx) * SCALE, (y + dy) * SCALE) for x, y in points]


def circle(x, y, radius):
    return [(x - radius, y - radius), (x + radius, y + radius)]


def add_shadow(image, draw_shape, blur, strength):
    mask = Image.new("L", image.size)
    draw_shape(ImageDraw.Draw(mask), strength)
    image.paste((30, 22, 12), mask=mask.filter(ImageFilter.GaussianBlur(blur * SCALE)))


def body(y):
    noise = numpy.random.default_rng(1).normal(0, 1.5, (LARGE, LARGE, 1))
    pixels = numpy.array([226, 220, 206]) * (1.05 - 0.16 * y / SIZE)[..., None] + noise
    return Image.fromarray(pixels.clip(0, 255).astype("uint8"))


def add_record(image, x, y):
    pixels = numpy.asarray(image).astype(float)
    dx, dy = x - CENTER, y - CENTER
    radius, angle = numpy.hypot(dx, dy), numpy.arctan2(dy, dx)

    def fill(mask, color):
        pixels[mask] = numpy.broadcast_to(color, pixels.shape)[mask]

    rim = 150 + 90 * numpy.cos(2 * (angle + 0.8))
    sheen = 75 * numpy.abs(numpy.cos(angle + numpy.pi / 4)) ** 14
    grooves = 7 * numpy.sin(radius * 3.2) * (radius > 36) + 4 * numpy.sin(radius * 0.9)
    fill(radius < 93, rim[..., None] * [1, 1, 0.98])
    fill(radius < 89, (22 + sheen + grooves)[..., None] * [1, 1, 1.04])
    for gap in (50, 64, 77):
        fill(abs(radius - gap) < 0.7, [12, 12, 13])
    fill(radius < 32, LABEL * (0.97 - 0.22 * (dx + dy) / 64)[..., None])
    fill(abs(radius - 28) < 0.5, LABEL * 0.72)
    fill(abs(radius - 12) < 0.4, LABEL * 0.78)
    fill(radius < 4.2, (225 - 22 * (dx + dy))[..., None] * [1, 1, 1])
    return Image.fromarray(pixels.clip(0, 255).astype("uint8"))


def arm_shadow(draw, strength):
    draw.line(scaled(ARM, 4, 6), strength, 5 * SCALE, joint="curve")
    draw.rounded_rectangle(scaled(WEIGHT, 4, 6), 2 * SCALE, strength)
    draw.ellipse(scaled(circle(ARM_X, PIVOT_Y, 15), 4, 6), strength)
    draw.polygon(scaled(CARTRIDGE, 4, 6), strength)


def add_arm(image):
    draw = ImageDraw.Draw(image)
    for radius in range(15, 0, -1):
        shade = 120 + radius * 7 if radius > 11 else 215 - radius * 5
        draw.ellipse(scaled(circle(ARM_X, PIVOT_Y, radius)), (shade,) * 3)
    for width, shade in ((5, 120), (3.6, 190), (1.4, 250)):
        draw.line(scaled(ARM), (shade,) * 3, int(width * SCALE), joint="curve")
    draw.rounded_rectangle(scaled(WEIGHT), 2 * SCALE, (45, 45, 48))
    draw.line(scaled([(ARM_X - 4, 14), (ARM_X - 4, 25)]), (105,) * 3, SCALE)
    draw.polygon(scaled(CARTRIDGE), (38, 38, 41))
    draw.line(scaled([(203, 168), (197, 183)]), (110,) * 3, SCALE)
    draw.rounded_rectangle(scaled([(ARM_X - 9, 118), (ARM_X + 9, 126)]), 2 * SCALE, (52, 52, 55))
    draw.line(scaled([(ARM_X - 7, 119.5), (ARM_X + 7, 119.5)]), (120,) * 3, SCALE // 2)


def add_text(image):
    draw = ImageDraw.Draw(image)
    for offset, color in ((1, (250, 247, 238)), (0, (48, 44, 38))):
        draw.text((14, 215 + offset), "Stopped", color, font_for("", 20, bold=True), anchor="lm")
        draw.text((226, 216 + offset), "Press play in Spotify", color, font_for("", 13), anchor="rm")


y, x = numpy.mgrid[0:LARGE, 0:LARGE] / SCALE
image = body(y)
add_shadow(image, lambda draw, strength: draw.ellipse(scaled(circle(CENTER, CENTER, 93), 3, 5), strength), 5, 170)
image = add_record(image, x, y)
add_shadow(image, arm_shadow, 3, 150)
add_arm(image)
image = image.resize((SIZE, SIZE), Image.Resampling.LANCZOS)
add_text(image)
image.save("stopped.png")
