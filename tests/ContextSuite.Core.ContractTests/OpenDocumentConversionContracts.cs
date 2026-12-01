using System.IO.Compression;
using System.Text;
using ContextSuite.Core.Analysis;

internal static class OpenDocumentConversionContracts
{
    private const string Prefix = "urn:oasis:names:tc:opendocument:xmlns:";
    private const string Namespaces = "xmlns:office='" + Prefix + "office:1.0' xmlns:text='" + Prefix +
        "text:1.0' xmlns:table='" + Prefix + "table:1.0' xmlns:draw='" + Prefix + "drawing:1.0' xmlns:style='" +
        Prefix + "style:1.0' xmlns:presentation='" + Prefix + "presentation:1.0' xmlns:fo='" + Prefix +
        "xsl-fo-compatible:1.0' xmlns:svg='" + Prefix + "svg-compatible:1.0' xmlns:of='urn:oasis:names:tc:opendocument:xmlns:of:1.2' " +
        "xmlns:meta='" + Prefix + "meta:1.0' xmlns:config='" + Prefix + "config:1.0' xmlns:xlink='http://www.w3.org/1999/xlink'";

    public static async Task RunAsync(Action<bool, string> check)
    {
        foreach (var format in new[] { "odt", "ods", "odp" })
        {
            var bytes = Fixture(format);
            using var input = new MemoryStream(bytes, writable: false);
            var original = bytes.ToArray();
            var result = await OpenDocumentConversionInspection.ReadAsync(input, CancellationToken.None);
            check(result.Format == format && result.Refusal is null && !result.HasFormulas &&
                result.VisibleSlides == (format == "odp" ? 2 : null), "ODF conversion: ordinary " + format + " exact package admission");
            check(bytes.SequenceEqual(original) && input.CanRead, "ODF conversion: inspection retains caller stream and bytes for " + format);
        }
        await Accept("ods", "<table:table table:name='Sheet1'><table:table-row><table:table-cell table:formula='of:=SUM([.A1:.B1])+1' office:value-type='float' office:value='4'><text:p>4</text:p></table:table-cell></table:table-row></table:table>",
            result => result.HasFormulas, "basic local formula is detected");
        await Accept("ods", "<table:table table:name='Sheet1'><table:table-row><table:table-cell xmlns:f='urn:oasis:names:tc:opendocument:xmlns:of:1.2' table:formula='f:=SUM(1;2)'/></table:table-row></table:table>",
            result => result.HasFormulas, "OpenFormula namespace identity permits an alternate prefix");
        await Accept("ods", "<table:table table:name='Sheet1'><table:table-row-group><table:table-row><table:table-cell office:value-type='float' office:value='3'/></table:table-row></table:table-row-group></table:table>",
            _ => true, "grouped spreadsheet rows remain supported");
        await Accept("odt", "<text:p><text:a xlink:href='https://example.com/document'>Passive web link</text:a></text:p>",
            _ => true, "passive hyperlink is allowed");
        await Accept("odt", "<office:scripts/><office:forms/><office:event-listeners/><text:p>Passive containers</text:p>",
            _ => true, "empty standard active-content containers are harmless");
        await Accept("ods", "<table:table table:name='Sheet1'/><table:named-expressions/>",
            _ => true, "empty standard named-expression container is harmless");
        await Accept("ods", "<table:table table:name='Sheet1'><table:table-row><table:table-cell xmlns:calcext='urn:org:documentfoundation:names:experimental:calc:xmlns:calcext:1.0' calcext:value-type='float' office:value-type='float' office:value='1'/></table:table-row></table:table>",
            _ => true, "known LibreOffice cell type attribute is harmless");
        using (var image = new MemoryStream(ImageFixture(valid: true), writable: false))
            check((await OpenDocumentConversionInspection.ReadAsync(image, CancellationToken.None)).Refusal is null,
                "ODF conversion: declared internal PNG image is admitted");
        using (var image = new MemoryStream(ImageFixture(valid: false), writable: false))
            check((await OpenDocumentConversionInspection.ReadAsync(image, CancellationToken.None)).Refusal is not null,
                "ODF conversion: image signature must agree with manifest type");
        await Accept("odp", "<draw:page draw:name='Visible' draw:style-name='shown'/><draw:page draw:name='Hidden' draw:style-name='hidden'/>",
            result => result.VisibleSlides == 1, "hidden slide resolves through content automatic page style",
            "<style:style style:name='shown' style:family='drawing-page'/><style:style style:name='hidden' style:family='drawing-page'><style:drawing-page-properties presentation:visibility='hidden'/></style:style>");

        var refusals = new (string Label, byte[] Bytes)[]
        {
            ("template MIME", Fixture("odt", mime: "application/vnd.oasis.opendocument.text-template")),
            ("wrong body family", Fixture("odt", extraParts: [("content.xml", Xml("document-content", "<office:body><office:spreadsheet/></office:body>"))])),
            ("wrong manifest MIME", Fixture("odt", extraParts: [("META-INF/manifest.xml", Manifest("application/vnd.oasis.opendocument.spreadsheet"))])),
            ("signature package", Fixture("odt", extraParts: [("META-INF/documentsignatures.xml", "<signatures/>")])),
            ("path traversal", Fixture("odt", extraParts: [("../outside.xml", "<outside/>")])),
            ("absolute path", Fixture("odt", extraParts: [("C:/outside.xml", "<outside/>")])),
            ("encoded traversal", Fixture("odt", extraParts: [("Pictures/%2e%2e/out.png", "bad")])),
            ("case duplicate", Fixture("odt", extraParts: [("Content.xml", "<outside/>")])),
            ("encryption", Fixture("odt", extraParts: [("META-INF/manifest.xml", Manifest(Mime("odt")).Replace("manifest:full-path='content.xml' manifest:media-type='text/xml'/>", "manifest:full-path='content.xml' manifest:media-type='text/xml'><manifest:encryption-data/></manifest:file-entry>"))])),
            ("DTD", Fixture("odt", extraParts: [("content.xml", "<!DOCTYPE doc [<!ENTITY x 'bad'>]>" + Xml("document-content", "<office:body><office:text><text:p>&x;</text:p></office:text></office:body>"))])),
            ("malformed styles", Fixture("odt", extraParts: [("styles.xml", "<broken")])),
            ("part budget", Fixture("odt", extraParts: [("meta.xml", Xml("document-meta", new string('x', 270000)))])),
            ("unknown extension", Fixture("odt", "<text:p><unknown:content xmlns:unknown='https://example.com/extension'/></text:p>")),
            ("script settings", Fixture("odt", extraParts: [("settings.xml", Xml("document-settings", "<office:settings><config:config-item config:name='ScriptURL' config:type='string'>vnd.sun.star.script:Run</config:config-item></office:settings>"))])),
            ("script", Fixture("odt", "<office:scripts><office:script/></office:scripts>")),
            ("events", Fixture("odt", "<office:event-listeners><office:event-listener/></office:event-listeners>")),
            ("forms", Fixture("odt", "<office:forms><office:form/></office:forms>")),
            ("spoofed formula prefix", Fixture("ods", "<table:table table:name='Sheet1'><table:table-row><table:table-cell xmlns:of='https://example.com/not-openformula' table:formula='of:=SUM(1;2)'/></table:table-row></table:table>")),
            ("object", Fixture("odt", "<draw:object xlink:href='Object1'/>")),
            ("plugin", Fixture("odt", "<draw:plugin/>")),
            ("tracked changes", Fixture("odt", "<text:tracked-changes/>")),
            ("spreadsheet tracked changes", Fixture("ods", "<table:tracked-changes><table:cell-content-change/></table:tracked-changes>")),
            ("standalone spreadsheet change record", Fixture("ods", "<table:deletion/>")),
            ("text DDE declarations", Fixture("odt", "<text:dde-connection-decls><text:dde-connection-decl text:name='Remote' office:dde-application='soffice' office:dde-topic='file:///outside.ods' office:dde-item='Sheet1.A1'/></text:dde-connection-decls><text:p><text:dde-connection text:connection-name='Remote'>Cached</text:dde-connection></text:p>")),
            ("standalone text DDE field", Fixture("odt", "<text:p><text:dde-connection text:connection-name='Remote'>Cached</text:dde-connection></text:p>")),
            ("DDE source attributes", Fixture("odt", "<text:p office:dde-topic='file:///outside.ods'>Cached</text:p>")),
            ("remote image", Fixture("odt", "<draw:frame><draw:image xlink:href='https://example.com/picture.png'/></draw:frame>")),
            ("missing image", Fixture("odt", "<draw:frame><draw:image xlink:href='Pictures/missing.png'/></draw:frame>")),
            ("file hyperlink", Fixture("odt", "<text:p><text:a xlink:href='file:///C:/secret'>Local link</text:a></text:p>")),
            ("animated presentation", Fixture("odp", "<draw:page draw:name='Slide1'/><presentation:animations/>")),
            ("all hidden slides", Fixture("odp", "<draw:page draw:name='Hidden' draw:style-name='hidden'/>",
                "<style:style style:name='hidden' style:family='drawing-page'><style:drawing-page-properties presentation:visibility='hidden'/></style:style>")),
            ("direct slide visibility", Fixture("odp", "<draw:page draw:name='Hidden' presentation:visibility='hidden'/>")),
            ("common page style visibility", Fixture("odp", "<draw:page draw:name='Hidden' draw:style-name='common'/>",
                extraParts: [("styles.xml", Xml("document-styles", "<office:styles><style:style style:name='common' style:family='drawing-page'><style:drawing-page-properties presentation:visibility='hidden'/></style:style></office:styles>"))])),
            ("inherited page visibility", Fixture("odp", "<draw:page draw:name='Child' draw:style-name='child'/>",
                "<style:style style:name='parent' style:family='drawing-page'><style:drawing-page-properties presentation:visibility='hidden'/></style:style><style:style style:name='child' style:family='drawing-page' style:parent-style-name='parent'/>")),
            ("missing page style", Fixture("odp", "<draw:page draw:name='Slide1' draw:style-name='missing'/>")),
            ("cyclic page style", Fixture("odp", "<draw:page draw:name='Slide1' draw:style-name='cycle'/>",
                "<style:style style:name='cycle' style:family='drawing-page' style:parent-style-name='cycle'/>")),
            ("protected sheet", Fixture("ods", "<table:table table:name='Sheet1' table:protected='true'/>")),
            ("nested spreadsheet table", Fixture("ods", "<table:table table:name='Outer'><table:table-row><table:table-cell><table:table table:name='Inner'><table:table-row><table:table-cell office:value-type='float' office:value='1'/></table:table-row></table:table></table:table-cell></table:table-row></table:table>")),
            ("misplaced spreadsheet table", Fixture("ods", "<table:table-row-group><table:table table:name='Misplaced'/></table:table-row-group>")),
            ("DDE source", Fixture("ods", "<table:dde-links/>")),
            ("named expression", Fixture("ods", "<table:named-expressions><table:named-expression table:name='External' table:expression='of:=DDE(1;2;3)'/></table:named-expressions>")),
            ("external sheet source", Fixture("ods", "<table:table table:name='Sheet1'><table:table-source xlink:href='file:///C:/secret'/></table:table>")),
            ("row repetition", Fixture("ods", "<table:table table:name='Sheet1'><table:table-row table:number-rows-repeated='100001'><table:table-cell/></table:table-row></table:table>")),
            ("expanded cell budget", Fixture("ods", "<table:table table:name='Sheet1'><table:table-row table:number-rows-repeated='100000'><table:table-cell table:number-columns-repeated='20'/></table:table-row></table:table>")),
            ("invalid repetition", Fixture("ods", "<table:table table:name='Sheet1'><table:table-row table:number-rows-repeated='-1'/></table:table>")),
            ("non ODF bytes", Encoding.UTF8.GetBytes("Not a document"))
        };
        foreach (var (label, bytes) in refusals)
        {
            using var stream = new MemoryStream(bytes, writable: false);
            var result = await OpenDocumentConversionInspection.ReadAsync(stream, CancellationToken.None);
            check(result.Refusal is not null, "ODF conversion: refuses " + label);
        }
        foreach (var formula in new[] { "of:=DDE(1;2;3)", "of:=WEBSERVICE(&quot;https://example.com&quot;)",
            "of:=['file:///outside.ods'#$Sheet1.A1]", "of:=COM.MICROSOFT.FUNCTION(1)", "=SUM(1;2)" })
        {
            using var stream = new MemoryStream(Fixture("ods", "<table:table table:name='Sheet1'><table:table-row><table:table-cell table:formula='" + formula.Replace("'", "&apos;") + "'/></table:table-row></table:table>"));
            check((await OpenDocumentConversionInspection.ReadAsync(stream, CancellationToken.None)).Refusal is not null,
                "ODF conversion: refuses external or unreviewed formula " + formula);
        }
        using var cancellation = new CancellationTokenSource();
        cancellation.Cancel();
        try
        {
            using var stream = new MemoryStream(Fixture("odt"));
            await OpenDocumentConversionInspection.ReadAsync(stream, cancellation.Token);
            check(false, "ODF conversion: cancellation must propagate");
        }
        catch (OperationCanceledException) { check(true, "ODF conversion: cancellation propagates"); }

        async Task Accept(string format, string body, Func<OpenDocumentConversionInspection, bool> predicate, string label, string? styles = null)
        {
            using var stream = new MemoryStream(Fixture(format, body, styles));
            var result = await OpenDocumentConversionInspection.ReadAsync(stream, CancellationToken.None);
            check(result.Refusal is null && predicate(result), "ODF conversion: " + label + (result.Refusal is null ? "" : ": " + result.Refusal));
        }
    }

