"""Keep isolated paper-colored vector erasers from gaining visible outlines.

Independent lossless diagram and rectangle fixtures retain their original
geometry. Requires Pillow, PyMuPDF, and pypdf; no customer files are used.
"""

import argparse
import hashlib
import io
import json
from pathlib import Path
import struct
import subprocess
import tempfile
import zlib

import pymupdf
from PIL import Image, ImageDraw
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject, NumberObject


REPOSITORY = Path(__file__).resolve().parents[2]


def dictionary(**entries):
    return DictionaryObject({NameObject('/' + key): value for key, value in entries.items()})


def fixture(case):
    writer = PdfWriter()
    page = writer.add_blank_page(width=300, height=200)
    resources = dictionary()
    content = 'q 1 1 1 rg 0 0 300 200 re f Q\n'
    if case != 'empty-paper':
        image = Image.new('RGB', (140, 110), 'white')
        pen = ImageDraw.Draw(image)
        pen.rectangle((10, 10, 129, 99), outline='black', width=2)
        pen.line((10, 85, 95, 20), fill='black', width=2)
        pen.line((95, 20, 129, 70), fill='black', width=2)
        stream = DecodedStreamObject()
        stream.set_data(zlib.compress(image.tobytes()))
        stream.update(dictionary(Type=NameObject('/XObject'), Subtype=NameObject('/Image'),
                                 Width=NumberObject(140), Height=NumberObject(110),
                                 ColorSpace=NameObject('/DeviceRGB'), BitsPerComponent=NumberObject(8),
                                 Filter=NameObject('/FlateDecode')))
        resources[NameObject('/XObject')] = dictionary(Diagram=writer._add_object(stream))
        content += 'q 140 0 0 110 140 40 cm /Diagram Do Q\n'
    content += 'q 1 1 1 rg 150 50 40 25 re f\n'
    stroke = '0 0 0' if case == 'different-color' else '1 1 1'
    content += f'{stroke} RG .75 w 150 50 40 25 re S Q\n'
    if case == 'contained-label':
        font = writer._add_object(dictionary(Type=NameObject('/Font'), Subtype=NameObject('/Type1'),
                                            BaseFont=NameObject('/Helvetica')))
        resources[NameObject('/Font')] = dictionary(F1=font)
        content += 'q 0 0 0 rg BT /F1 8 Tf 1 0 0 1 154 58 Tm (OK) Tj ET Q\n'
    if case == 'partial-overlay':
        content += 'q .8 .1 .1 rg 185 55 12 12 re f Q\n'
    page[NameObject('/Resources')] = resources
    stream = DecodedStreamObject()
    stream.set_data(content.encode('ascii'))
    page[NameObject('/Contents')] = writer._add_object(stream)
    output = io.BytesIO()
    writer.write(output)
    return output.getvalue()


def invoke(engine, scratch, source, mode):
    with tempfile.TemporaryFile(dir=scratch) as file:
        file.write(source)
        file.seek(0)
        result = subprocess.run([str(engine), mode], stdin=file, capture_output=True, timeout=45)
    if result.returncode:
        assert not result.stdout
        return result.returncode, result.stderr.decode(errors='replace').strip(), b''
    assert len(result.stdout) >= 16
    magic, version, count, size = struct.unpack_from('<IIII', result.stdout)
    assert (magic, version) == (0x31445043, 1) and len(result.stdout) == 16 + count + size
    return 0, json.loads(result.stdout[16:16 + count]), result.stdout[16 + count:]


def geometry(page):
    return ([(path['type'], path['items'], path['width']) for path in page.get_drawings()],
            [(item['bbox'], item['transform'], item['width'], item['height']) for item in page.get_image_info()],
            [(span['font'], span['size'], char) for span in page.get_texttrace() for char in span['chars']])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--engine', required=True)
    parser.add_argument('--scratch', required=True)
    args = parser.parse_args()
    engine = Path(args.engine).resolve(strict=True)
    scratch = Path(args.scratch).resolve()
    if scratch.exists() or not scratch.is_relative_to(REPOSITORY / '.codex-temp'):
        raise ValueError('Use a fresh repository-local scratch directory')
    scratch.mkdir(parents=True)
    rows, failures = [], []
    for case in ('empty-paper', 'empty-diagram', 'contained-label', 'different-color', 'partial-overlay'):
        source = fixture(case)
        (scratch / f'{case}-source.pdf').write_bytes(source)
        try:
            inspect_code, inspection, empty = invoke(engine, scratch, source, '--inspect')
            code, facts, output = invoke(engine, scratch, source, '--convert')
            assert inspect_code == code == 0 and inspection == facts and not empty and output, (inspection, facts)
            with pymupdf.open(stream=source, filetype='pdf') as before, \
                    pymupdf.open(stream=output, filetype='pdf') as after:
                assert geometry(before[0]) == geometry(after[0]), 'Original paths or image placement changed'
                target = pymupdf.Rect(150, 125, 190, 150)
                parts = [path for path in after[0].get_drawings() if path['rect'] == target]
                fill = next(path['fill'] for path in parts if path['fill'] is not None)
                stroke = next(path['color'] for path in parts if path['color'] is not None)
                difference = max(abs(a - b) for a, b in zip(fill, stroke))
                if case.startswith('empty-') or case == 'contained-label':
                    assert difference < .00001, 'Empty same-color cover gained a distinct outline'
                    pixels = after[0].get_pixmap(matrix=pymupdf.Matrix(2, 2), alpha=False)
                    assert max(pixels.pixel(380, 275)) < 100, 'Cream outline became visible'
                else:
                    assert difference > .5, 'Visible frame or interacting-paint control lost its separate stroke role'
                after[0].get_pixmap(alpha=False).save(scratch / f'{case}-dark.png')
            for mode in ('--inspect', '--convert'):
                repeat_code, repeat, duplicate = invoke(engine, scratch, output, mode)
                assert repeat_code == 0 and repeat['changedPages'] == 0 and not duplicate, repeat
            (scratch / f'{case}-dark.pdf').write_bytes(output)
            rows.append({'case': case, 'passed': True})
            print('PASS', case, flush=True)
        except AssertionError as error:
            failures.append(case)
            rows.append({'case': case, 'passed': False, 'detail': str(error)})
            print('FAIL', case, error, flush=True)
    (scratch / 'results.json').write_text(json.dumps({
        'engine': str(engine), 'engineSha256': hashlib.sha256(engine.read_bytes()).hexdigest(),
        'results': rows, 'failures': failures,
    }, indent=2) + '\n', encoding='utf-8')
    print(f'{len(rows) - len(failures)}/{len(rows)} paper-outline checks passed.')
    if failures:
        raise SystemExit(1)


if __name__ == '__main__':
    main()
