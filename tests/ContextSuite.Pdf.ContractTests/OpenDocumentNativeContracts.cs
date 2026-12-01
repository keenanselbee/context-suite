using System.Security.Cryptography;
using System.Text.Json;
using ContextSuite.Application.Infrastructure;
using ContextSuite.Core.Office;
using ContextSuite.Private.Office;

internal static class OpenDocumentNativeContracts
{
    internal static async Task RunAsync(string engine, string source, string calculation, string evidence)
    {
        engine = Path.GetFullPath(engine); source = Path.GetFullPath(source); evidence = Path.GetFullPath(evidence);
        if (!source.Contains("\\.codex-temp\\", StringComparison.OrdinalIgnoreCase) ||
            !evidence.Contains("\\.codex-temp\\", StringComparison.OrdinalIgnoreCase) || Directory.Exists(evidence))
            throw new ArgumentException("Use an authored scratch source and a new scratch evidence directory.");
        Directory.CreateDirectory(evidence);
        var id = Guid.NewGuid();
        using var input = File.OpenRead(source);
        var hash = Convert.ToHexString(await SHA256.HashDataAsync(input));
        var work = new OfficeExportWork(id, Path.Combine(evidence, "office-" + id.ToString("N")),
            "ContextSuite.Office.Evaluation." + id.ToString("N"), Path.GetExtension(source)[1..], calculation, input.Length, hash);
        work.Validate();
        foreach (var name in new[] { "input", "output", "profile", "temp" }) Directory.CreateDirectory(Path.Combine(work.DirectoryPath, name));
        File.Copy(source, work.SourcePath); File.SetAttributes(work.SourcePath, FileAttributes.ReadOnly);
        var owner = OfficeSandboxOwner.Create(work.ProfileName);
        var receipt = Path.Combine(evidence, "profile.json");
        File.WriteAllText(receipt, JsonSerializer.Serialize(new { work.ProfileName, owner.Sid, Removed = false }));
        try
        {
            owner.GrantDirectory(engine, false); owner.GrantDirectory(Path.Combine(work.DirectoryPath, "input"), false);
            foreach (var name in new[] { "output", "profile", "temp" }) owner.GrantDirectory(Path.Combine(work.DirectoryPath, name), true);
            try
            {
                var candidate = await OfficeFileAdapter.ExportAsync(engine, work, Guid.NewGuid(), default);
                File.WriteAllText(Path.Combine(evidence, "completion.json"), JsonSerializer.Serialize(candidate));
                Console.WriteLine("Native OpenDocument export completed.");
            }
            catch (Exception error)
            {
                // Only this explicitly selected authored-input diagnostic writes native details.
                File.WriteAllText(Path.Combine(evidence, "failure.txt"), error.ToString());
                throw;
            }
        }
        finally
        {
            await owner.DisposeAsync();
            if (Directory.Exists(OfficeOwnershipJournal.ExpectedProfileDirectory(work.ProfileName)))
                throw new IOException("Disposable native profile was not removed.");
            File.WriteAllText(receipt, JsonSerializer.Serialize(new { work.ProfileName, owner.Sid, Removed = true }));
        }
    }
}
