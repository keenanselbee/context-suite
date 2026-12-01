namespace ContextSuite.Core.Office;

public static class OfficeFormatPolicy
{
    public static bool Supported(string format) => format is "docx" or "xlsx" or "pptx" or "odt" or "ods" or "odp";
    public static bool Spreadsheet(string format) => format is "xlsx" or "ods";
    public static bool OpenDocument(string format) => format is "odt" or "ods" or "odp";

    public static bool ValidCalculation(string format, string calculation) =>
        Spreadsheet(format) ? calculation is "cached" or "recalculate" : calculation == "none";
}
