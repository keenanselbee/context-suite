"""Check redundant code-line backgrounds and verified empty text runs.

Fixtures are independently authored with ReportLab's bundled Vera font. They
retain all text operators, glyph positions, and drawing geometry after conversion.
Requires ReportLab, PyMuPDF, and pypdf; no lecture document is used.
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
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject, NumberObject
from reportlab.pdfbase.pdfmetrics import registerFont
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen.canvas import Canvas


REPOSITORY = Path(__file__).resolve().parents[2]
FONT_PATH = Path(reportlab.__file__).parent / "fonts" / "Vera.ttf"
BACKGROUND = (.09, .09, .09)
LABEL = (.86, .86, .66)


def fixture(case):
    if case == "unknown-position-space":
        # Standard 14 without /Widths has only bounded approximate advances.
        # A following space at an unresolved position is not verified empty ink.
        writer = PdfWriter()
        page = writer.add_blank_page(width=300, height=200)
        font = DictionaryObject({
            NameObject("/Type"): NameObject("/Font"),
            NameObject("/Subtype"): NameObject("/Type1"),
            NameObject("/BaseFont"): NameObject("/Helvetica"),
        })
        page[NameObject("/Resources")] = DictionaryObject({
            NameObject("/Font"): DictionaryObject({NameObject("/F1"): writer._add_object(font)}),
        })
        content = DecodedStreamObject()
        content.set_data(b"1 1 1 rg 0 0 300 200 re f\n"
                         b".09 .09 .09 rg 30 30 240 130 re f\n"
                         b"1 1 1 rg BT /F1 22 Tf 1 0 0 1 48 85 Tm (g) Tj ( ) Tj ET\n")
        page[NameObject("/Contents")] = writer._add_object(content)
        output = io.BytesIO()
        writer.write(output)
        return output.getvalue()

    output = io.BytesIO()
    canvas = Canvas(output, pagesize=(300, 200), invariant=1, pageCompression=0)
    canvas.setFillColorRGB(1, 1, 1)
    canvas.rect(0, 0, 300, 200, fill=1, stroke=0)
    canvas.setFillColorRGB(*BACKGROUND)
    if case != "missing-backing":
        canvas.rect(30, 30, 240, 130, fill=1, stroke=0)
    canvas.setFont("NestedCodeFixture", 22)
    if case in ("empty-space-run", "unmeasured-space-glyph"):
        canvas.setFillColorRGB(.61, .86, .996)
        canvas.drawString(48, 85, "g")
        canvas.setFillColorRGB(.8, .8, .8)
        text = canvas.beginText(59, 85)
        # The baseline point of this empty glyph lies inside g's ink box.
        # Z must still advance by the original space width across separate Tj.
        text.textOut(" ")
        text.textOut("Z")
        canvas.drawText(text)
    else:
        if case == "changed-color-line":
            canvas.setFillColorRGB(.18, .05, .05)
        canvas.rect(40, 81, 200, 21, fill=1, stroke=0)
        if case == "intervening-paint":
            canvas.setFillColorRGB(.7, .7, .7)
            canvas.rect(49, 82, 7, 14, fill=1, stroke=0)
        canvas.setFillColorRGB(*LABEL)
        canvas.drawString(48, 85, "g_y")
    canvas.save()
    writer = PdfWriter(clone_from=io.BytesIO(output.getvalue()))
    for font in writer.pages[0]["/Resources"]["/Font"].values():
        font = font.get_object()
        if font.get("/Subtype") != "/TrueType":
            continue
        # The full bundled font supplies a supported Unicode cmap. ReportLab's
        # symbolic subset otherwise leaves this mapping unproved by the host.
        program = DecodedStreamObject()
        font_bytes = FONT_PATH.read_bytes()
        program.set_data(font_bytes)
        program[NameObject("/Length1")] = NumberObject(len(font_bytes))
        descriptor = font["/FontDescriptor"]
        descriptor[NameObject("/FontFile2")] = writer._add_object(program)
        descriptor[NameObject("/Flags")] = NumberObject(32)
        if case != "unmeasured-space-glyph":
            font[NameObject("/Encoding")] = NameObject("/WinAnsiEncoding")
        # The negative control leaves /Encoding absent, so a literal space must
        # retain the conservative font-box fallback instead of disappearing.
    result = io.BytesIO()
    writer.write(result)
    return result.getvalue()


def invoke(engine, scratch, source, mode):
    with tempfile.TemporaryFile(dir=scratch) as file:
        file.write(source)
        file.seek(0)
        result = subprocess.run([str(engine), mode], stdin=file, capture_output=True, timeout=45)
        file.seek(0)
        assert file.read() == source, "Native host changed its source input"
    if result.returncode:
        assert not result.stdout, "Refusal published bytes"
        return result.returncode, result.stderr.decode(errors="replace").strip(), b""
    assert len(result.stdout) >= 16, "Short native response"
    magic, version, facts_size, pdf_size = struct.unpack_from("<IIII", result.stdout)
    assert (magic, version) == (0x31445043, 1)
    assert len(result.stdout) == 16 + facts_size + pdf_size
    return 0, json.loads(result.stdout[16:16 + facts_size]), result.stdout[16 + facts_size:]


def geometry(data):
    with pymupdf.open(stream=data, filetype="pdf") as document:
        page = document[0]
        text = [(span["font"], span["size"], char, span["opacity"], span["type"])
                for span in page.get_texttrace() for char in span["chars"]]
        paths = [(path["type"], path["items"], path["width"]) for path in page.get_drawings()]
        return text, paths


def glyph_mask(data):
    with pymupdf.open(stream=data, filetype="pdf") as document:
        image = document[0].get_pixmap(matrix=pymupdf.Matrix(3, 3),
                                      clip=pymupdf.Rect(45, 95, 90, 125), alpha=False)
        samples = image.samples
        return [max(samples[i:i + 3]) > 140 for i in range(0, len(samples), 3)], image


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
    registerFont(TTFont("NestedCodeFixture", str(FONT_PATH)))
    results, failures = [], []
    cases = ("same-color-line", "empty-space-run", "missing-backing", "changed-color-line",
             "intervening-paint", "unmeasured-space-glyph", "unknown-position-space")
    for case in cases:
        source = fixture(case)
        (scratch / f"{case}-source.pdf").write_bytes(source)
        digest = hashlib.sha256(source).hexdigest()
        try:
            inspect_code, inspection, empty = invoke(engine, scratch, source, "--inspect")
            code, facts, output = invoke(engine, scratch, source, "--convert")
            assert inspect_code == code and not empty and inspection == facts, (inspection, facts)
            positive = case in ("same-color-line", "empty-space-run")
            if positive:
                assert code == 0 and output and facts["changedPages"] == 1, (code, facts)
                assert geometry(source) == geometry(output), "Text/glyph positions or paths changed"
                before, original_image = glyph_mask(source)
                after, converted_image = glyph_mask(output)
                assert sum(before) > 100, "Fixture lacks visible text"
                assert sum(a != b for a, b in zip(before, after)) <= 2 + sum(before) * .03, \
                    "Visible glyph footprint changed"
                if case == "same-color-line":
                    # The line's PDF lower edge y=81 is rendered at y=119.
                    below = sum(before[y * original_image.width + x]
                                for y in range(73, original_image.height)
                                for x in range(original_image.width))
                    assert below > 5, "Fixture has no ink below the nested line"
                else:
                    chars = [glyph[2] for glyph in geometry(output)[0]]
                    assert [char[0] for char in chars] == list(map(ord, "g Z")), chars
                    assert chars[2][2][0] > chars[1][2][0] + 6, "Space advance was lost"
                for mode in ("--inspect", "--convert"):
                    repeat_code, repeat, duplicate = invoke(engine, scratch, output, mode)
                    assert repeat_code == 0 and repeat["changedPages"] == 0 and not duplicate, repeat
                (scratch / f"{case}-dark.pdf").write_bytes(output)
                original_image.save(scratch / f"{case}-source.png")
                converted_image.save(scratch / f"{case}-dark.png")
            else:
                assert code == 3 and not output, (code, facts)
                assert "contrast" in facts.lower(), facts
            assert hashlib.sha256(source).hexdigest() == digest
            results.append({"case": case, "passed": True, "expectedRefusal": not positive,
                            "sourceSha256": digest})
            print("PASS", case, flush=True)
        except AssertionError as error:
            failures.append(case)
            results.append({"case": case, "passed": False, "detail": str(error),
                            "sourceSha256": digest})
            print("FAIL", case, error, flush=True)
    (scratch / "results.json").write_text(json.dumps({
        "engine": str(engine), "engineSha256": hashlib.sha256(engine.read_bytes()).hexdigest(),
        "suiteSha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        "results": results, "failures": failures,
    }, indent=2) + "\n", encoding="utf-8")
    print(f"{len(results) - len(failures)}/{len(results)} nested-code checks passed.")
    if failures:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
