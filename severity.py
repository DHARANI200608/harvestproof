import numpy as np
from PIL import Image


def estimate_severity(image):
    """Rough indicator: share of the photo that is NOT green vegetation (0 to 100)."""
    img = image.convert("RGB").resize((256, 256))
    arr = np.asarray(img).astype(np.int32)
    r = arr[:, :, 0]
    g = arr[:, :, 1]
    b = arr[:, :, 2]
    # excess green index: high value means green plant pixels
    exg = 2 * g - r - b
    green_share = float((exg > 20).mean())
    return round((1 - green_share) * 100, 1)
