from pathlib import Path
from PIL import Image

root = Path(__file__).resolve().parents[1]
for filename, bounds in [
    ('test01.webp', (383, 66, 433, 627)),
    ('test02.webp', (276, 0, 328, 710)),
    ('test03.jpg', (302, 40, 378, 996)),
]:
    with Image.open(root / filename) as image:
        excerpt = image.convert('RGB').crop(bounds)
        excerpt.info.clear()
        excerpt.save(root / 'review' / (Path(filename).stem + '.png'))