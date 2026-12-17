"""Retain bounded opaque colored silhouettes and their internal bright labels.

All cloud shapes, sample colors, photographs, gradients, and PDF commands are
authored here. Pillow measures image samples; PyMuPDF checks placement/pixels.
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
from PIL import Image, ImageDraw, ImageFilter, ImageFont
from pypdf import PdfReader, PdfWriter
from pypdf.generic import (DecodedStreamObject, DictionaryObject, NameObject,
                           NumberObject)


def dictionary(**entries):
    return DictionaryObject({NameObject('/' + key): value for key, value in entries.items()})


def stream(writer, data, **entries):
    value = DecodedStreamObject()
    value.set_data(data)
    value.update(dictionary(**entries))
    return writer._add_object(value)


def fixture(case):
    width, height, scale = 240, 160, 4
    enlarged = Image.new('L', (width * scale, height * scale))
    draw = ImageDraw.Draw(enlarged)
    for bounds in ((4, 20, 238, 145), (30, 5, 124, 90),
                   (98, 2, 192, 90), (64, 82, 174, 156)):
        draw.ellipse(tuple(value * scale for value in bounds), fill=255)
    alpha = enlarged.resize((width, height), Image.Resampling.BOX)
    body = (30, 145, 218) if case == 'blue-jpeg' else (246, 162, 28)
    image = Image.new('RGB', (width, height), (255, 255, 255))
    image.paste(body, mask=alpha)
    # Keep the thin contour opaque where the source mask is opaque. Both its
    # original colors and the colored body must remain visible on dark paper.
    eroded = alpha.filter(ImageFilter.MinFilter(5))
    pixels, mask = image.load(), alpha.load()
    for y in range(height):
        for x in range(width):
            if mask[x, y] == 255 and eroded.getpixel((x, y)) < 255:
                pixels[x, y] = (0, 0, 0) if case == 'dark-contour' else (111, 80, 19)
    if case in ('photo', 'gradient'):
        for y in range(height):
            for x in range(width):
                if mask[x, y] != 255:
                    continue
                if case == 'photo':
                    pixels[x, y] = (40 + (x * 7 + y * 13) % 175,
                                    35 + (x * 11 + y * 5) % 180,
                                    30 + (x * 3 + y * 17) % 185)
                else:
                    shift = (x * 120 // width) - 60
                    pixels[x, y] = tuple(max(0, min(255, value + shift)) for value in body)
    draw = ImageDraw.Draw(image)
    font = ImageFont.load_default(size=25)
    draw.text((45, 51), 'SAVE XML', font=font, fill=(255, 255, 255))
    draw.text((61, 84), 'LOCALLY', font=font, fill=(255, 255, 255))
    mask_draw = ImageDraw.Draw(alpha)
    if case == 'translucent-hole':
        mask_draw.rectangle((100, 111, 120, 126), fill=128)
    elif case == 'transparent-hole':
        mask_draw.rectangle((100, 111, 120, 126), fill=0)
    elif case == 'translucent-body':
        alpha = alpha.point(lambda value: value * 3 // 4)
    elif case == 'broad-fade':
        alpha = alpha.filter(ImageFilter.GaussianBlur(5))
    elif case in ('white-exterior-label', 'dark-exterior-label', 'translucent-exterior-label'):
        exterior = Image.new('L', (width, height))
        ImageDraw.Draw(exterior).text((207, 0), 'X', font=font, fill=255)
        draw.bitmap((0, 0), exterior, fill=(0, 0, 0) if case == 'dark-exterior-label' else (255, 255, 255))
        for y in range(height):
            for x in range(width):
                value = exterior.getpixel((x, y))
                if value:
                    alpha.putpixel((x, y), min(value, 128) if case == 'translucent-exterior-label' else value)
    encoded = io.BytesIO()
    jpeg = case in ('orange-jpeg', 'blue-jpeg')
    if jpeg:
        image.save(encoded, format='JPEG', quality=94, subsampling=0)
        samples = encoded.getvalue()
    else:
        samples = zlib.compress(image.tobytes())
    writer = PdfWriter()
    page = writer.add_blank_page(width=300, height=210)
    soft_mask = stream(writer, zlib.compress(alpha.tobytes()), Type=NameObject('/XObject'),
                       Subtype=NameObject('/Image'), Width=NumberObject(width), Height=NumberObject(height),
                       ColorSpace=NameObject('/DeviceGray'), BitsPerComponent=NumberObject(8),
                       Filter=NameObject('/FlateDecode'))
    graphic = stream(writer, samples, Type=NameObject('/XObject'), Subtype=NameObject('/Image'),
                     Width=NumberObject(width), Height=NumberObject(height),
                     ColorSpace=NameObject('/DeviceRGB'), BitsPerComponent=NumberObject(8),
                     Filter=NameObject('/DCTDecode' if jpeg else '/FlateDecode'), SMask=soft_mask)
    page[NameObject('/Resources')] = dictionary(XObject=dictionary(Cloud=graphic))
    # This prior header crosses the image hull. Its complete connected scene
    # exceeds the 80% original-color composite bound, so that separate fallback
    # cannot disguise an unsupported mask or palette in this policy suite.
    page[NameObject('/Contents')] = stream(writer,
        b'q 1 1 1 rg 0 0 300 210 re f Q\n'
        b'q .92 .93 .94 rg 0 160 300 40 re f Q\n'
        b'q 240 0 0 160 30 25 cm /Cloud Do Q\n')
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
    graphic = page['/Resources']['/XObject']['/Cloud']
    jpeg = graphic['/Filter'] == '/DCTDecode'
    samples = graphic._data if jpeg else graphic.get_data()
    mask = graphic['/SMask'].get_data()
    with pymupdf.open(stream=data, filetype='pdf') as document:
        page = document[0]
        placement = [(image['bbox'], image['transform'], image['width'], image['height'])
                     for image in page.get_image_info()]
        return (samples, mask, graphic['/ColorSpace'], graphic['/BitsPerComponent'],
                placement, tuple(page.mediabox)), page.get_pixmap(alpha=False)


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
    positive = ('orange-jpeg', 'blue-jpeg', 'orange-lossless')
    cases = positive + ('translucent-hole', 'transparent-hole', 'translucent-body', 'broad-fade',
                        'photo', 'gradient', 'white-exterior-label', 'dark-exterior-label',
                        'translucent-exterior-label', 'dark-contour')
    results, failures = [], []
    for case in cases:
        source = fixture(case)
        source_path = scratch / (case + '-source.pdf')
        source_path.write_bytes(source)
        digest = hashlib.sha256(source).hexdigest()
        try:
            inspect_code, inspection, empty = invoke(engine, scratch, source, '--inspect')
            code, details, output = invoke(engine, scratch, source, '--convert')
            assert inspect_code == code and inspection == details and not empty, (code, details)
            if case not in positive:
                assert code == 3 and not output, (code, details)
                result = {'expectedRefusal': True, 'reason': details.strip()}
            else:
                assert code == 0 and output and details['recoloredImages'] == 0, (code, details)
                before, original = facts(source)
                after, dark = facts(output)
                assert before == after, 'Original image/mask samples or placement changed'
                # At this exact one-point-per-sample placement, every fully
                # opaque source sample must retain its independently rendered
                # color, including the internal white label and dark outline.
                alpha = before[1]
                opaque = 0
                for y in range(160):
                    for x in range(240):
                        if alpha[y * 240 + x] == 255:
                            opaque += 1
                            assert original.pixel(x + 30, y + 25) == dark.pixel(x + 30, y + 25), \
                                'Opaque colored body/label pixels changed'
                assert opaque > 160 * 240 // 2
                assert max(dark.pixel(5, 5)) < 60, 'Unrelated paper did not darken'
                original.save(scratch / (case + '-source.png'))
                dark.save(scratch / (case + '-dark.png'))
                (scratch / (case + '-dark.pdf')).write_bytes(output)
                for mode in ('--inspect', '--convert'):
                    repeat_code, repeated, duplicate = invoke(engine, scratch, output, mode)
                    assert repeat_code == 0 and repeated['changedPages'] == 0 and \
                        repeated['alreadyDarkPages'] == 1 and not duplicate, (mode, repeated)
                result = {'expectedRefusal': False, 'imageAndMaskBytesPreserved': True,
                          'opaquePixelsExact': True, 'placementPreserved': True, 'repeatNoOp': True}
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
    print(f'{len(results) - len(failures)}/{len(results)} masked colored-panel checks passed.')
    if failures:
        raise SystemExit(1)


if __name__ == '__main__':
    main()
