import numpy as np
from PIL import Image


def ink(image, size):
    return 1 - np.asarray(image.resize((size, size), Image.Resampling.BOX), dtype=np.float32) / 255


def features(image):
    mask = image.point(lambda value: 255 if value < 150 else 0)
    cropped = mask.crop(mask.getbbox())
    pixels = 1 - ink(cropped, 48)
    vertical, horizontal = np.gradient(pixels)
    angle = np.arctan2(vertical, horizontal) % np.pi
    magnitude = np.hypot(vertical, horizontal)
    bins = [(magnitude * (np.floor(angle * 8 / np.pi) == direction)).reshape(8, 6, 8, 6).sum(axis=(1, 3)) for direction in range(8)]
    return ink(image, 24).ravel(), np.sqrt(np.stack(bins)).ravel()
