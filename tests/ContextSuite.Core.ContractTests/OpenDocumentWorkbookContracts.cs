using ContextSuite.Core.Analysis;

internal static class OpenDocumentWorkbookContracts
{
    internal static async Task RunAsync(Action<bool, string> check)
    {
        var original = await Values("<table:table-cell table:formula='of:=1+2' office:value-type='float' office:value='999'><text:p>999</text:p></table:table-cell>");
        var equal = await Values("<table:table-cell table:formula='of:=1+2' office:value-type='float' office:value='9.99E2'><text:p>999.00</text:p></table:table-cell>");
        var calculated = await Values("<table:table-cell table:formula='of:=1+2' office:value-type='float' office:value='3'><text:p>3</text:p></table:table-cell>");
        check(original.CompleteFormulaCaches && original.SameValues(equal) && !original.SameValues(calculated),
            "ODS values: preserve stale saved values independently of serialized numeric spelling and display format");
        var missing = await Values("<table:table-cell table:formula='of:=1+2'/>");
        check(!missing.CompleteFormulaCaches, "ODS values: missing formula cache cannot claim saved-value preservation");
        var displayOnly = await Values("<table:table-cell table:formula='of:=1+2'><text:p>3</text:p></table:table-cell>");
        check(!displayOnly.CompleteFormulaCaches, "ODS values: display text without a stored type is not a complete formula cache");
        var stringCache = await Values("<table:table-cell table:formula='of:=CONCATENATE(&quot;a&quot;;&quot;b&quot;)' office:value-type='string'><text:p>ab</text:p></table:table-cell>");
        check(stringCache.CompleteFormulaCaches && stringCache.Cells.Values.Contains("string:ab"),
            "ODS values: typed string formula caches remain supported");
        var repeated = await Values("<table:table-cell table:number-columns-repeated='2' office:value-type='float' office:value='3'/>");
        var expanded = await Values("<table:table-cell office:value-type='float' office:value='3'/><table:table-cell office:value-type='float' office:value='3'/>");
        check(repeated.SameValues(expanded), "ODS values: repeated cells compare by logical position");
        using (var grouped = new MemoryStream(OpenDocumentConversionContracts.Fixture("ods",
            "<table:table table:name='Sheet1'><table:table-row-group><table:table-row><table:table-cell office:value-type='float' office:value='3'/><table:table-cell office:value-type='float' office:value='3'/></table:table-row></table:table-row-group></table:table>")))
            check((await OpenDocumentWorkbookValues.ReadAsync(grouped, default)).SameValues(expanded),
                "ODS values: grouped rows retain their logical positions");
        var spaced = await Values("<table:table-cell office:value-type='string'><text:p>a<text:s text:c='2'/>b<text:tab/>c</text:p></table:table-cell>");
        check(spaced.Cells.Values.Contains("string:a  b\tc"), "ODS values: explicit spaces and tabs are retained");
        foreach (var cell in new[]
        {
            "<table:table-cell office:value-type='float' office:value='NaN'/>",
            "<table:table-cell office:value-type='float'/>",
            "<table:table-cell office:value-type='string' xmlns:calcext='urn:org:documentfoundation:names:experimental:calc:xmlns:calcext:1.0' calcext:value-type='error'><text:p>#VALUE!</text:p></table:table-cell>",
            "<table:table-cell office:value-type='alien'/>",
            "<table:table-cell table:number-columns-repeated='16385' office:value-type='float' office:value='1'/>",
            "<table:table-cell><table:table table:name='Nested'><table:table-row><table:table-cell office:value-type='float' office:value='1'/></table:table-row></table:table></table:table-cell>"
        })
        {
            try { await Values(cell); check(false, "ODS values: invalid/error cell accepted"); }
            catch (InvalidDataException) { check(true, "ODS values: invalid, oversized, or error cell refused"); }
        }
        using var cancelled = new CancellationTokenSource(); cancelled.Cancel();
        using var stream = new MemoryStream(OpenDocumentConversionContracts.Fixture("ods"));
        try { await OpenDocumentWorkbookValues.ReadAsync(stream, cancelled.Token); check(false, "ODS values: cancellation accepted"); }
        catch (OperationCanceledException) { check(true, "ODS values: cancellation propagated"); }
        using var misplaced = new MemoryStream(OpenDocumentConversionContracts.Fixture("ods",
            "<table:table-row-group><table:table table:name='Misplaced'/></table:table-row-group>"));
        try { await OpenDocumentWorkbookValues.ReadAsync(misplaced, default); check(false, "ODS values: misplaced sheet accepted"); }
        catch (InvalidDataException) { check(true, "ODS values: misplaced sheet cannot bypass logical-position checks"); }
    }

    private static async Task<OpenDocumentWorkbookValues> Values(string cells)
    {
        using var stream = new MemoryStream(OpenDocumentConversionContracts.Fixture("ods",
            "<table:table table:name='Sheet1'><table:table-row>" + cells + "</table:table-row></table:table>"));
        return await OpenDocumentWorkbookValues.ReadAsync(stream, default);
    }
}
