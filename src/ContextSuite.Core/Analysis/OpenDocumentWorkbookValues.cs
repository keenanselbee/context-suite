using System.Globalization;
using System.Xml;
using System.Xml.Linq;

namespace ContextSuite.Core.Analysis;

// Values from a bounded ODS snapshot, independent of the renderer. Used to
// reject changed saved values and formula errors before publishing its PDF.
public sealed record OpenDocumentWorkbookValues(IReadOnlyDictionary<string, string> Cells, bool CompleteFormulaCaches)
{
    private const string Office = "urn:oasis:names:tc:opendocument:xmlns:office:1.0";
    private const string Table = "urn:oasis:names:tc:opendocument:xmlns:table:1.0";
    private const string Text = "urn:oasis:names:tc:opendocument:xmlns:text:1.0";
    private const string Calc = "urn:org:documentfoundation:names:experimental:calc:xmlns:calcext:1.0";

    public static async Task<OpenDocumentWorkbookValues> ReadAsync(Stream input, CancellationToken token)
    {
        var package = new DocumentPackageReader(input, 0, token);
        await package.InitializeAsync();
        var mime = await package.ReadPartAsync("mimetype");
        if (!mime.AsSpan().SequenceEqual("application/vnd.oasis.opendocument.spreadsheet"u8))
            throw new InvalidDataException("The calculated snapshot is not an ordinary OpenDocument spreadsheet.");
        using var bytes = new MemoryStream(await package.ReadPartAsync("content.xml"), writable: false);
        var settings = new XmlReaderSettings { DtdProcessing = DtdProcessing.Prohibit, XmlResolver = null,
            MaxCharactersInDocument = DocumentPackageReader.MaximumPartBytes };
        using (var depth = XmlReader.Create(bytes, settings))
            while (depth.Read())
            {
                token.ThrowIfCancellationRequested();
                if (depth.Depth > 32) throw new InvalidDataException("Spreadsheet XML depth exceeds the inspection limit.");
            }
        bytes.Position = 0;
        using var reader = XmlReader.Create(bytes, settings);
        var root = XElement.Load(reader);
        var bodies = root.Elements(XName.Get("body", Office)).ToArray();
        if (root.Name != XName.Get("document-content", Office) || bodies.Length != 1 ||
            bodies[0].Elements().Count() != 1 || bodies[0].Elements().Single().Name != XName.Get("spreadsheet", Office))
            throw new InvalidDataException("The calculated snapshot has an ambiguous spreadsheet body.");
        var body = bodies[0].Elements().Single();
        if (root.Descendants(XName.Get("table", Table)).Any(table => table.Parent != body))
            throw new InvalidDataException("Nested or misplaced spreadsheet tables cannot be inspected reliably.");
        var cells = new Dictionary<string, string>(StringComparer.Ordinal);
        var caches = true; long expanded = 0; var sheetNames = new HashSet<string>(StringComparer.Ordinal);
        foreach (var sheet in bodies[0].Elements().Single().Elements(XName.Get("table", Table)))
        {
            token.ThrowIfCancellationRequested();
            var name = (string?)sheet.Attribute(XName.Get("name", Table));
            if (string.IsNullOrEmpty(name) || name.Length > 256 || !sheetNames.Add(name) || sheetNames.Count > 128)
                throw new InvalidDataException("Spreadsheet names are missing, duplicated, or oversized.");
            cells.Add(name + "\0", "sheet");
            var rowIndex = 0;
            foreach (var row in sheet.Descendants(XName.Get("table-row", Table)))
            {
                var rows = Repeat(row, "number-rows-repeated");
                if ((long)rowIndex + rows > 1_048_576) throw new InvalidDataException("Spreadsheet row limit exceeded.");
                var column = 0;
                foreach (var cell in row.Elements().Where(element => element.Name == XName.Get("table-cell", Table) ||
                    element.Name == XName.Get("covered-table-cell", Table)))
                {
                    token.ThrowIfCancellationRequested();
                    var columns = Repeat(cell, "number-columns-repeated");
                    if ((long)column + columns > 16_384) throw new InvalidDataException("Spreadsheet column limit exceeded.");
                    var formula = cell.Attribute(XName.Get("formula", Table)) is not null;
                    if ((string?)cell.Attribute(XName.Get("value-type", Calc)) == "error")
                        throw new InvalidDataException("The spreadsheet has a formula error. Correct it in the source application before exporting.");
                    var type = (string?)cell.Attribute(XName.Get("value-type", Office));
                    var value = Value(cell, type);
                    // Display paragraphs alone are not a typed formula cache.
                    // Treat absent stored type/results as incomplete even when
                    // text happens to resemble the expected numeric result.
                    if (formula && (type is null || value is null)) caches = false;
                    if (value is not null)
                    {
                        expanded += (long)rows * columns;
                        if (expanded > 100_000) throw new InvalidDataException("Spreadsheet value inspection exceeds its cell limit.");
                        for (var r = 0; r < rows; r++)
                        {
                            token.ThrowIfCancellationRequested();
                            for (var c = 0; c < columns; c++)
                                cells.Add(name + "\0" + (rowIndex + r).ToString(CultureInfo.InvariantCulture) + ":" +
                                    (column + c).ToString(CultureInfo.InvariantCulture), value);
                        }
                    }
                    column += columns;
                }
                rowIndex += rows;
            }
        }
        if (sheetNames.Count == 0) throw new InvalidDataException("The spreadsheet contains no sheets.");
        return new(cells, caches);
    }

