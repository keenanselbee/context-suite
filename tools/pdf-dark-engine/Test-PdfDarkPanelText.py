"""Check bounded colored text adaptation above a proved opaque local panel.

The vector panels, glyphs, and interfering paint are independently authored.
PyMuPDF verifies actual output contrast, hue, and unchanged drawing geometry.
"""

import argparse
import hashlib
import io
import json
from pathlib import Path
import struct
import subprocess
import tempfile

import pymupdf
from pypdf import PdfWriter
from pypdf.generic import (DecodedStreamObject, DictionaryObject, NameObject,
                           NumberObject)


def dictionary(**entries):
    return DictionaryObject({NameObject('/' + key): value for key, value in entries.items()})


def fixture(case):
    writer = PdfWriter()
    page = writer.add_blank_page(width=300, height=180)
    font = writer._add_object(dictionary(Type=NameObject('/Font'), Subtype=NameObject('/Type1'),
                                         BaseFont=NameObject('/Helvetica')))
    page[NameObject('/Resources')] = dictionary(Font=dictionary(F1=font))
    content = ('q 1 1 1 rg 0 0 300 180 re f Q\n'
               'q .984314 .874510 .796078 rg 30 40 240 70 re f Q\n')
    if case == 'intervening-fill':
        content += 'q .9 .9 .9 rg 75 60 25 15 re f Q\n'
    elif case == 'intervening-stroke':
        content += 'q 0 0 0 RG 2 w 40 72 m 150 72 l S Q\n'
    x = 20 if case == 'partial-panel' else 50
    size = 12 if case == 'separate-labels' else 20
    spacing = '-2 Tc ' if case == 'unknown-measurement' else ''
    mode = '2 Tr .5 w .098039 .203922 .282353 RG ' if case == 'stroked-text' else ''
    content += (f'q .098039 .203922 .282353 rg BT /F1 {size} Tf {spacing}{mode}'
                f'1 0 0 1 {x} 65 Tm (Input 25) Tj ET Q\n')
    if case == 'later-fill':
        content += 'q .8 .2 .2 rg 75 60 25 20 re f Q\n'
    elif case == 'later-text':
        content += 'q 0 0 0 rg BT /F1 14 Tf 1 0 0 1 55 67 Tm (OTHER) Tj ET Q\n'
    elif case in ('ellipse-clear', 'ellipse-axis-clear', 'ellipse-crossing'):
        cx, cy, rx, ry = (85, 75, 45, 12) if case == 'ellipse-crossing' else (150, 75, 120, 80)
        k = .5522847498307936
        transform = ''
        if case == 'ellipse-clear':
            # A rotated ellipse uses the general smooth-curve hull proof rather
            # than the separate axis-aligned rounded-panel special case.
            cosine, sine = .9659258262890683, .25881904510252074
            transform = (f'{cosine} {sine} {-sine} {cosine} '
                         f'{cx - cosine * cx + sine * cy} {cy - sine * cx - cosine * cy} cm ')
        content += (f'q {transform}0 .6 .55 RG 1 w {cx + rx} {cy} m '
                    f'{cx + rx} {cy + k * ry} {cx + k * rx} {cy + ry} {cx} {cy + ry} c '
                    f'{cx - k * rx} {cy + ry} {cx - rx} {cy + k * ry} {cx - rx} {cy} c '
                    f'{cx - rx} {cy - k * ry} {cx - k * rx} {cy - ry} {cx} {cy - ry} c '
                    f'{cx + k * rx} {cy - ry} {cx + rx} {cy - k * ry} {cx + rx} {cy} c h S Q\n')
    elif case == 'separate-labels':
        content += 'q .098039 .203922 .282353 rg BT /F1 12 Tf 1 0 0 1 170 65 Tm (Input 50) Tj ET Q\n'
    content += 'q 0 0 0 rg BT /F1 16 Tf 20 145 Td (Panel text regression) Tj ET Q\n'
    stream = DecodedStreamObject()
    stream.set_data(content.encode('ascii'))
    page[NameObject('/Contents')] = writer._add_object(stream)
    result = io.BytesIO()
    writer.write(result)
    return result.getvalue()


def invoke(engine, scratch, data, mode):
    with tempfile.TemporaryFile(dir=scratch) as source:
        source.write(data)
        source.seek(0)
        process = subprocess.run([str(engine), mode], stdin=source, capture_output=True, timeout=45)
        source.seek(0)
        assert source.read() == data, 'Source bytes changed'
    if process.returncode:
        assert not process.stdout, 'Refusal published bytes'
        return process.returncode, process.stderr.decode(errors='replace'), b''
    magic, version, metadata_size, pdf_size = struct.unpack_from('<IIII', process.stdout)
    assert (magic, version) == (0x31445043, 1)
    assert len(process.stdout) == 16 + metadata_size + pdf_size
    return (0, json.loads(process.stdout[16:16 + metadata_size]),
            process.stdout[16 + metadata_size:])


