"""Preserve isolated opaque photo covers and bound nonmiter hidden strokes.

All JPEG samples, covers, text, and triangles are independently authored.
Requires Pillow, PyMuPDF, and pypdf and a fresh repository-local scratch directory.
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
from PIL import Image
from pypdf import PdfReader, PdfWriter
from pypdf.generic import (DecodedStreamObject, DictionaryObject, NameObject,
                           NumberObject)


REPOSITORY = Path(__file__).resolve().parents[2]


def dictionary(**entries):
    return DictionaryObject({NameObject("/" + key): value for key, value in entries.items()})


def stream(writer, data, **entries):
    result = DecodedStreamObject()
    result.set_data(data)
    result.update(dictionary(**entries))
    return writer._add_object(result)


def fixture(case):
    writer = PdfWriter()
    page = writer.add_blank_page(width=300, height=200)
    photo = Image.new("RGB", (140, 90))
    photo.putdata([(35 + (x * 7 + y * 13) % 155, 40 + (x * 11 + y * 5) % 150,
                    45 + (x * 3 + y * 17) % 145) for y in range(90) for x in range(140)])
    encoded = io.BytesIO()
    photo.save(encoded, format="JPEG", quality=94, subsampling=0)
    image = stream(writer, encoded.getvalue(), Type=NameObject("/XObject"),
                   Subtype=NameObject("/Image"), Width=NumberObject(140), Height=NumberObject(90),
                   BitsPerComponent=NumberObject(8), ColorSpace=NameObject("/DeviceRGB"),
                   Filter=NameObject("/DCTDecode"))
    font = writer._add_object(dictionary(Type=NameObject("/Font"), Subtype=NameObject("/Type1"),
                                        BaseFont=NameObject("/Helvetica")))
    resources = dictionary(XObject=dictionary(Photo=image), Font=dictionary(F1=font))
    content = "q 1 1 1 rg 0 0 300 200 re f Q\n"
    triangle = case.startswith("hidden-")
    if case == "mixed-stroke-cover":
        content += "q 190 0 0 140 20 30 cm /Photo Do Q\n"
        # One operator paints both a white cover and a distinct black border.
        # The border crosses the photo edge onto original white page paper;
        # preserving that black outer half on dark paper would weaken it.
        content += "q 1 1 1 rg 0 0 0 RG 4 w 170 70 110 80 re B Q\n"
        content += "q 0 0 0 rg BT /F1 16 Tf 180 108 Td (LABEL) Tj ET Q\n"
    elif triangle:
        join = 0 if case == "hidden-miter" else 2 if case == "hidden-bevel" else 1
        if case == "hidden-round-gstate":
            resources[NameObject("/ExtGState")] = dictionary(Join=writer._add_object(dictionary(
                Type=NameObject("/ExtGState"), LJ=NumberObject(join))))
            style = "/Join gs"
        else:
            style = f"{join} j"
        # The round/bevel stroke, including square-cap overbounds, stays inside
        # the later image. The conservative miter-limit bound remains outside.
        content += f"q 0 0 0 RG 2 w 20 M {style} 52 44 m 245 44 l 245 155 l h S Q\n"
        content += "q 200 0 0 120 50 40 cm /Photo Do Q\n"
        # This annotation requires preserving its complete photo composite.
        content += "q 0 0 0 rg BT /F1 12 Tf 1 0 0 1 100 100 Tm (Label) Tj ET Q\n"
    else:
        # An 84%-page JPEG prevents the 80%-bounded composite fallback from
        # disguising failure of the isolated-cover proof.
        content += "q 280 0 0 180 10 10 cm /Photo Do Q\n"
        width = 4 if case == "isolated-wide-cover" else 2
        # Keep fill and border as separate operations: preserving the fill must
        # not silently preserve its distinct stroke without the matching proof.
        content += f"q 1 1 1 rg 60 60 80 40 re f 1 1 1 RG {width} w 60 60 80 40 re S Q\n"
        if case in ("later-label", "crossing-label"):
            text_x = 125 if case == "crossing-label" else 75
            content += f"q 0 0 0 rg BT /F1 12 Tf 1 0 0 1 {text_x} 75 Tm (Label) Tj ET Q\n"
    page[NameObject("/Resources")] = resources
    page[NameObject("/Contents")] = stream(writer, content.encode("ascii"))
    result = io.BytesIO()
    writer.write(result)
    return result.getvalue()


def invoke(engine, scratch, source, mode):
    with tempfile.TemporaryFile(dir=scratch) as file:
        file.write(source)
        file.seek(0)
        process = subprocess.run([str(engine), mode], stdin=file, capture_output=True, timeout=45)
        file.seek(0)
        assert file.read() == source, "Native host changed the source"
    if process.returncode:
        assert not process.stdout, "Refusal published bytes"
        return process.returncode, process.stderr.decode(errors="replace").strip(), b""
    assert len(process.stdout) >= 16, "Short native response"
    magic, version, facts_size, pdf_size = struct.unpack_from("<IIII", process.stdout)
    assert (magic, version) == (0x31445043, 1)
    assert len(process.stdout) == 16 + facts_size + pdf_size
    return 0, json.loads(process.stdout[16:16 + facts_size]), process.stdout[16 + facts_size:]


def geometry_and_jpeg(data):
    parsed = PdfReader(io.BytesIO(data)).pages[0]
    jpeg = parsed["/Resources"]["/XObject"]["/Photo"]._data
    with pymupdf.open(stream=data, filetype="pdf") as document:
        page = document[0]
        glyphs = [(span["font"], span["size"], char, span["opacity"], span["type"])
                  for span in page.get_texttrace() for char in span["chars"]]
        paths = [(path["type"], path["items"], path["width"], path["lineJoin"])
                 for path in page.get_drawings()]
        images = [tuple(bounds) for item in page.get_images(full=True)
                  for bounds in page.get_image_rects(item[0])]
    return glyphs, paths, images, jpeg


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--engine", required=True)
    parser.add_argument("--scratch", required=True)
    args = parser.parse_args()
    engine = Path(args.engine).resolve(strict=True)
    scratch = Path(args.scratch).resolve()
    if not engine.is_file() or scratch.exists() or not scratch.is_relative_to(REPOSITORY / ".codex-temp"):
        raise ValueError("Use an existing engine and a fresh repository-local scratch directory")
    scratch.mkdir(parents=True)
    rows, failures = [], []
    for case in ("isolated-cover", "isolated-wide-cover", "later-label", "crossing-label", "mixed-stroke-cover", "hidden-round", "hidden-bevel",
                 "hidden-round-gstate", "hidden-miter"):
        source = fixture(case)
        (scratch / f"{case}-source.pdf").write_bytes(source)
        try:
            inspect_code, inspection, empty = invoke(engine, scratch, source, "--inspect")
            code, facts, output = invoke(engine, scratch, source, "--convert")
            assert inspect_code == code and inspection == facts and not empty, (inspection, facts)
            negative = case in ("crossing-label", "hidden-miter") or case == "mixed-stroke-cover" and code != 0
            if negative:
                assert code == 3 and not output, (code, facts)
            else:
                assert code == 0 and output and facts["changedPages"] == 1, (code, facts)
                before = geometry_and_jpeg(source)
                after = geometry_and_jpeg(output)
                assert before[0] == after[0] and before[2:] == after[2:], "Glyph/image geometry or JPEG changed"
                # A composite can insert a paper backing; every original path
                # must still remain, in its original order and stroke style.
                remaining = iter(after[1])
                assert all(any(candidate == path for candidate in remaining) for path in before[1]), \
                    "Original path or stroke style changed"
                with pymupdf.open(stream=source, filetype="pdf") as original, \
                        pymupdf.open(stream=output, filetype="pdf") as converted:
                    a = original[0].get_pixmap(matrix=pymupdf.Matrix(2, 2), alpha=False)
                    b = converted[0].get_pixmap(matrix=pymupdf.Matrix(2, 2), alpha=False)
                    rect = before[2][0]
                    left, top, right, bottom = [round(value * 2) for value in rect]
                    assert all(a.pixel(x, y) == b.pixel(x, y)
                               for y in range(top, bottom) for x in range(left, right)), \
                        "Photo/cover composite pixels changed"
                    if case == "mixed-stroke-cover":
                        # A separate complete-scene fallback may safely admit
                        # this case. It must preserve both the black exterior
                        # half-border and its adjacent original light backing.
                        assert all(a.pixel(x, y) == b.pixel(x, y)
                                   for y in range(96, 264) for x in range(552, 566)), \
                            "Mixed-operator exterior border/backdrop contrast changed"
                        backing = [path['rect'] for path in converted[0].get_drawings()
                                   if path['type'] == 'f' and path['fill'] and min(path['fill']) > .7]
                        assert len(backing) == 1 and backing[0] == pymupdf.Rect(19, 29, 283, 171), backing
                        assert all(a.pixel(x, y) == b.pixel(x, y)
                                   for y in range(58, 342) for x in range(38, 566)), \
                            "Complete mixed-operator composite changed appearance"
                        assert max(b.pixel(568, 200)) < 40, "Unrelated paper beyond the backing stayed light"
                    assert min(a.pixel(4, 4)) > 240 and max(b.pixel(4, 4)) < 40, "Unrelated paper stayed light"
                    a.save(scratch / f"{case}-source.png")
                    b.save(scratch / f"{case}-dark.png")
                for mode in ("--inspect", "--convert"):
                    repeat_code, repeat, duplicate = invoke(engine, scratch, output, mode)
                    assert repeat_code == 0 and repeat["changedPages"] == 0 and not duplicate, repeat
                (scratch / f"{case}-dark.pdf").write_bytes(output)
            rows.append({"case": case, "passed": True, "expectedRefusal": negative,
                         "sourceSha256": hashlib.sha256(source).hexdigest()})
            print("PASS", case, flush=True)
        except AssertionError as error:
            failures.append(case)
            rows.append({"case": case, "passed": False, "detail": str(error)})
            print("FAIL", case, error, flush=True)
    (scratch / "results.json").write_text(json.dumps({
        "engine": str(engine), "engineSha256": hashlib.sha256(engine.read_bytes()).hexdigest(),
        "suiteSha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        "results": rows, "failures": failures,
    }, indent=2) + "\n", encoding="utf-8")
    print(f"{len(rows) - len(failures)}/{len(rows)} opaque-overlay checks passed.")
    if failures:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
