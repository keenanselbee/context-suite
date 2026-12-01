using System.Security.Cryptography;
using System.Diagnostics;
using System.Text.Json;
using ContextSuite.Application;
using ContextSuite.Application.Infrastructure;
using ContextSuite.Core.Office;
using ContextSuite.Core.Operations;
using ContextSuite.Core.Pdf;
using ContextSuite.Core.Settings;
using Microsoft.Win32;

internal static class OpenDocumentPdfWorkflowContracts
{
    internal static async Task RunAsync(string workerPath, string evidence)
    {
        var root = Path.GetFullPath(evidence);
        if (!root.Contains("\\.codex-temp\\", StringComparison.OrdinalIgnoreCase) || Directory.Exists(root))
            throw new InvalidDataException("Use a fresh repository scratch evidence directory.");
        var originals = Path.Combine(root, "originals"); Directory.CreateDirectory(originals);
        var contexts = Path.Combine(root, "contexts");
        var output = Path.Combine(root, "output"); Directory.CreateDirectory(output);
        var retained = Path.Combine(root, "journals"); Directory.CreateDirectory(retained);
        var checks = new List<string>(); var reports = new List<FileResult>();
        var documents = new[] { "odt", "ods", "odp" }.Select(format =>
        {
            var path = Path.Combine(originals, "ordinary." + format);
            File.WriteAllBytes(path, OpenDocumentConversionContracts.Fixture(format)); return path;
        }).ToArray();
        var xmlFixtures = Path.Combine(originals, "ooxml"); Directory.CreateDirectory(xmlFixtures);
        OfficeFixtures.Create(xmlFixtures);
        var word = Directory.GetFiles(xmlFixtures, "*.docx").Single();
        var image = Path.Combine(originals, "image.bmp");
        using (var writer = new BinaryWriter(File.Create(image)))
        {
            writer.Write((ushort)0x4d42); writer.Write(58); writer.Write(0); writer.Write(54);
            writer.Write(40); writer.Write(1); writer.Write(1); writer.Write((ushort)1); writer.Write((ushort)24);
            writer.Write(0); writer.Write(4); writer.Write(0); writer.Write(0); writer.Write(0); writer.Write(0);
            writer.Write(new byte[] { 40, 90, 160, 0 });
        }
        var formulas = new List<string>();
        foreach (var generator in new[] { "Context Suite authored fixture", "LibreOffice/25.8.0.0$Windows_X86_64" })
        {
            var path = Path.Combine(originals, "formula-" + formulas.Count + ".ods");
            var meta = "<office:document-meta xmlns:office='urn:oasis:names:tc:opendocument:xmlns:office:1.0' xmlns:meta='urn:oasis:names:tc:opendocument:xmlns:meta:1.0' office:version='1.3'><office:meta><meta:generator>" + generator + "</meta:generator></office:meta></office:document-meta>";
            File.WriteAllBytes(path, OpenDocumentConversionContracts.Fixture("ods",
                "<table:table table:name='Sheet1'><table:table-row><table:table-cell table:formula='of:=200+57' office:value-type='float' office:value='999'><text:p>999</text:p></table:table-cell></table:table-row></table:table>",
                extraParts: [("meta.xml", meta)]));
            formulas.Add(path);
        }
        var refused = Path.Combine(originals, "external.ods");
        File.WriteAllBytes(refused, OpenDocumentConversionContracts.Fixture("ods", "<table:dde-links/>"));
        var hidden = Path.Combine(originals, "hidden-notes.odp");
        string Slide(string label, bool hide = false) => "<draw:page draw:name='" + label + "' draw:style-name='" + (hide ? "hidden" : "page") + "' draw:master-page-name='Default'><draw:frame svg:x='2cm' svg:y='2cm' svg:width='16cm' svg:height='3cm'><draw:text-box><text:p>" + label + "</text:p></draw:text-box></draw:frame><presentation:notes><draw:frame svg:width='10cm' svg:height='2cm'><draw:text-box><text:p>SECRET SPEAKER NOTE</text:p></draw:text-box></draw:frame></presentation:notes></draw:page>";
        File.WriteAllBytes(hidden, OpenDocumentConversionContracts.Fixture("odp", Slide("HIDDEN FIRST", true) + Slide("VISIBLE FIRST") + Slide("VISIBLE SECOND") + Slide("HIDDEN LAST", true),
            "<style:style style:name='hidden' style:family='drawing-page'><style:drawing-page-properties presentation:visibility='hidden'/></style:style>"));
        var current = Path.Combine(originals, "current-values.ods");
        File.WriteAllBytes(current, OpenDocumentConversionContracts.Fixture("ods", "<table:table table:name='Sheet1'><table:table-row><table:table-cell table:formula='of:=200+57' office:value-type='float' office:value='257'><text:p>257</text:p></table:table-cell></table:table-row></table:table><table:named-expressions/>"));
        var formulaError = Path.Combine(originals, "formula-error.ods");
        File.WriteAllBytes(formulaError, OpenDocumentConversionContracts.Fixture("ods", "<table:table table:name='Sheet1'><table:table-row><table:table-cell table:formula='of:=1/0' office:value-type='float' office:value='0'><text:p>0</text:p></table:table-cell></table:table-row></table:table>"));
        var before = Directory.EnumerateFiles(originals, "*", SearchOption.AllDirectories).ToDictionary(path => path,
            path => new { Sha256 = Hash(path), Written = File.GetLastWriteTimeUtc(path) });
        var collision = Path.Combine(output, OutputNames.Create(documents[0], "convert", "pdf"));
        File.WriteAllText(collision, "pre-existing unrelated output");
        var mode = "cached"; var prompts = 0; var fontPrompts = 0;
        var access = new Access(); var io = new FailOncePublication();
        await using var worker = new WorkerClient(workerPath, Path.Combine(root, "workers"));
        PdfTextReader.Initialize(Path.Combine(Path.GetDirectoryName(workerPath)!, "pdf-renderer", "pdfium.dll"));
        await using (var vm = new MainViewModel(worker, new SuiteSettings { Convert = new(OutputDirectory: output, ReplaceOriginals: true) },
            new OutputPublisher(Path.Combine(root, "publications"), new NoRecycle(), io: io), access, contexts))
        {
            vm.OfficeCalculationRequested += token => { token.ThrowIfCancellationRequested(); prompts++; return Task.FromResult<string?>(mode); };
            vm.OfficeFontsRequested += (_, token) => { token.ThrowIfCancellationRequested(); fontPrompts++; return Task.FromResult(true); };
            var batch = await Convert([.. documents, word, image], "cached");
            Check(batch.Length == 5 && batch.All(row => row.Result.State == OperationState.Succeeded && row.HasOutput),
                "mixed ODT/ODS/ODP/OOXML/image PDF command publishes five validated copies");
            Check(access.Admissions == 1 && prompts == 1, "mixed selection shares one admission and one necessary spreadsheet choice");
            Check(File.ReadAllText(collision) == "pre-existing unrelated output" && batch[0].OutputPath != collision,
                "collision-safe output keeps the existing PDF and all originals");
            Check(PdfTextReader.Read(batch[0].OutputPath!).Single().Contains("Authored OpenDocument text."), "ODT PDF retains authored text");
            Check(string.Join(" ", PdfTextReader.Read(batch[1].OutputPath!)).Contains("257"), "ODS PDF retains authored numeric value");
            var slides = PdfTextReader.Read(batch[2].OutputPath!);
            Check(slides.Length == 2 && slides[0].Contains("first slide") && slides[1].Contains("second slide"), "ODP PDF retains two slides in saved order");
            var savedCurrent = (await Convert([current], "cached")).Single();
            Check(savedCurrent.Result.State == OperationState.Succeeded && string.Join(" ", PdfTextReader.Read(savedCurrent.OutputPath!)).Contains("257"),
                "current saved formula values publish successfully");
            foreach (var formula in formulas)
            {
                var cached = (await Convert([formula], "cached")).Single();
                Check(cached.Result.State == OperationState.Failed && !cached.HasOutput && cached.Result.Message.Contains("Choose Recalculate") || cached.Result.State == OperationState.Succeeded && string.Join(" ", PdfTextReader.Read(cached.OutputPath!)).Contains("999"),
                    "saved values never silently change deliberately stale formula cache for " + Path.GetFileName(formula));
                var calculated = (await Convert([formula], "recalculate")).Single();
                var text = calculated.HasOutput ? string.Join(" ", PdfTextReader.Read(calculated.OutputPath!)) : "";
                Check(calculated.Result.State == OperationState.Succeeded && text.Contains("257") && !text.Contains("999"),
                    "explicit recalculation updates deliberately stale formula cache for " + Path.GetFileName(formula));
            }
            var errored = (await Convert([formulaError], "recalculate")).Single();
            Check(errored.Result.State == OperationState.Failed && !errored.HasOutput && errored.Result.Message.Contains("formula error"),
                "recalculated formula errors refuse publication with actionable guidance");
            var visible = (await Convert([hidden], "none")).Single();
            var visibleText = visible.HasOutput ? PdfTextReader.Read(visible.OutputPath!) : [];
            Check(visibleText.Length == 2 && visibleText[0].Contains("VISIBLE FIRST") && visibleText[1].Contains("VISIBLE SECOND") &&
                !string.Join(" ", visibleText).Contains("SECRET") && !string.Join(" ", visibleText).Contains("HIDDEN"), "ODP excludes hidden slides and notes, retaining visible order");
            var blocked = (await Convert([refused], "cached")).Single();
            Check(blocked.Result.State == OperationState.Unsupported && !blocked.HasOutput, "external spreadsheet content refuses before export");
            io.FailNext = true;
            var failed = (await Convert([documents[0]], "none")).Single();
            Check(failed.Result.State == OperationState.Failed && !failed.HasOutput, "injected publication failure creates no PDF result");
            var previouslyCommitted = Directory.GetFiles(output).ToDictionary(path => path, Hash);
            var retryStart = vm.Rows.Count;
            vm.RetryFailed();
            Observe(vm.Rows.Skip(retryStart).ToArray());
            await vm.WaitForIdleAsync();
            Check(vm.Rows.Skip(retryStart).Any(row => row.Path == documents[0] && row.Result.State == OperationState.Succeeded) &&
                previouslyCommitted.All(pair => File.Exists(pair.Key) && Hash(pair.Key) == pair.Value), "retry succeeds and preserves previously completed outputs");

            async Task<FileRow[]> Convert(string[] files, string calculation)
            {
                mode = calculation;
                var start = vm.Rows.Count;
                vm.Admit(new(Guid.NewGuid(), "convert", "pdf", [.. files]));
                var rows = vm.Rows.Skip(start).ToArray();
                Observe(rows);
                await vm.WaitForIdleAsync();
                foreach (var row in rows) { Console.WriteLine(JsonSerializer.Serialize(row.Result)); reports.Add(row.Result); }
                return rows;
            }
            void Observe(FileRow[] rows)
            {
                foreach (var row in rows)
                    row.PropertyChanged += (_, _) =>
                    {
                        if (row.Result.State != OperationState.Running || row.Status != "Removing temporary files") return;
                        foreach (var record in Directory.EnumerateFiles(contexts, "*.ownership"))
                        {
                            var copy = Path.Combine(retained, Path.GetFileName(record));
                            if (!File.Exists(copy)) File.Copy(record, copy);
                            using var journal = OfficeOwnershipJournal.Open(copy, contexts, worker.OfficeEngineDirectory);
                            if (OfficeFormatPolicy.Spreadsheet(journal.Owner.Work.Format))
                            {
                                var snapshot = journal.Owner.Work.WorkbookPath;
                                if (File.Exists(snapshot)) File.Copy(snapshot, Path.Combine(retained, journal.Owner.Work.ItemId + Path.GetExtension(snapshot)), true);
                            }
                        }
                    };
            }
        }
        var interruptionOutput = Path.Combine(root, "interruption-output"); Directory.CreateDirectory(interruptionOutput);
        var interruptionSources = documents.Take(2).Select(path => new OfficeConversionSource(Guid.NewGuid(), path,
            Path.GetExtension(path)[1..], path.EndsWith(".ods") ? "cached" : "none", new FileInfo(path).Length, Hash(path))).ToArray();
        var interruptionPlan = OfficeConversionPlan.Create(Guid.NewGuid(), interruptionSources,
            new("convert", new(OutputDirectory: interruptionOutput))).Confirm();
        using (var cancellation = new CancellationTokenSource())
        await using (var executor = new OfficeConversionExecutor(worker,
            new OutputPublisher(Path.Combine(root, "cancel-records"), new NoRecycle(), io: new CancelPublication(cancellation)), access, contexts))
        {
            var cancelled = await executor.ExecuteAsync(interruptionPlan, Capture, cancellation.Token);
            Check(cancelled.Results.All(result => result.State == OperationState.Cancelled) && !Directory.EnumerateFiles(interruptionOutput).Any(),
                "cancellation before publication cancels current and remaining ODF files without output");
        }
        await using (var executor = new OfficeConversionExecutor(worker,
            new OutputPublisher(Path.Combine(root, "death-records"), new NoRecycle()), access, contexts))
        {
            Task? stopped = null;
            using var deadline = new CancellationTokenSource(TimeSpan.FromSeconds(30));
            var death = await executor.ExecuteAsync(interruptionPlan, result =>
            {
                Capture(result);
                if (result.Message == "Creating PDF" && stopped is null)
                    stopped = Task.Run(async () =>
                    {
                        // Stop an admitted native export, not the launch handshake
                        // which is allowed to restart before any work is sent.
                        while (worker.ProcessId is null || !Directory.EnumerateFiles(contexts, "registrymodifications.xcu", SearchOption.AllDirectories).Any())
                            await Task.Delay(10, deadline.Token);
                        using var process = Process.GetProcessById(worker.ProcessId!.Value);
                        process.Kill(); await process.WaitForExitAsync(deadline.Token);
                    });
            }, default);
            if (stopped is not null) await stopped;
            File.WriteAllText(Path.Combine(root, "worker-stop.json"), JsonSerializer.Serialize(death));
            Check(stopped is not null && death.Results[0].State == OperationState.Failed && death.Results[1].State == OperationState.Succeeded &&
                Directory.GetFiles(interruptionOutput, "*.pdf").Length == 1,
                "worker termination publishes no failed ODT output and lets the remaining ODS continue");
        }
        Check(before.All(pair => Hash(pair.Key) == pair.Value.Sha256 && File.GetLastWriteTimeUtc(pair.Key) == pair.Value.Written),
            "every authored original retains exact bytes and write time");
        await worker.DisposeAsync();
        Check(worker.ProcessId is null && !Directory.EnumerateFileSystemEntries(contexts).Any(), "worker and all document contexts are retired");
        var profiles = new List<object>();
        foreach (var record in Directory.EnumerateFiles(retained, "*.ownership"))
        {
            using var journal = OfficeOwnershipJournal.Open(record, contexts, worker.OfficeEngineDirectory);
            var work = journal.Owner.Work;
            var sid = journal.Changes.Single(change => change.Step == OfficeOwnershipStep.ProfileCreated).Sid!;
            using var mapping = Registry.CurrentUser.OpenSubKey(@"Software\Classes\Local Settings\Software\Microsoft\Windows\CurrentVersion\AppContainer\Mappings\" + sid);
            Check(mapping is null && !Directory.Exists(OfficeOwnershipJournal.ExpectedProfileDirectory(work.ProfileName)), "disposable profile removed: " + work.ItemId);
            profiles.Add(new { work.ProfileName, Sid = sid, Removed = true, ContextRetired = true });
        }
        File.WriteAllText(Path.Combine(root, "results.json"), JsonSerializer.Serialize(new { Passed = true, Checks = checks, Results = reports,
            Originals = before, Profiles = profiles, FontReviews = fontPrompts }, new JsonSerializerOptions { WriteIndented = true }));
        Console.WriteLine($"Passed {checks.Count} OpenDocument actual-worker workflow checks.");

        void Capture(FileResult result)
        {
            if (result.State != OperationState.Running || result.Message != "Removing temporary files") return;
            foreach (var record in Directory.EnumerateFiles(contexts, "*.ownership"))
            {
                var copy = Path.Combine(retained, Path.GetFileName(record));
                if (!File.Exists(copy)) File.Copy(record, copy);
            }
        }

        void Check(bool condition, string message)
        {
            if (!condition) throw new InvalidDataException(message);
            checks.Add(message); Console.WriteLine("PASS: " + message);
        }
    }

    private static string Hash(string path) { using var input = File.OpenRead(path); return Convert.ToHexString(SHA256.HashData(input)); }
    private sealed class NoRecycle : IFileRecycler
    {
        public Task<RecycleResult> RecycleAsync(string path, FileFingerprint expected, CancellationToken token) =>
            throw new InvalidOperationException("OpenDocument conversion must keep originals.");
    }
    private sealed class FailOncePublication : PublicationIo
    {
        internal bool FailNext;
        public override void Checkpoint(PublicationStage stage)
        { if (stage == PublicationStage.Validated && FailNext) { FailNext = false; throw new IOException("Authored publication failure."); } }
    }
    private sealed class CancelPublication(CancellationTokenSource cancellation) : PublicationIo
    {
        public override void Checkpoint(PublicationStage stage)
        { if (stage == PublicationStage.Validated) cancellation.Cancel(); }
    }
    private sealed class Access : IOperationAccess
    {
        internal int Admissions;
        public Task<OperationAccessStatus> ReadAccessAsync(CancellationToken cancellationToken = default) => Task.FromResult(new OperationAccessStatus(true, "Test access."));
        private Task<OperationAdmission> Admit(Guid batch) { Admissions++; return Task.FromResult(new OperationAdmission(new(true, "Test access."), batch)); }
        public Task<OperationAdmission> AdmitConversionAsync(ConfirmedOfficeConversion confirmed, CancellationToken token) => Admit(confirmed.Plan.BatchId);
        public Task<OperationAdmission> AdmitConversionAsync(ConfirmedImagePdf confirmed, CancellationToken token) => Admit(confirmed.Plan.BatchId);
        public Task<OperationAdmission> AdmitConversionAsync(ContextSuite.Core.Images.ConfirmedImageBatch confirmed, CancellationToken token) => throw new InvalidOperationException();
        public Task<OperationAdmission> AdmitOptimizationAsync(ContextSuite.Core.Images.ConfirmedPngOptimization confirmed, CancellationToken token) => throw new InvalidOperationException();
    }
}
