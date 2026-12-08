import numpy as np
import pytest
from PIL import Image

H, W = 200, 300


def box_mask(y0: int, y1: int, x0: int, x1: int, shape=(H, W)) -> np.ndarray:
    mask = np.zeros(shape, dtype=bool)
    mask[y0:y1, x0:x1] = True
    return mask


@pytest.fixture
def house_image() -> Image.Image:
    """Synthetic textured facade: sharp, mid-brightness, good contrast."""
    rng = np.random.default_rng(0)
    pixels = rng.integers(60, 200, (H, W, 3), dtype=np.uint8)
    return Image.fromarray(pixels)


@pytest.fixture
def masks() -> dict[str, np.ndarray]:
    walls = box_mask(40, 200, 20, 280)
    windows = box_mask(80, 120, 50, 90) | box_mask(80, 120, 200, 240)
    door = box_mask(130, 200, 130, 160)
    railing = box_mask(60, 70, 100, 200)
    walls &= ~(windows | door | railing)
    return {"Main Walls": walls, "Windows": windows, "Doors": door, "Railings": railing}