    public bool SameValues(OpenDocumentWorkbookValues other) => Cells.Count == other.Cells.Count &&
        Cells.All(cell => other.Cells.TryGetValue(cell.Key, out var value) && value == cell.Value);

    private static int Repeat(XElement element, string name)
    {
        var value = (string?)element.Attribute(XName.Get(name, Table));
        if (value is null) return 1;
        if (!int.TryParse(value, NumberStyles.None, CultureInfo.InvariantCulture, out var count) || count is < 1 or > 1_048_576)
            throw new InvalidDataException("Invalid spreadsheet repetition.");
        return count;
    }

    private static string? Value(XElement cell, string? type)
    {
        string Attribute(string name) => (string?)cell.Attribute(XName.Get(name, Office)) ??
            throw new InvalidDataException("Spreadsheet cached value is incomplete.");
        switch (type)
        {
            case "float": case "percentage": case "currency":
                if (!double.TryParse(Attribute("value"), NumberStyles.Float, CultureInfo.InvariantCulture, out var number) || !double.IsFinite(number))
                    throw new InvalidDataException("Spreadsheet cached number is invalid.");
                return "number:" + number.ToString("R", CultureInfo.InvariantCulture);
            case "boolean": return "boolean:" + XmlConvert.ToBoolean(Attribute("boolean-value"));
            case "date": return "date:" + XmlConvert.ToDateTime(Attribute("date-value"), XmlDateTimeSerializationMode.RoundtripKind).ToString("O", CultureInfo.InvariantCulture);
            case "time": return "time:" + XmlConvert.ToTimeSpan(Attribute("time-value")).Ticks.ToString(CultureInfo.InvariantCulture);
            case "string":
                return "string:" + ((string?)cell.Attribute(XName.Get("string-value", Office)) ??
                    string.Join("\n", cell.Elements(XName.Get("p", Text)).Select(Paragraph)));
            case null:
                var paragraphs = cell.Elements(XName.Get("p", Text)).ToArray();
                return paragraphs.Length == 0 ? null : "string:" + string.Join("\n", paragraphs.Select(Paragraph));
            default: throw new InvalidDataException("Unsupported spreadsheet cached value type.");
        }
    }

    private static string Paragraph(XElement element)
    {
        var text = new System.Text.StringBuilder();
        foreach (var node in element.Nodes())
        {
            if (node is XText literal) text.Append(literal.Value);
            else if (node is XElement child)
            {
                if (child.Name == XName.Get("s", Text))
                {
                    var count = (string?)child.Attribute(XName.Get("c", Text));
                    if (count is not null && (!int.TryParse(count, NumberStyles.None, CultureInfo.InvariantCulture, out var size) || size is < 1 or > 4096))
                        throw new InvalidDataException("Spreadsheet text space limit exceeded.");
                    text.Append(' ', count is null ? 1 : int.Parse(count, CultureInfo.InvariantCulture));
                }
                else if (child.Name == XName.Get("tab", Text)) text.Append('\t');
                else if (child.Name == XName.Get("line-break", Text)) text.Append('\n');
                else text.Append(Paragraph(child));
            }
            if (text.Length > 256 * 1024) throw new InvalidDataException("Spreadsheet text limit exceeded.");
        }
        return text.ToString();
    }
}
