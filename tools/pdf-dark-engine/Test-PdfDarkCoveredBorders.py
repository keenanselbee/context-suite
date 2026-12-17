"""Check white labels above locally occluded long borders without admitting erasers.

The embedded font, paths, panels, and labels are independently authored fixtures.
PyMuPDF checks original glyph/path geometry and rendered label silhouettes.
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
import reportlab
from reportlab.pdfbase.pdfmetrics import registerFont
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen.canvas import Canvas


registerFont(TTFont('CoveredBorderFixture',
                    str(Path(reportlab.__file__).parent / 'fonts' / 'VeraBI.ttf')))


def fixture(case):
    output = io.BytesIO()
    canvas = Canvas(output, pagesize=(300, 180), invariant=1)
    canvas.setFillColorRGB(1, 1, 1)
    canvas.rect(0, 0, 300, 180, fill=1, stroke=0)
    canvas.setFont('CoveredBorderFixture', 22)

    def border():
        canvas.setStrokeColorRGB(0, 0, 0)
        canvas.setLineWidth(1)
        if case in ('covered-vertical', 'covered-two-borders'):
            canvas.line(50, 10, 50, 170)
        if case != 'covered-vertical':
            canvas.line(10, 77, 290, 77)

    def panel():
        canvas.saveState()
        if case == 'fractional-panel':
            canvas.setFillAlpha(.5)
        if case == 'clipped-panel':
            clip = canvas.beginPath()
            clip.rect(30, 79, 230, 36)
            canvas.clipPath(clip, stroke=0, fill=0)
        canvas.setFillColorRGB(0, 0, 0)
        if case == 'partial-panel':
            canvas.rect(30, 79, 230, 36, fill=1, stroke=0)
        elif case == 'partial-glyph':
            canvas.rect(30, 50, 18, 65, fill=1, stroke=0)
        elif case == 'later-uncovered-glyph':
            canvas.rect(30, 50, 33, 65, fill=1, stroke=0)
        else:
            canvas.rect(30, 50, 230, 65, fill=1, stroke=0)
        canvas.restoreState()

    if case == 'prior-panel':
        panel()
    border()
    if case not in ('true-knockout', 'future-panel', 'prior-panel'):
        panel()
    canvas.setFillColorRGB(1, 1, 1)
    if case == 'true-knockout':
        for offset in (-1, -.5, 0, .5, 1):
            canvas.drawString(40 + offset, 80, 'gyp')
        canvas.setFillColorRGB(0, 0, 0)
        canvas.drawString(40, 80, 'gyp')
    else:
        canvas.drawString(40, 80, 'gyp LABEL')
    if case == 'future-panel':
        panel()
    canvas.save()
    return output.getvalue()


def invoke(engine, scratch, data, mode):
    with tempfile.TemporaryFile(dir=scratch) as source:
        source.write(data)
        source.seek(0)
        result = subprocess.run([str(engine), mode], stdin=source,
                                capture_output=True, timeout=45)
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


def geometry(data):
    with pymupdf.open(stream=data, filetype='pdf') as document:
        page = document[0]
        text = [(span['font'], span['size'], span['bbox'], span['chars'])
                for span in page.get_texttrace()]
        paths = [(path['type'], path['items'], path['width'])
                 for path in page.get_drawings()]
        return text, paths, tuple(page.mediabox)


def label_pixels(data):
    with pymupdf.open(stream=data, filetype='pdf') as document:
        pixmap = document[0].get_pixmap(matrix=pymupdf.Matrix(3, 3),
                                      clip=pymupdf.Rect(32, 66, 250, 125), alpha=False)
        samples = pixmap.samples
        return pixmap, [min(samples[i:i + 3]) > 150 for i in range(0, len(samples), 3)]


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
    results, failures = [], []
    positive = ('covered-horizontal', 'covered-vertical', 'covered-two-borders')
    cases = positive + ('true-knockout', 'partial-panel', 'partial-glyph', 'later-uncovered-glyph',
                        'future-panel', 'prior-panel', 'fractional-panel', 'clipped-panel')
    for case in cases:
        source = fixture(case)
        digest = hashlib.sha256(source).hexdigest()
        source_path = scratch / (case + '-source.pdf')
        source_path.write_bytes(source)
        try:
            inspect_code, inspection, empty = invoke(engine, scratch, source, '--inspect')
            code, facts, output = invoke(engine, scratch, source, '--convert')
            assert inspect_code == code and inspection == facts and not empty, (code, facts)
            if case not in positive:
                assert code == 3 and not output, (code, facts)
                if case in ('true-knockout', 'future-panel', 'prior-panel'):
                    assert 'knockout text over prior strokes' in facts, facts
                details = {'expectedRefusal': True, 'reason': facts.strip()}
            else:
                assert code == 0 and output, (code, facts)
                assert geometry(source) == geometry(output), 'Glyph/path geometry changed'
                before, original = label_pixels(source)
                after, converted = label_pixels(output)
                assert sum(original) > 100, 'Fixture has no visible label'
                assert sum(a != b for a, b in zip(original, converted)) <= sum(original) * .08, \
                    'Covered-border label silhouette changed'
                before.save(scratch / (case + '-source.png'))
                after.save(scratch / (case + '-dark.png'))
                (scratch / (case + '-dark.pdf')).write_bytes(output)
                with pymupdf.open(stream=output, filetype='pdf') as document:
                    pixel = document[0].get_pixmap(alpha=False).pixel(5, 5)
                    assert max(pixel) < 60, 'Unrelated white paper did not darken'
                for mode in ('--inspect', '--convert'):
                    repeat_code, repeat, duplicate = invoke(engine, scratch, output, mode)
                    assert repeat_code == 0 and repeat['changedPages'] == 0 and \
                        repeat['alreadyDarkPages'] == 1 and not duplicate, (mode, repeat)
                details = {'expectedRefusal': False, 'geometryPreserved': True,
                           'labelSilhouettePreserved': True, 'repeatNoOp': True}
            assert hashlib.sha256(source_path.read_bytes()).hexdigest() == digest
            results.append({'case': case, 'passed': True, 'sourceSha256': digest, **details})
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
    print(f'{len(results) - len(failures)}/{len(results)} covered-border checks passed.')
    if failures:
        raise SystemExit(1)


if __name__ == '__main__':
    main()
