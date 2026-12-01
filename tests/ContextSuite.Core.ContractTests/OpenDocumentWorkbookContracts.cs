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
        var repeated = await Values("<table:table-cell table:number-columns-repeated='2' office:value-type='float' office:value='3'/>");
        var expanded = await Values("<table:table-cell office:value-type='float' office:value='3'/><table:table-cell office:value-type='float' office:value='3'/>");
        check(repeated.SameValues(expanded), "ODS values: repeated cells compare by logical position");
        var spaced = await Values("<table:table-cell office:value-type='string'><text:p>a<text:s text:c='2'/>b<text:tab/>c</text:p></table:table-cell>");
        check(spaced.Cells.Values.Contains("string:a  b\tc"), "ODS values: explicit spaces and tabs are retained");
        foreach (var cell in new[]
        {
            "<table:table-cell office:value-type='float' office:value='NaN'/>",
            "<table:table-cell office:value-type='float'/>",
            "<table:table-cell office:value-type='string' xmlns:calcext='urn:org:documentfoundation:names:experimental:calc:xmlns:calcext:1.0' calcext:value-type='error'><text:p>#VALUE!</text:p></table:table-cell>",
            "<table:table-cell office:value-type='alien'/>",
            "<table:table-cell table:number-columns-repeated='16385' office:value-type='float' office:value='1'/>"
        })
        {
            try { await Values(cell); check(false, "ODS values: invalid/error cell accepted"); }
            catch (InvalidDataException) { check(true, "ODS values: invalid, oversized, or error cell refused"); }
        }
        using var cancelled = new CancellationTokenSource(); cancelled.Cancel();
        using var stream = new MemoryStream(OpenDocumentConversionContracts.Fixture("ods"));
        try { await OpenDocumentWorkbookValues.ReadAsync(stream, cancelled.Token); check(false, "ODS values: cancellation accepted"); }
        catch (OperationCanceledException) { check(true, "ODS values: cancellation propagated"); }
    }

    private static async Task<OpenDocumentWorkbookValues> Values(string cells)
    {
        using var stream = new MemoryStream(OpenDocumentConversionContracts.Fixture("ods",
            "<table:table table:name='Sheet1'><table:table-row>" + cells + "</table:table-row></table:table>"));
        return await OpenDocumentWorkbookValues.ReadAsync(stream, default);
    }
}
