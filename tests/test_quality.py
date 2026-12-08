import io

import numpy as np
import pytest
from PIL import Image

from renovation.quality import InvalidImageError, assess_quality, load_image


def _png_bytes(image: Image.Image) -> bytes:
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


def test_load_image_rejects_non_images():
    with pytest.raises(InvalidImageError):
        load_image(b"not an image")


def test_load_image_downscales_and_converts_to_rgb():
    big = Image.new("RGBA", (4000, 2000))
    image = load_image(_png_bytes(big), max_side=1000)
    assert image.size == (1000, 500)
    assert image.mode == "RGB"


def test_sharp_photo_passes():
    rng = np.random.default_rng(1)
    image = Image.fromarray(rng.integers(30, 220, (600, 800, 3), dtype=np.uint8))
    report = assess_quality(image)
    assert report.ok, report.errors


@pytest.mark.parametrize(
    ("image", "keyword"),
    [
        (Image.new("RGB", (200, 150), (120, 120, 120)), "Resolution"),
        (Image.new("RGB", (800, 600), (10, 10, 10)), "dark"),
        (Image.new("RGB", (800, 600), (250, 250, 250)), "over-exposed"),
        (Image.new("RGB", (800, 600), (120, 120, 120)), "blurry"),
    ],
)
def test_unusable_photos_are_rejected_with_guidance(image, keyword):
    report = assess_quality(image)
    assert not report.ok
    assert any(keyword in message for message in report.errors)
