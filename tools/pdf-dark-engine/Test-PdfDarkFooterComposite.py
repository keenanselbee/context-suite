"""Preserve a bounded table/footer vector composite without hiding content.

All scenes are independently authored. Uses ReportLab's bundled Vera font,
PyMuPDF, and pypdf; customer lecture files are never read by this suite.
"""

import argparse
import hashlib
import io
import json
import math
from pathlib import Path
import struct
import subprocess
import tempfile
import zlib

import pymupdf
import reportlab
from pypdf import PdfWriter
from pypdf.generic import (ArrayObject, DecodedStreamObject, DictionaryObject,
                           FloatObject, NameObject, NumberObject)
from reportlab.pdfbase.pdfmetrics import registerFont, stringWidth
from reportlab.pdfbase.ttfonts import TTFont


REPOSITORY = Path(__file__).resolve().parents[2]
FONT_PATH = Path(reportlab.__file__).parent / "fonts" / "Vera.ttf"


def dictionary(**entries):
    return DictionaryObject({NameObject("/" + key): value for key, value in entries.items()})


def stream(writer, data, **entries):
    value = DecodedStreamObject()
    value.set_data(data)
    value.update(dictionary(**entries))
    return writer._add_object(value)


def fixture(case):
    writer = PdfWriter()
    page = writer.add_blank_page(width=300, height=200)
    font_bytes = FONT_PATH.read_bytes()
    program = stream(writer, font_bytes, Length1=NumberObject(len(font_bytes)))
    descriptor = writer._add_object(dictionary(
        Type=NameObject("/FontDescriptor"), FontName=NameObject("/BitstreamVeraSans-Roman"),
        Flags=NumberObject(32), FontBBox=ArrayObject([NumberObject(x) for x in (-1021, -463, 1793, 1232)]),
        ItalicAngle=NumberObject(0), Ascent=NumberObject(928), Descent=NumberObject(-236),
        CapHeight=NumberObject(729), StemV=NumberObject(80), FontFile2=program))
    font = writer._add_object(dictionary(
        Type=NameObject("/Font"), Subtype=NameObject("/TrueType"),
        BaseFont=NameObject("/BitstreamVeraSans-Roman"), Encoding=NameObject("/WinAnsiEncoding"),
        FirstChar=NumberObject(32), LastChar=NumberObject(126), FontDescriptor=descriptor,
        Widths=ArrayObject([FloatObject(stringWidth(chr(c), "FooterFixture", 1000)) for c in range(32, 127)])))
    resources = dictionary(Font=dictionary(F1=font))
    shift = 60 if case == "no-lower-margin-seed" else 0
    left, top = (30, 175) if case == "giant-composite" else (120, 62)
    if case == "scaled-paper-ctm":
        # An exporter can paint page paper in large, flipped drawing units.
        # The inserted backing's inverse CTM is serialized to six decimals;
        # repeating that transformed backing must prove actual paint fits its
        # existing boundary, rather than inflate/quantize the boundary again.
        content = "q .001968504 0 0 -.001968504 0 200 cm 1 1 1 rg 0 0 152400 101600 re f Q\n"
    else:
        content = "q 1 1 1 rg 0 0 300 200 re f Q\n"
    content += f"q 1 0 0 1 0 {shift} cm\n"
    content += f".09 .09 .09 rg {left} 2 {300 - left} {top - 2} re f\n"
    content += f"1 1 1 RG 1 w {left} 2 {300 - left} {top - 2} re S\n"
    # A separate code card overlaps the table and belongs to the same scene.
    content += ".09 .09 .09 rg 200 60 80 40 re f\n"
    content += "1 1 1 rg BT /F1 10 Tf 1 0 0 1 210 80 Tm (CODE) Tj ET\n"
    content += f".35 .35 .35 rg BT /F1 10 Tf 1 0 0 1 {left - 3} 5 Tm (9) Tj ET\n"
    content += "Q\n"
    # This earlier visible mark lies inside the connected scene. Inserting the
    # backing after it would erase content and fail the exact-pixel assertion.
    content = content.replace(".09 .09 .09 rg 200", ".8 .1 .1 rg 180 68 12 8 re f\n.09 .09 .09 rg 200")
    content += "0 0 0 rg BT /F1 10 Tf 1 0 0 1 20 165 Tm (Outside) Tj ET\n"
    if case == "unknown-region":
        unknown = writer._add_object(dictionary(Type=NameObject("/Font"), Subtype=NameObject("/Type1"),
                                               BaseFont=NameObject("/Helvetica")))
        resources["/Font"][NameObject("/F2")] = unknown
        content += "0 0 0 rg BT /F2 10 Tf 1 0 0 1 20 145 Tm (a) Tj (b) Tj ET\n"
    if case == "intersecting-image":
        image = stream(writer, zlib.compress(bytes((220, 40, 70)) * 4),
                       Type=NameObject("/XObject"), Subtype=NameObject("/Image"),
                       Width=NumberObject(2), Height=NumberObject(2), BitsPerComponent=NumberObject(8),
                       ColorSpace=NameObject("/DeviceRGB"), Filter=NameObject("/FlateDecode"))
        resources[NameObject("/XObject")] = dictionary(Image=image)
        content += "q 10 0 0 10 220 20 cm /Image Do Q\n"
    page[NameObject("/Resources")] = resources
    page[NameObject("/Contents")] = stream(writer, content.encode("ascii"))
    output = io.BytesIO()
    writer.write(output)
    return output.getvalue()