def luminance(color):
    channels = [value / 12.92 if value <= .04045 else ((value + .055) / 1.055) ** 2.4
                for value in color]
    return sum(a * b for a, b in zip(channels, (.2126, .7152, .0722)))


def facts(data):
    with pymupdf.open(stream=data, filetype='pdf') as document:
        page = document[0]
        spans = page.get_texttrace()
        labels = [(span['color'], ''.join(chr(char[0]) for char in span['chars']))
                  for span in spans if ''.join(chr(char[0]) for char in span['chars']).startswith('Input')]
        geometry = ([(span['font'], span['size'], span['bbox'], span['chars'], span['type'])
                     for span in spans],
                    [(path['type'], path['items'], path['width']) for path in page.get_drawings()],
                    tuple(page.mediabox))
        return geometry, labels, page.get_drawings()[1]['fill'], page.get_pixmap(matrix=pymupdf.Matrix(2, 2))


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
    positives = ('contained-label', 'separate-labels', 'ellipse-clear', 'ellipse-axis-clear')
    cases = positives + ('partial-panel', 'intervening-fill', 'intervening-stroke',
                         'later-fill', 'later-text', 'stroked-text', 'unknown-measurement', 'ellipse-crossing')
    rows, failures = [], []
    for case in cases:
        source = fixture(case)
        source_path = scratch / (case + '-source.pdf')
        source_path.write_bytes(source)
        try:
            inspect_code, inspected, empty = invoke(engine, scratch, source, '--inspect')
            code, metadata, output = invoke(engine, scratch, source, '--convert')
            assert inspect_code == code and inspected == metadata and not empty
            if code:
                assert case not in positives and case != 'ellipse-crossing' and code in (3, 4) and not output, (code, metadata)
                result = {'refused': True, 'reason': metadata.strip()}
            else:
                assert output
                before, original_labels, original_background, original = facts(source)
                after, labels, background, converted = facts(output)
                assert before == after, 'Glyph/path geometry changed'
                assert labels and len(labels) == len(original_labels)
                if case == 'ellipse-crossing':
                    # An actual curve/glyph intersection cannot justify a text
                    # tone change. Preserve this complete original-color panel
                    # and annotation scene, including every source pixel.
                    assert labels == original_labels and background == original_background
                    assert all(original.pixel(x, y) == converted.pixel(x, y)
                               for y in range(140, 280) for x in range(60, 540)), \
                        'Original panel/ellipse composite pixels changed'
                    for mode in ('--inspect', '--convert'):
                        repeat_code, repeated, duplicate = invoke(engine, scratch, output, mode)
                        assert repeat_code == 0 and repeated['changedPages'] == 0 and not duplicate, repeated
                    result = {'refused': False, 'originalCompositePixelsExact': True, 'repeatNoOp': True}
                elif case in positives:
                    contrasts = []
                    for color, text in labels:
                        light, dark = sorted((luminance(color), luminance(background)))
                        contrasts.append((dark + .05) / (light + .05))
                        assert contrasts[-1] >= 4.5, (text, color, background, contrasts[-1])
                        assert color[0] < color[1] < color[2], 'Navy hue order was discarded'
                    for mode in ('--inspect', '--convert'):
                        repeat_code, repeated, duplicate = invoke(engine, scratch, output, mode)
                        assert repeat_code == 0 and repeated['changedPages'] == 0 and not duplicate, repeated
                    result = {'refused': False, 'labelContrasts': contrasts, 'repeatNoOp': True}
                else:
                    # Retention or ordinary conversion may have a separate
                    # proof; this surface cannot receive the new high ink tone
                    # when its local panel/glyph relationship is unproved.
                    assert all(luminance(color) < .5 for color, _ in labels), \
                        'Ambiguous label was brightened without a local proof'
                    result = {'refused': False, 'unprovedLabelsNotAdapted': True}
                original.save(scratch / (case + '-source.png'))
                converted.save(scratch / (case + '-dark.png'))
                (scratch / (case + '-dark.pdf')).write_bytes(output)
            assert source_path.read_bytes() == source
            rows.append({'case': case, 'passed': True, **result})
            print('PASS', case, flush=True)
        except AssertionError as error:
            failures.append(case)
            rows.append({'case': case, 'passed': False, 'detail': str(error)})
            print('FAIL', case, error, flush=True)
    (scratch / 'results.json').write_text(json.dumps({
        'engine': str(engine), 'engineSha256': hashlib.sha256(engine.read_bytes()).hexdigest(),
        'suiteSha256': hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        'results': rows, 'failures': failures,
    }, indent=2) + '\n', encoding='utf-8')
    if failures:
        raise SystemExit(1)


if __name__ == '__main__':
    main()
