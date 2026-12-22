import json
from zipfile import ZipFile

from PIL import Image, ImageDraw

from src.guqin.dataset import ORIGINAL, glyph, table
from .retrieve import OUTPUT


def sheet(archive, rows, ids, columns, name):
    size = 180
    canvas = Image.new('L', (columns * size, (len(ids) // columns) * 204), 255)
    draw = ImageDraw.Draw(canvas)
    for position, index in enumerate(ids):
        left, top = position % columns * size, position // columns * 204
        canvas.paste(glyph(archive, rows[index - 1]).resize((size, size)), (left, top))
        draw.text((left + 6, top + size), str(position + 1), fill=0, font_size=16)
    canvas.save(OUTPUT / name)


def main():
    results = json.loads((OUTPUT / 'results.json').read_text(encoding='utf-8'))['gradient_cross']
    quiz = results[7::15][:20]
    refs = [next(iter(item['candidates'].values())) for item in quiz]
    assert len(quiz) == 20 and all(index > 3093 for index in refs)
    with ZipFile(ORIGINAL) as archive:
        rows = table(archive, 'metadata')
        sheet(archive, rows, [item['id'] for item in quiz], 5, 'quiz.png')
        sheet(archive, rows, refs, 5, 'references.png')
        print(' / '.join(rows[index - 1]['label'] for index in refs))