def invoke(engine, scratch, source, mode):
    with tempfile.TemporaryFile(dir=scratch) as file:
        file.write(source)
        file.seek(0)
        process = subprocess.run([str(engine), mode], stdin=file, capture_output=True, timeout=45)
        file.seek(0)
        assert file.read() == source, "Source input changed"
    if process.returncode:
        assert not process.stdout, "Refusal published bytes"
        return process.returncode, process.stderr.decode(errors="replace").strip(), b""
    assert len(process.stdout) >= 16
    magic, version, facts_size, pdf_size = struct.unpack_from("<IIII", process.stdout)
    assert (magic, version) == (0x31445043, 1)
    assert len(process.stdout) == 16 + facts_size + pdf_size
    return 0, json.loads(process.stdout[16:16 + facts_size]), process.stdout[16 + facts_size:]


def appearance(data):
    with pymupdf.open(stream=data, filetype="pdf") as document:
        page = document[0]
        glyphs = [(span["font"], span["size"], char) for span in page.get_texttrace()
                  for char in span["chars"]]
        paths = [(path["type"], path["items"], path["width"], path["lineJoin"])
                 for path in page.get_drawings()]
        rectangles = [path["rect"] for path in page.get_drawings()]
        pixels = page.get_pixmap(matrix=pymupdf.Matrix(2, 2), alpha=False)
    return glyphs, paths, rectangles, pixels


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
    registerFont(TTFont("FooterFixture", str(FONT_PATH)))
    rows, failures = [], []
    for case in ("footer-table", "scaled-paper-ctm", "no-lower-margin-seed", "unknown-region",
                 "intersecting-image", "giant-composite"):
        source = fixture(case)
        (scratch / f"{case}-source.pdf").write_bytes(source)
        try:
            inspect_code, inspection, empty = invoke(engine, scratch, source, "--inspect")
            code, facts, output = invoke(engine, scratch, source, "--convert")
            assert inspect_code == code and inspection == facts and not empty, (inspection, facts)
            if case not in ("footer-table", "scaled-paper-ctm"):
                assert code == 3 and not output, (code, facts)
            else:
                assert code == 0 and output and facts["changedPages"] == 1, (code, facts)
                before, after = appearance(source), appearance(output)
                assert before[0] == after[0], "Glyphs or positions changed"
                assert len(after[1]) == len(before[1]) + 1, "Expected exactly one backing"
                # The original full-page paper remains first, followed by the
                # inserted backing and every original path in its original order.
                assert after[1][0] == before[1][0] and after[1][2:] == before[1][1:], "Original paths changed"
                rect = after[2][1]
                assert rect.get_area() <= 300 * 200 * .65, rect
                left, top = max(0, math.ceil(rect.x0 * 2)), max(0, math.ceil(rect.y0 * 2))
                right = min(before[3].width, math.floor(rect.x1 * 2))
                bottom = min(before[3].height, math.floor(rect.y1 * 2))
                assert all(before[3].pixel(x, y) == after[3].pixel(x, y)
                           for y in range(top, bottom) for x in range(left, right)), \
                    "Backing overwrote content or changed the original vector scene"
                assert min(before[3].pixel(10, 10)) > 240 and max(after[3].pixel(10, 10)) < 40
                for mode in ("--inspect", "--convert"):
                    repeat_code, repeat, duplicate = invoke(engine, scratch, output, mode)
                    assert repeat_code == 0 and repeat["changedPages"] == 0 and not duplicate, repeat
                (scratch / f"{case}-dark.pdf").write_bytes(output)
                before[3].save(scratch / f"{case}-source.png")
                after[3].save(scratch / f"{case}-dark.png")
            rows.append({"case": case, "passed": True, "sourceSha256": hashlib.sha256(source).hexdigest()})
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
    print(f"{len(rows) - len(failures)}/{len(rows)} footer-composite checks passed.")
    if failures:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