    // Authored ODF packages, shared by admission contracts and real-engine tests.
    // Extra parts replace core parts when constructing deliberately invalid cases.
    public static byte[] Fixture(string format, string? body = null, string? styles = null, string? mime = null,
        params (string Name, string Text)[] extraParts)
    {
        var family = format switch { "odt" => "text", "ods" => "spreadsheet", "odp" => "presentation",
            _ => throw new ArgumentException("Choose an ODF family.", nameof(format)) };
        body ??= format switch
        {
            "odt" => "<text:h text:outline-level='1'>Context Suite ODT</text:h><text:p>Authored OpenDocument text.</text:p>",
            "ods" => "<table:table table:name='Sheet1'><table:table-row><table:table-cell office:value-type='string'><text:p>Context Suite ODS</text:p></table:table-cell><table:table-cell office:value-type='float' office:value='257'><text:p>257</text:p></table:table-cell></table:table-row></table:table>",
            _ => "<draw:page draw:name='Slide1' draw:style-name='page' draw:master-page-name='Default'><draw:frame svg:x='2cm' svg:y='2cm' svg:width='20cm' svg:height='3cm'><draw:text-box><text:p>Context Suite ODP first slide</text:p></draw:text-box></draw:frame></draw:page><draw:page draw:name='Slide2' draw:style-name='page' draw:master-page-name='Default'><draw:frame svg:x='2cm' svg:y='2cm' svg:width='20cm' svg:height='3cm'><draw:text-box><text:p>Context Suite ODP second slide</text:p></draw:text-box></draw:frame></draw:page>"
        };
        var parts = new Dictionary<string, string>(StringComparer.Ordinal)
        {
            ["mimetype"] = mime ?? Mime(format),
            ["META-INF/manifest.xml"] = Manifest(mime ?? Mime(format)),
            ["content.xml"] = Xml("document-content", "<office:automatic-styles><style:style style:name='page' style:family='drawing-page'/>" + (format == "odp" ? styles ?? "" : "") + "</office:automatic-styles><office:body><office:" + family + ">" + body + "</office:" + family + "></office:body>"),
            ["styles.xml"] = Xml("document-styles", "<office:styles>" + (format == "odp" ? "" : styles ?? "") + "</office:styles><office:automatic-styles><style:page-layout style:name='layout'><style:page-layout-properties fo:page-width='21cm' fo:page-height='29.7cm' fo:margin='2cm'/></style:page-layout></office:automatic-styles><office:master-styles><style:master-page style:name='Default' style:page-layout-name='layout'/></office:master-styles>"),
            ["meta.xml"] = Xml("document-meta", "<office:meta><meta:generator>Context Suite authored fixture</meta:generator></office:meta>"),
            ["settings.xml"] = Xml("document-settings", "<office:settings/>")
        };
        foreach (var (name, text) in extraParts) parts[name] = text;
        using var output = new MemoryStream();
        using (var archive = new ZipArchive(output, ZipArchiveMode.Create, leaveOpen: true))
        foreach (var (name, text) in parts)
        {
            var entry = archive.CreateEntry(name, name == "mimetype" ? CompressionLevel.NoCompression : CompressionLevel.Optimal);
            using var writer = new StreamWriter(entry.Open(), new UTF8Encoding(false));
            writer.Write(text);
        }
        return output.ToArray();
    }

