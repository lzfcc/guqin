import json
import subprocess
from zipfile import ZipFile

import numpy as np
from PIL import Image, ImageDraw, ImageFont
from src.guqin.dataset import ORIGINAL, ROOT, glyph, table
from src.guqin.features import features


def main():
    out = ROOT / 'experiments' / 'columns'
    out.mkdir(parents=True, exist_ok=True)
    columns = json.loads(subprocess.check_output([
        'node', '-e', "const fs=require('fs');console.log(JSON.stringify(require('vm').runInNewContext(fs.readFileSync('data/samples/columns/columns.js','utf8')+';columns')))"
    ], cwd=ROOT))
    font = ImageFont.truetype('msyh.ttc', 18)
    records = {}
    with ZipFile(ORIGINAL) as archive:
        holdout = {row['index'] for row in table(archive, 'splits/holdout_S10')}
        rows = [row for row in table(archive, 'metadata') if row['index'] not in holdout]
        matrix = np.stack([features(glyph(archive, row))[1] for row in rows])
        matrix /= np.maximum(np.linalg.norm(matrix, axis=1, keepdims=True), 1e-8)
        for column in columns:
            name = column['id']
            left, top = column['origin']
            strip = Image.open(ROOT / 'data' / 'samples' / 'columns' / f'{name}.png').convert('L')
            targets = [(pos, box) for pos, box in enumerate(column['rows'], 1) if box[4] == '谱字']
            sheet = Image.new('L', (960, len(targets)*178), 255)
            draw = ImageDraw.Draw(sheet)
            for line, (pos, (x1, y1, x2, y2, *_)) in enumerate(targets):
                crop = strip.crop((x1-left, y1-top, x2-left, y2-top))
                vector = features(crop)[1]
                scores = matrix @ (vector / max(np.linalg.norm(vector), 1e-8))
                refs = {}
                for index in np.argsort(-scores, kind='stable'):
                    row = rows[index]
                    refs.setdefault(row['label'], int(row['index']))
                    if len(refs) == 5:
                        break
                records[f'{name}-{pos}'] = refs
                cells = [(f'#{pos}', crop)] + [(label, glyph(archive, {'filename': f'twg-{number}.jpg'})) for label, number in refs.items()]
                for slot, (text, image) in enumerate(cells):
                    image = image.resize((round(image.width * 145 / max(image.size)), round(image.height * 145 / max(image.size))))
                    sheet.paste(image, (slot*160+(160-image.width)//2, line*178+(150-image.height)//2))
                    draw.text((slot*160+6, line*178+150), text, font=font, fill=0)
            sheet.save(out / f'{name}.png')
            print(name, len(targets))
    assert len(records) == sum(row[4] == '谱字' for column in columns for row in column['rows'])
    assert all(len(refs) == 5 for refs in records.values())
    (out / 'refs.json').write_text(json.dumps(records, ensure_ascii=False, indent=2), encoding='utf8')