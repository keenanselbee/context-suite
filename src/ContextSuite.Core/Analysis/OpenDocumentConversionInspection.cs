using System.Buffers.Binary;
using System.Globalization;
using System.Text;
using System.Text.RegularExpressions;
using System.Xml;
using System.Xml.Linq;

namespace ContextSuite.Core.Analysis;

// Conversion admission for a bounded, passive ODF subset. This is neither a
// renderer fidelity certificate nor a replacement for isolated engine execution.
public sealed record OpenDocumentConversionInspection(string? Format, string? Refusal, bool HasFormulas = false,
    int? VisibleSlides = null)
{
    private const string Prefix = "urn:oasis:names:tc:opendocument:xmlns:";
    private static readonly XNamespace Office = Prefix + "office:1.0", Manifest = Prefix + "manifest:1.0",
        Table = Prefix + "table:1.0", Draw = Prefix + "drawing:1.0", Style = Prefix + "style:1.0",
        Presentation = Prefix + "presentation:1.0", Text = Prefix + "text:1.0", Link = "http://www.w3.org/1999/xlink";
    private static readonly HashSet<string> Namespaces = new(StringComparer.Ordinal)
    {
        Prefix + "office:1.0", Prefix + "manifest:1.0", Prefix + "table:1.0", Prefix + "drawing:1.0",
        Prefix + "style:1.0", Prefix + "presentation:1.0", Prefix + "text:1.0", Prefix + "meta:1.0",
        Prefix + "config:1.0", Prefix + "datastyle:1.0", Prefix + "chart:1.0",
        "urn:oasis:names:tc:opendocument:xmlns:xsl-fo-compatible:1.0",
        "urn:oasis:names:tc:opendocument:xmlns:svg-compatible:1.0", "http://purl.org/dc/elements/1.1/",
        "http://www.w3.org/1998/Math/MathML", "urn:org:documentfoundation:names:experimental:office:xmlns:loext:1.0"
    };
    private static readonly HashSet<string> Functions = new(StringComparer.OrdinalIgnoreCase)
    {
        "SUM", "MIN", "MAX", "AVERAGE", "COUNT", "COUNTA", "IF", "AND", "OR", "NOT", "ABS", "ROUND",
        "ROUNDUP", "ROUNDDOWN", "INT", "MOD", "PRODUCT", "SUMIF", "COUNTIF", "DATE", "TIME", "YEAR",
        "MONTH", "DAY", "HOUR", "MINUTE", "SECOND", "TRUE", "FALSE", "CONCATENATE", "LEN", "LEFT", "RIGHT"
    };

    public static async Task<OpenDocumentConversionInspection> ReadAsync(Stream input, CancellationToken token)
    {
        token.ThrowIfCancellationRequested();
        string? format = null;
        try
        {
            if (!input.CanRead || !input.CanSeek) throw new InvalidDataException("A readable, seekable document is required.");
            input.Position = 0;
            var first = new byte[38];
            await input.ReadExactlyAsync(first, token);
            if (BinaryPrimitives.ReadUInt32LittleEndian(first) != 0x04034b50 ||
                BinaryPrimitives.ReadUInt16LittleEndian(first.AsSpan(8)) != 0 ||
                BinaryPrimitives.ReadUInt16LittleEndian(first.AsSpan(26)) != 8 ||
                BinaryPrimitives.ReadUInt16LittleEndian(first.AsSpan(28)) != 0 ||
                !first.AsSpan(30, 8).SequenceEqual("mimetype"u8))
                throw new InvalidDataException("OpenDocument mimetype must be the first, stored package member.");
            var package = new DocumentPackageReader(input, 0, token);
            await package.InitializeAsync();
            foreach (var name in package.Names)
                if (!SafePath(name.TrimEnd('/'))) throw new InvalidDataException("Unsafe OpenDocument package path.");
            var mime = new UTF8Encoding(false, true).GetString(await package.ReadPartAsync("mimetype"));
            format = mime switch
            {
                "application/vnd.oasis.opendocument.text" => "odt",
                "application/vnd.oasis.opendocument.spreadsheet" => "ods",
                "application/vnd.oasis.opendocument.presentation" => "odp",
                _ => throw new InvalidDataException("Choose an ordinary ODT, ODS, or ODP document; templates and flat XML are unsupported.")
            };
            var manifest = Parse(await package.ReadPartAsync("META-INF/manifest.xml"));
            if (manifest.Name != Manifest + "manifest") throw new InvalidDataException("Invalid OpenDocument manifest root.");
            var declarations = new Dictionary<string, string>(StringComparer.Ordinal);
            foreach (var entry in manifest.Elements())
            {
                token.ThrowIfCancellationRequested();
                if (entry.Name != Manifest + "file-entry" || entry.HasElements)
                    throw new InvalidDataException("Encrypted or unsupported OpenDocument manifest declarations cannot be converted.");
                var path = (string?)entry.Attribute(Manifest + "full-path") ?? "";
                var type = (string?)entry.Attribute(Manifest + "media-type") ?? "";
                if (path != "/" && !SafePath(path.TrimEnd('/')) || !declarations.TryAdd(path, type))
                    throw new InvalidDataException("Ambiguous or unsafe OpenDocument manifest paths.");
                if (path != "/" && !path.EndsWith('/') && !package.Contains(path))
                    throw new InvalidDataException("OpenDocument manifest refers to a missing part.");
            }
            if (!declarations.TryGetValue("/", out var rootMime) || rootMime != mime ||
                !declarations.TryGetValue("content.xml", out var contentMime) || contentMime != "text/xml")
                throw new InvalidDataException("OpenDocument MIME, manifest, and content declarations must agree.");

            var documents = new Dictionary<string, XElement>(StringComparer.Ordinal);
            foreach (var name in package.Names)
            {
                token.ThrowIfCancellationRequested();
                if (name.EndsWith('/') || name is "mimetype" or "META-INF/manifest.xml") continue;
                if (!declarations.TryGetValue(name, out var type)) throw new InvalidDataException("Undeclared OpenDocument package part.");
                if (name is "content.xml" or "styles.xml" or "settings.xml" or "meta.xml")
                {
                    if (type != "text/xml") throw new InvalidDataException("Unsupported OpenDocument XML media type.");
                    var xml = Parse(await package.ReadPartAsync(name));
                    var root = name switch { "content.xml" => "document-content", "styles.xml" => "document-styles",
                        "settings.xml" => "document-settings", _ => "document-meta" };
                    if (xml.Name != Office + root) throw new InvalidDataException("Conflicting OpenDocument XML root.");
                    documents.Add(name, xml);
                }
                else if (!(name.StartsWith("Pictures/", StringComparison.Ordinal) || name == "Thumbnails/thumbnail.png") ||
                    type is not ("image/png" or "image/jpeg"))
                    throw new InvalidDataException("This OpenDocument contains an unsupported embedded part. Export its PDF from the authoring application.");
            }
            var content = documents["content.xml"];
            var bodies = content.Elements(Office + "body").ToArray();
            var family = format switch { "odt" => "text", "ods" => "spreadsheet", _ => "presentation" };
            if (bodies.Length != 1 || bodies[0].Elements().Count() != 1 || bodies[0].Elements().Single().Name != Office + family)
                throw new InvalidDataException("OpenDocument body does not agree with its MIME family.");
            var body = bodies[0].Elements().Single();
            if (format == "ods" && content.Descendants(Table + "table").Any(table => table.Parent != body))
                throw new InvalidDataException("Nested or misplaced spreadsheet tables cannot be inspected reliably.");
            var images = new HashSet<string>(StringComparer.Ordinal);
            var formulas = false;
            long cells = 0;
            foreach (var xml in documents.Values)
            foreach (var element in xml.DescendantsAndSelf())
            {
                token.ThrowIfCancellationRequested();
                if (!Namespaces.Contains(element.Name.NamespaceName))
                    throw new InvalidDataException("This OpenDocument uses unsupported extension content.");
                CheckElement(element);
                foreach (var attribute in element.Attributes())
                {
                    if (attribute.IsNamespaceDeclaration) continue;
                    if (HarmlessExtensionAttribute(attribute)) continue;
                    if (attribute.Name.NamespaceName.Length != 0 && attribute.Name.Namespace != Link &&
                        attribute.Name.Namespace != XNamespace.Xml && !Namespaces.Contains(attribute.Name.NamespaceName))
                        throw new InvalidDataException("This OpenDocument uses unsupported extension attributes.");
                    if (attribute.Name.NamespaceName.EndsWith("loext:1.0", StringComparison.Ordinal))
                        throw new InvalidDataException("This OpenDocument uses unverified extension attributes.");
                    if (attribute.Name == Link + "href")
                    {
                        if (element.Name == Text + "a")
                        {
                            if (!PassiveHyperlink(attribute.Value)) throw new InvalidDataException("Unsupported document hyperlink target.");
                        }
                        else if (element.Name == Draw + "image")
                        {
                            var path = attribute.Value.StartsWith("./", StringComparison.Ordinal) ? attribute.Value[2..] : attribute.Value;
                            if (!SafePath(path) || !path.StartsWith("Pictures/", StringComparison.Ordinal) ||
                                !declarations.TryGetValue(path, out var imageType) || imageType is not ("image/png" or "image/jpeg"))
                                throw new InvalidDataException("Linked or unsupported document images cannot be converted.");
                            images.Add(path);
                        }
                        else throw new InvalidDataException("External or embedded linked content is unsupported.");
                    }
                    if (attribute.Name.Namespace == Table && attribute.Name.LocalName is "protected" or "structure-protected" &&
                        attribute.Value is not ("false" or "0")) throw new InvalidDataException("Protected spreadsheets are unsupported.");
                    if (attribute.Name.LocalName is "protection-key" or "protection-key-digest-algorithm")
                        throw new InvalidDataException("Protected documents are unsupported.");
                    if (attribute.Name.Namespace == Office && attribute.Name.LocalName is "dde-application" or "dde-topic" or "dde-item")
                        throw new InvalidDataException("DDE-linked document content is unsupported.");
                    if (attribute.Name == Table + "formula")
                    {
                        if (format != "ods" || element.Name != Table + "table-cell" || !LocalFormula(element, attribute.Value))
                            throw new InvalidDataException("This spreadsheet contains an unsupported or externally linked formula.");
                        formulas = true;
                    }
                }
                if (element.Name == Table + "table-row")
                {
                    var rowCells = element.Elements().Where(cell => cell.Name == Table + "table-cell" || cell.Name == Table + "covered-table-cell")
                        .Sum(cell => Repeat(cell, "number-columns-repeated", 16384));
                    if (rowCells > 16384) throw new InvalidDataException("Spreadsheet row width exceeds the conversion inspection limit.");
                    cells = checked(cells + rowCells * Repeat(element, "number-rows-repeated", 100000));
                    if (cells > 1000000) throw new InvalidDataException("Expanded spreadsheet cells exceed the conversion inspection limit.");
                }
                if (element.Name == Table + "table" && element.Descendants(Table + "table-column")
                    .Sum(column => Repeat(column, "number-columns-repeated", 16384)) > 16384)
                    throw new InvalidDataException("Spreadsheet column count exceeds the conversion inspection limit.");
            }
            foreach (var image in images)
            {
                var bytes = await package.ReadPartAsync(image);
                var png = bytes.Length >= 8 && bytes.AsSpan(0, 8).SequenceEqual(new byte[] { 137, 80, 78, 71, 13, 10, 26, 10 });
                var jpeg = bytes.Length >= 3 && bytes[0] == 255 && bytes[1] == 216 && bytes[2] == 255;
                if (declarations[image] == "image/png" ? !png : !jpeg)
                    throw new InvalidDataException("Embedded image contents conflict with their declared type.");
            }
            int? visible = null;
            if (format == "odp")
            {
                var styles = new Dictionary<string, XElement>(StringComparer.Ordinal);
                // The pinned Impress importer applies slide properties from
                // content automatic styles, not the common styles collection.
                foreach (var style in content.Elements(Office + "automatic-styles").Elements(Style + "style")
                    .Where(style => (string?)style.Attribute(Style + "family") == "drawing-page"))
                {
                    var name = (string?)style.Attribute(Style + "name");
                    if (string.IsNullOrEmpty(name) || !styles.TryAdd(name, style)) throw new InvalidDataException("Ambiguous presentation page style.");
                }
                var slides = bodies[0].Elements().Single().Elements(Draw + "page").ToArray();
                if (slides.Length > 1000) throw new InvalidDataException("Presentation slide count exceeds the conversion limit.");
                visible = slides.Count(slide => SlideVisible(slide, styles));
                if (visible == 0) throw new InvalidDataException("This presentation has no visible slides to export.");
            }
            return new(format, null, formulas, visible);
        }
        catch (Exception error) when (error is InvalidDataException or XmlException or DecoderFallbackException or
            EndOfStreamException or OverflowException or ArgumentException)
        {
            return new(format, "Context Suite cannot fully inspect this OpenDocument for PDF conversion. " + error.Message);
        }
    }

    private static XElement Parse(byte[] bytes)
    {
        using var input = new MemoryStream(bytes, writable: false);
        using var reader = XmlReader.Create(input, new XmlReaderSettings { DtdProcessing = DtdProcessing.Prohibit,
            XmlResolver = null, MaxCharactersInDocument = DocumentPackageReader.MaximumPartBytes, MaxCharactersFromEntities = 0 });
        var xml = XElement.Load(reader);
        if (xml.DescendantsAndSelf().Any(element => element.Ancestors().Take(65).Count() > 64))
            throw new InvalidDataException("OpenDocument XML nesting exceeds the conversion limit.");
        return xml;
    }

    private static bool SafePath(string path) => path.Length is > 0 and <= 240 &&
        !path.Contains('\\') && !path.Contains(':') && !path.Contains('%') && !path.Any(char.IsControl) &&
        path.Split('/').All(part => part.Length > 0 && part is not ("." or "..") && !part.EndsWith('.') && !part.EndsWith(' '));

    private static bool PassiveHyperlink(string target) => target.StartsWith('#') ||
        Uri.TryCreate(target, UriKind.Absolute, out var uri) && uri.Scheme is "https" or "http" or "mailto";

    private static void CheckElement(XElement element)
    {
        var ns = element.Name.Namespace;
        var name = element.Name.LocalName;
        if (ns == Office && name is "scripts" or "event-listeners" or "forms" &&
                (element.HasElements || !string.IsNullOrWhiteSpace(element.Value)) ||
            ns == Office && name is "binary-data" or "script" or "event-listener" ||
            ns == Text && name is "tracked-changes" or "change" or "change-start" or "change-end" or
                "dde-connection-decls" or "dde-connection-decl" or "dde-connection" ||
            ns == Draw && name is "object" or "object-ole" or "plugin" or "applet" or "floating-frame" or "control" ||
            ns == Presentation && name is "animations" or "sound" ||
            ns == Table && name is "dde-links" or "dde-link" or "table-source" or "cell-range-source" or "database-ranges" or
                "named-expression" or "named-range" or "tracked-changes" or "cell-content-change" or
                "insertion" or "deletion" or "movement" or "change-track-table-cell" ||
            ns.NamespaceName.EndsWith("loext:1.0", StringComparison.Ordinal))
            throw new InvalidDataException("Active, linked, protected, tracked, or animated document content is unsupported.");
        if (ns == Table && name == "named-expressions" && (element.HasElements || !string.IsNullOrWhiteSpace(element.Value)))
            throw new InvalidDataException("Named spreadsheet expressions are unsupported.");
        if (ns.NamespaceName == Prefix + "config:1.0" && name == "config-item" &&
            (string?)element.Attribute(ns + "name") is "MacroExecutionMode" or "ScriptLibrary" or "ScriptURL" or "EventBindings" or "TemplateFileName")
            throw new InvalidDataException("Script or external-template document settings are unsupported.");
        if (ns == Table && name == "table-column") Repeat(element, "number-columns-repeated", 16384);
    }

    private static long Repeat(XElement element, string name, long maximum)
    {
        var value = (string?)element.Attribute(Table + name);
        if (value is null) return 1;
        if (!long.TryParse(value, NumberStyles.None, CultureInfo.InvariantCulture, out var count) || count <= 0 || count > maximum)
            throw new InvalidDataException("Spreadsheet repetition exceeds the conversion inspection limit.");
        return count;
    }

    private static bool HarmlessExtensionAttribute(XAttribute attribute)
    {
        if (attribute.Name.NamespaceName == "urn:org:documentfoundation:names:experimental:calc:xmlns:calcext:1.0" &&
            attribute.Name.LocalName == "value-type")
            return attribute.Value is "float" or "string" or "boolean" or "date" or "time" or "currency" or "percentage" or "error" or "void";
        return attribute.Name.NamespaceName == "urn:org:documentfoundation:names:experimental:office:xmlns:loext:1.0" &&
            attribute.Name.LocalName is "contextual-spacing" or "decorative" && attribute.Value is "true" or "false";
    }

    private static bool LocalFormula(XElement element, string formula)
    {
        var separator = formula.IndexOf(":=", StringComparison.Ordinal);
        if (formula.Length > 4096 || separator <= 0 ||
            element.GetNamespaceOfPrefix(formula[..separator])?.NamespaceName != Prefix + "of:1.2") return false;
        var value = formula[(separator + 2)..];
        // Exclude external references, URI syntax, DDE, and unreviewed functions.
        const RegexOptions options = RegexOptions.CultureInvariant | RegexOptions.NonBacktracking;
        value = Regex.Replace(value, "\"(?:[^\"]|\"\")*\"", "0", options);
        foreach (Match reference in Regex.Matches(value, @"\[([^\]]*)\]", options))
            if (!Regex.IsMatch(reference.Groups[1].Value, @"^\$?(?:[A-Za-z_][A-Za-z0-9_ ]*|\.)?\.?\$?[A-Za-z]+\$?[1-9][0-9]*(?::\$?(?:[A-Za-z_][A-Za-z0-9_ ]*|\.)?\.?\$?[A-Za-z]+\$?[1-9][0-9]*)?$", options)) return false;
        value = Regex.Replace(value, @"\[[^\]]*\]", "0", options);
        foreach (Match function in Regex.Matches(value, @"([A-Za-z_][A-Za-z0-9_.]*)\s*\(", options))
            if (!Functions.Contains(function.Groups[1].Value)) return false;
        value = Regex.Replace(value, @"[A-Za-z_][A-Za-z0-9_.]*\s*\(", "(", options);
        return value.Length > 0 && value.All(character => char.IsAsciiDigit(character) || ".+-*/^();=<>% ,".Contains(character));
    }

    private static bool SlideVisible(XElement slide, Dictionary<string, XElement> styles)
    {
        if (slide.Attribute(Presentation + "visibility") is not null)
            throw new InvalidDataException("Direct slide visibility is unsupported; use a drawing-page automatic style.");
        string? visibility = null;
        var name = (string?)slide.Attribute(Draw + "style-name");
        if (name is not null)
        {
            if (!styles.TryGetValue(name, out var style))
                throw new InvalidDataException("The slide has no matching content automatic page style.");
            // The pinned drawing-page FillPropertySet applies this style's own
            // properties. Parent-style visibility has no verified import contract.
            if (style.Attribute(Style + "parent-style-name") is not null)
                throw new InvalidDataException("Inherited presentation page styles are unsupported.");
            var properties = style.Elements(Style + "drawing-page-properties").ToArray();
            if (properties.Length > 1) throw new InvalidDataException("Ambiguous presentation page properties.");
            visibility = (string?)properties.SingleOrDefault()?.Attribute(Presentation + "visibility");
        }
        if (visibility is not (null or "visible" or "hidden")) throw new InvalidDataException("Unsupported slide visibility declaration.");
        return visibility != "hidden";
    }
}