    private static string Mime(string format) => "application/vnd.oasis.opendocument." +
        (format == "odt" ? "text" : format == "ods" ? "spreadsheet" : "presentation");

    private static string Xml(string root, string contents) => "<?xml version='1.0' encoding='UTF-8'?><office:" + root + " " + Namespaces +
        " office:version='1.3'>" + contents + "</office:" + root + ">";

    private static string Manifest(string mime) => "<?xml version='1.0' encoding='UTF-8'?><manifest:manifest xmlns:manifest='" +
        Prefix + "manifest:1.0' manifest:version='1.3'><manifest:file-entry manifest:full-path='/' manifest:media-type='" + mime + "'/>" +
        string.Concat(new[] { "content.xml", "styles.xml", "meta.xml", "settings.xml" }.Select(name =>
            "<manifest:file-entry manifest:full-path='" + name + "' manifest:media-type='text/xml'/>")) + "</manifest:manifest>";

    private static byte[] ImageFixture(bool valid)
    {
        var manifest = Manifest(Mime("odt")).Replace("</manifest:manifest>",
            "<manifest:file-entry manifest:full-path='Pictures/pixel.png' manifest:media-type='image/png'/></manifest:manifest>");
        var source = Fixture("odt", "<draw:frame svg:width='1cm' svg:height='1cm'><draw:image xlink:href='Pictures/pixel.png'/></draw:frame>",
            extraParts: [("META-INF/manifest.xml", manifest)]);
        using var output = new MemoryStream();
        output.Write(source);
        using (var archive = new ZipArchive(output, ZipArchiveMode.Update, leaveOpen: true))
        {
            using var image = archive.CreateEntry("Pictures/pixel.png").Open();
            image.Write(valid ? Convert.FromBase64String("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jRZkAAAAASUVORK5CYII=") : "Not an image"u8.ToArray());
        }
        return output.ToArray();
    }
}
