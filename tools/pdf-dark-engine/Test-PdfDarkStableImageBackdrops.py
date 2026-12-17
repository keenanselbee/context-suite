"""Preserve masked diagram pixels above proven unchanged dark vector backdrops.

All RGB/alpha samples, arrow paths, labels, and PDF commands are authored here.
PyMuPDF independently verifies exact local pixels, image placement, and geometry.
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
from pypdf import PdfReader, PdfWriter
from pypdf.generic import (DecodedStreamObject, DictionaryObject, NameObject,
                           NumberObject)


PAPER = (18, 19, 20)
INK = (244, 235, 216)


def dictionary(**entries):
    return DictionaryObject({NameObject('/' + key): value for key, value in entries.items()})


def stream(writer, data, **entries):
    value = DecodedStreamObject()
    value.set_data(data)
    value.update(dictionary(**entries))
    return writer._add_object(value)


def fixture(case):
    width, height = 240, 130
    pixels = bytearray(width * height * 3)
    alpha = bytearray(width * height)
    for y in range(height):
        for x in range(width):
            at = y * width + x
            edge = min(x, y, width - 1 - x, height - 1 - y)
            distance = min(edge, abs(x - 115) - 10)
            alpha[at] = 0 if distance < 1 else 64 if distance == 1 else 160 if distance == 2 else 255
            # An already-dark diagram includes both ink and paper samples plus
            # a broad antialias ramp. Its internal transparent gap exposes the
            # earlier arrow and prevents opaque-image occlusion shortcuts.
            level = 255 if x % 55 in (12, 13, 14) or y in (25, 26, 95, 96) else 0
            if 42 <= y < 50:
                level = (y - 42) * 255 // 7
            color = tuple((p * (255 - level) + ink * level + 127) // 255 for p, ink in zip(PAPER, INK))
            pixels[at * 3:at * 3 + 3] = bytes(color)
    writer = PdfWriter()
    page = writer.add_blank_page(width=300, height=200)
    mask = stream(writer, zlib.compress(alpha), Type=NameObject('/XObject'),
                  Subtype=NameObject('/Image'), Width=NumberObject(width), Height=NumberObject(height),
                  ColorSpace=NameObject('/DeviceGray'), BitsPerComponent=NumberObject(8),
                  Filter=NameObject('/FlateDecode'))
    graphic = stream(writer, zlib.compress(pixels), Type=NameObject('/XObject'),
                     Subtype=NameObject('/Image'), Width=NumberObject(width), Height=NumberObject(height),
                     ColorSpace=NameObject('/DeviceRGB'), BitsPerComponent=NumberObject(8),
                     Filter=NameObject('/FlateDecode'), SMask=mask)
    objects = dictionary(Art=graphic)
    if case == 'earlier-image':
        objects[NameObject('/Prior')] = stream(writer, zlib.compress(bytes((80, 100, 120)) * 400),
            Type=NameObject('/XObject'), Subtype=NameObject('/Image'), Width=NumberObject(20),
            Height=NumberObject(20), ColorSpace=NameObject('/DeviceRGB'),
            BitsPerComponent=NumberObject(8), Filter=NameObject('/FlateDecode'))
    font = writer._add_object(dictionary(Type=NameObject('/Font'), Subtype=NameObject('/Type1'),
                                         BaseFont=NameObject('/Helvetica')))
    page[NameObject('/Resources')] = dictionary(XObject=objects, Font=dictionary(F1=font))
    paper = (0, 0, 0) if case == 'changed-paper' else PAPER
    # Match the six-decimal palette operands in an already-converted reading
    # copy; equivalent higher-precision input can differ by one raster level
    # after ordinary color serialization independently of image retention.
    paper_color = ' '.join(f'{value / 255:.6f}' for value in paper)
    ink_color = ' '.join(f'{value / 255:.6f}' for value in INK)
    arrow = '0 0 0' if case == 'changed-prior-arrow' else ink_color
    content = f'q {paper_color} rg 0 0 300 200 re f Q\n'
    content += f'q {arrow} rg 15 98 m 270 98 l 270 90 l 285 100 l 270 110 l 270 102 l 15 102 l h f Q\n'
    if case == 'earlier-image':
        content += 'q 40 0 0 40 125 80 cm /Prior Do Q\n'
    content += 'q '
    if case == 'rectangular-clip':
        content += '45 45 220 95 re W n '
    elif case == 'nonrectangular-clip':
        content += '30 35 m 270 35 l 150 165 l h W n '
    content += ('0 130 -240 0 270 35 cm ' if case == 'rotated' else '240 0 0 130 30 35 cm ')
    content += '/Art Do Q\n'
    if case in ('unchanged-later-text', 'changed-later-text'):
        color = ink_color if case == 'unchanged-later-text' else '0 0 0'
        content += f'q {color} rg BT /F1 14 Tf 60 110 Td (LABEL) Tj ET Q\n'
    if case == 'mixed-resource-placements':
        content += 'q 0 0 0 rg 245 15 15 10 re f Q\n'
        content += 'q 60 0 0 20 220 10 cm /Art Do Q\n'
    # This unrelated black heading must still change, so successful cases
    # exercise conversion and repeat planning rather than an immediate no-op.
    content += 'q 0 0 0 rg BT /F1 13 Tf 20 180 Td (STABLE BACKDROP) Tj ET Q\n'
    page[NameObject('/Contents')] = stream(writer, content.encode('ascii'))
    output = io.BytesIO()
    writer.write(output)
    return output.getvalue()


def invoke(engine, scratch, data, mode):
    with tempfile.TemporaryFile(dir=scratch) as source:
        source.write(data)
        source.seek(0)
        result = subprocess.run([str(engine), mode], stdin=source, capture_output=True, timeout=45)
        source.seek(0)
        assert source.read() == data, 'Source bytes changed'
    if result.returncode:
        assert not result.stdout, 'Refusal published bytes'
        return result.returncode, result.stderr.decode(errors='replace'), b''
    assert len(result.stdout) >= 16, 'Short engine response'
    magic, version, metadata_size, pdf_size = struct.unpack_from('<IIII', result.stdout)
    assert (magic, version) == (0x31445043, 1)
    assert len(result.stdout) == 16 + metadata_size + pdf_size
    return (0, json.loads(result.stdout[16:16 + metadata_size]),
            result.stdout[16 + metadata_size:])


def facts(data):
    page = PdfReader(io.BytesIO(data)).pages[0]
    image = page['/Resources']['/XObject']['/Art']
    with pymupdf.open(stream=data, filetype='pdf') as document:
        page = document[0]
        placement = [(item['bbox'], item['transform'], item['width'], item['height'])
                     for item in page.get_image_info()]
        text = [(span['font'], span['size'], span['bbox'], span['chars']) for span in page.get_texttrace()]
        paths = [(path['type'], path['items'], path['width']) for path in page.get_drawings()]
        return ((image.get_data(), image['/SMask'].get_data(), placement, text, paths,
                 tuple(page.mediabox)), page.get_pixmap(alpha=False))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--engine', required=True)
    parser.add_argument('--scratch', required=True)
    args = parser.parse_args()
    repository = Path(__file__).resolve().parents[2]
    scratch = Path(args.scratch).resolve()
    engine = Path(args.engine).resolve(strict=True)
    if scratch.exists() or not scratch.is_relative_to(repository / '.codex-temp'):
        raise ValueError('Use a fresh repository-local scratch directory')
    scratch.mkdir(parents=True)
    positive = ('unchanged-arrow', 'rotated', 'rectangular-clip', 'unchanged-later-text')
    cases = positive + ('changed-prior-arrow', 'earlier-image', 'changed-later-text',
                        'changed-paper', 'nonrectangular-clip', 'mixed-resource-placements')
    results, failures = [], []
    for case in cases:
        source = fixture(case)
        digest = hashlib.sha256(source).hexdigest()
        source_path = scratch / (case + '-source.pdf')
        source_path.write_bytes(source)
        try:
            inspect_code, inspection, empty = invoke(engine, scratch, source, '--inspect')
            code, details, output = invoke(engine, scratch, source, '--convert')
            assert inspect_code == code and inspection == details and not empty, (code, details)
            if case not in positive:
                assert code == 3 and not output, (code, details)
                result = {'expectedRefusal': True, 'reason': details.strip()}
            else:
                assert code == 0 and output and details['changedPages'] == 1 and \
                    details['recoloredImages'] == 0 and details['preservedImages'] == 1, (code, details)
                before, original = facts(source)
                after, converted = facts(output)
                assert before == after, 'Image/mask bytes, glyphs, paths, or placement changed'
                assert {0, 64, 160, 255}.issubset(set(before[1]))
                # Compare every pixel below the unrelated heading. This covers
                # transparent gaps, fractional alpha, the visible arrow, clipping,
                # rotated placement, and unchanged later glyphs together.
                assert all(original.pixel(x, y) == converted.pixel(x, y)
                           for y in range(35, 200) for x in range(300)), \
                    'Stable image/vector composite pixels changed'
                assert any(original.pixel(x, y) != converted.pixel(x, y)
                           for y in range(25) for x in range(300)), 'Unrelated heading did not recolor'
                original.save(scratch / (case + '-source.png'))
                converted.save(scratch / (case + '-dark.png'))
                (scratch / (case + '-dark.pdf')).write_bytes(output)
                for mode in ('--inspect', '--convert'):
                    repeat_code, repeat, duplicate = invoke(engine, scratch, output, mode)
                    assert repeat_code == 0 and repeat['changedPages'] == 0 and \
                        repeat['alreadyDarkPages'] == 1 and not duplicate, (mode, repeat)
                result = {'expectedRefusal': False, 'exactCompositePixels': True,
                          'samplesAndGeometryPreserved': True, 'repeatNoOp': True}
            assert hashlib.sha256(source_path.read_bytes()).hexdigest() == digest
            results.append({'case': case, 'passed': True, 'sourceSha256': digest, **result})
            print('PASS', case, flush=True)
        except AssertionError as error:
            failures.append(case)
            results.append({'case': case, 'passed': False, 'detail': str(error)})
            print('FAIL', case, error, flush=True)
    (scratch / 'results.json').write_text(json.dumps({
        'engine': str(engine), 'engineSha256': hashlib.sha256(engine.read_bytes()).hexdigest(),
        'suiteSha256': hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        'results': results, 'failures': failures,
    }, indent=2) + '\n', encoding='utf-8')
    print(f'{len(results) - len(failures)}/{len(results)} stable image-backdrop checks passed.')
    if failures:
        raise SystemExit(1)


if __name__ == '__main__':
    main()
