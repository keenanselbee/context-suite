#pragma once

// Independently declared prefixes of the pinned LibreOfficeKit C ABI.
struct OfficeKit;
struct OfficeDocument;
struct OfficeMethods {
    size_t bytes;
    void (*destroy)(OfficeKit*);
    OfficeDocument* (*load)(OfficeKit*, const char*);
    char* (*error)(OfficeKit*);
    OfficeDocument* (*loadWithOptions)(OfficeKit*, const char*, const char*);
    void (*freeError)(char*);
    void (*unusedStableMembers[7])();
    void (*runLoop)(OfficeKit*, int (*)(void*, int), void (*)(void*), void*);
};
struct DocumentMethods {
    size_t bytes;
    void (*destroy)(OfficeDocument*);
    int (*saveAs)(OfficeDocument*, const char*, const char*, const char*);
    int (*type)(OfficeDocument*);
    void (*unusedRenderingMembers[9])();
    void (*initializeForRendering)(OfficeDocument*, const char*);
    void (*registerCallback)(OfficeDocument*, void (*)(int, const char*, void*), void*);
    void (*unusedInputMembers[2])();
    void (*postCommand)(OfficeDocument*, const char*, const char*, bool);
    void (*unusedSelectionAndViewportMembers[8])();
    int (*createView)(OfficeDocument*);
    void (*destroyView)(OfficeDocument*, int);
    void (*setView)(OfficeDocument*, int);
    int (*getView)(OfficeDocument*);
};
static_assert(sizeof(void*) == 8 && sizeof(DocumentMethods) == 240, "Pinned Windows x64 document ABI prefix");
struct OfficeKit { OfficeMethods* methods; };
struct OfficeDocument { DocumentMethods* methods; };

struct FontReports {
    std::vector<std::string> payloads;
    size_t bytes = 0;
    bool invalid = false;
    bool calculationFinished = false;
    bool calculationSucceeded = false;
};

void ReportFonts(int type, const char* payload, void* context) noexcept {
    auto& reports = *static_cast<FontReports*>(context);
    if (type == 16) { // Pinned LOK_CALLBACK_UNO_COMMAND_RESULT.
        // Only one fixed command is dispatched. Engine-generated JSON remains
        // bounded; escaped text cannot match these complete property tokens.
        try {
            const auto size = payload ? strnlen_s(payload, 4097) : 0;
            if (size == 0 || size > 4096) { reports.invalid = true; return; }
            std::string result; bool quoted = false, escaped = false;
            for (size_t index = 0; index < size; ++index) {
                const char value = payload[index];
                if (quoted || (value != ' ' && value != '\t' && value != '\r' && value != '\n')) result += value;
                if (value == '"' && !escaped) quoted = !quoted;
                escaped = value == '\\' && !escaped;
            }
            if (result.find("\"commandName\":\".uno:CalculateHard\"") == std::string::npos) return;
            if (reports.calculationFinished) { reports.invalid = true; return; }
            reports.calculationFinished = true;
            reports.calculationSucceeded = result.find("\"success\":true") != std::string::npos;
        } catch (...) { reports.invalid = true; }
        return;
    }
    if (type != 57) return; // Pinned LOK_CALLBACK_FONTS_MISSING.
    const auto length = payload ? strnlen_s(payload, 16385) : 0;
    if (reports.invalid || reports.payloads.size() >= 4 || length == 0 || length > 16384 - reports.bytes) {
        reports.invalid = true; return;
    }
    try { reports.payloads.emplace_back(payload, length); reports.bytes += length; }
    catch (...) { reports.invalid = true; }
}

std::string EncodeFontReports(const FontReports& reports) {
    Require(!reports.invalid, "Bounded renderer font reports");
    // Hex keeps untrusted engine JSON out of the terminal JSON syntax. The
    // managed reader validates decoded UTF-8, fields and family names before use.
    const char* digits = "0123456789ABCDEF";
    std::string result = "[";
    for (const auto& report : reports.payloads) {
        if (result.size() != 1) result += ',';
        result += '"';
        for (const unsigned char byte : report) { result += digits[byte >> 4]; result += digits[byte & 15]; }
        result += '"';
    }
    result += ']'; return result;
}

std::string Utf8(const std::wstring& text) {
    const auto count = WideCharToMultiByte(CP_UTF8, WC_ERR_INVALID_CHARS, text.c_str(), -1, nullptr, 0, nullptr, nullptr);
    Require(count > 0 && count < 32768, "Path encoding limit");
    std::string result(static_cast<size_t>(count), '\0');
    Require(WideCharToMultiByte(CP_UTF8, WC_ERR_INVALID_CHARS, text.c_str(), -1, result.data(), count, nullptr, nullptr) == count, "Path encoding");
    result.pop_back(); return result;
}

std::string FileUri(const fs::path& path) {
    const auto text = path.generic_wstring();
    Require(text.size() > 3 && text[1] == L':' && text[2] == L'/', "Local staging path required");
    const auto bytes = Utf8(text);
    const char* digits = "0123456789ABCDEF";
    std::string result = "file:///";
    for (const unsigned char value : bytes) {
        if ((value >= 'a' && value <= 'z') || (value >= 'A' && value <= 'Z') || (value >= '0' && value <= '9') ||
            value == '-' || value == '.' || value == '_' || value == '~' || value == '/' || value == ':') result.push_back(static_cast<char>(value));
        else { result.push_back('%'); result.push_back(digits[value >> 4]); result.push_back(digits[value & 15]); }
    }
    return result;
}

std::function<void()> work;
bool (*inExecute)() = nullptr;
bool (*onMainThread)() = nullptr;
void CALLBACK WorkTimer(HWND, UINT, UINT_PTR timer, DWORD) {
    if (!inExecute()) return;
    (void)timer;
    work();
}

std::string Export(const fs::path& program, const fs::path& profile, const fs::path& source, const fs::path& output,
    int family, bool openDocumentSpreadsheet, bool recalculate) {
    Require(SetDefaultDllDirectories(LOAD_LIBRARY_SEARCH_SYSTEM32 | LOAD_LIBRARY_SEARCH_USER_DIRS) != FALSE, "DLL search policy");
    Require(AddDllDirectory(program.c_str()) != nullptr, "Verified engine directory");
    Require(LoadLibraryExW((program / L"sal3.dll").c_str(), nullptr, LOAD_LIBRARY_SEARCH_DLL_LOAD_DIR | LOAD_LIBRARY_SEARCH_DEFAULT_DIRS) != nullptr, "Engine runtime load");
    const auto module = LoadLibraryExW((program / L"sofficeapp.dll").c_str(), nullptr, LOAD_LIBRARY_SEARCH_DLL_LOAD_DIR | LOAD_LIBRARY_SEARCH_DEFAULT_DIRS);
    Require(module != nullptr, "Engine load");
    const auto initialize = reinterpret_cast<OfficeKit* (*)(const char*, const char*)>(GetProcAddress(module, "libreofficekit_hook_2"));
    Require(initialize != nullptr, "Pinned engine hook");
    phase = "engine initialization";
    const auto kit = initialize(Utf8(program.native()).c_str(), FileUri(profile).c_str());
    Require(kit && kit->methods && kit->methods->bytes >= sizeof(OfficeMethods) && kit->methods->destroy &&
        kit->methods->loadWithOptions && kit->methods->runLoop, "Engine ABI");
    // The pinned source-built renderer keeps its Windows loop in a separate library.
    const auto loopModule = LoadLibraryExW((program / L"vcllo.dll").c_str(), nullptr,
        LOAD_LIBRARY_SEARCH_DLL_LOAD_DIR | LOAD_LIBRARY_SEARCH_DEFAULT_DIRS);
    Require(loopModule != nullptr, "Pinned Windows loop library");
    inExecute = reinterpret_cast<bool (*)()>(GetProcAddress(loopModule, "?IsInExecute@Application@@SA_NXZ"));
    onMainThread = reinterpret_cast<bool (*)()>(GetProcAddress(loopModule, "?IsMainThread@Application@@SA_NXZ"));
    Require(inExecute && onMainThread, "Pinned Windows loop exports");
    std::exception_ptr failure;
    bool destroyed = false, exported = false;
    FontReports fontReports;
    std::thread destroyer;
    OfficeDocument* document = nullptr;
    bool calculationRequested = false, finishing = false, working = false;
    work = [&] {
        if (finishing || working) return;
        working = true;
        struct WorkGuard { bool& value; ~WorkGuard() { value = false; } } workGuard{working};
        try {
            Require(onMainThread(), "Engine main thread");
            if (!document) {
                phase = "document loading";
                document = kit->methods->loadWithOptions(kit, FileUri(source).c_str(),
                    "Batch=true,EnableMacrosExecution=false,MacroSecurityLevel=3");
                Require(document && document->methods && document->methods->bytes >= sizeof(DocumentMethods) &&
                    document->methods->destroy && document->methods->saveAs && document->methods->type &&
                    document->methods->registerCallback && document->methods->postCommand, "Document load");
                Require(document->methods->type(document) == family, "Document family");
                if (openDocumentSpreadsheet && recalculate) {
                    Require(document->methods->initializeForRendering && document->methods->createView &&
                        document->methods->setView && document->methods->getView, "Spreadsheet view activation ABI");
                    phase = "spreadsheet view activation";
                    const int originalView = document->methods->getView(document);
                    Require(originalView >= 0, "Original spreadsheet view");
                    const int temporaryView = document->methods->createView(document);
                    Require(temporaryView >= 0 && temporaryView != originalView, "Temporary spreadsheet view");
                    // Setting an already-current view is a no-op in the pinned
                    // engine. A real switch back establishes desktop activeFrame,
                    // which the fixed CalculateHard dispatch needs to find Calc.
                    document->methods->setView(document, originalView);
                    // Retain the temporary view until component disposal rather
                    // than risk changing the active frame by closing it here.
                    // The pinned document destructor disposes the whole component.
                    phase = "spreadsheet rendering initialization";
                    document->methods->initializeForRendering(document, "{}");
                }
                document->methods->registerCallback(document, ReportFonts, &fontReports);
            }
            Require(!fontReports.invalid, "Bounded renderer font reports");
            if (openDocumentSpreadsheet && recalculate) {
                if (!calculationRequested) {
                    phase = "explicit OpenDocument recalculation";
                    calculationRequested = true;
                    document->methods->postCommand(document, ".uno:CalculateHard", "{}", true);
                    Require(kit->methods->error && kit->methods->freeError, "Engine diagnostic ABI");
                    char* error = kit->methods->error(kit);
                    const bool dispatchFailed = error && strstr(error, "Failed to dispatch .uno:CalculateHard");
                    if (error) kit->methods->freeError(error);
                    Require(!dispatchFailed, "Explicit spreadsheet recalculation dispatch");
                    return;
                }
                // Let the engine loop dispatch the fixed command and its completion.
                // The outer sandbox deadline still bounds missing callbacks.
                if (!fontReports.calculationFinished) return;
                Require(fontReports.calculationSucceeded, "Explicit OpenDocument recalculation completion");
            }
            const char* options = R"({"UseLosslessCompression":{"type":"boolean","value":"true"},"ReduceImageResolution":{"type":"boolean","value":"false"},"UseTaggedPDF":{"type":"boolean","value":"true"},"ExportBookmarks":{"type":"boolean","value":"true"},"ExportNotes":{"type":"boolean","value":"false"},"ExportNotesPages":{"type":"boolean","value":"false"},"ExportOnlyNotesPages":{"type":"boolean","value":"false"},"ExportHiddenSlides":{"type":"boolean","value":"false"},"SinglePageSheets":{"type":"boolean","value":"false"},"ExportFormFields":{"type":"boolean","value":"false"},"IsAddStream":{"type":"boolean","value":"false"},"EncryptFile":{"type":"boolean","value":"false"},"ExportTrackedChanges":{"type":"boolean","value":"false"},"SelectPdfVersion":{"type":"long","value":"17"}})";
            phase = "PDF export";
            Require(document->methods->saveAs(document, FileUri(output).c_str(), "pdf", options) != 0, "PDF export");
            if (family == 1) {
                // Same loaded document; no TakeOwnership or source rewrite.
                // The owner independently inspects these calculated values.
                phase = "calculated workbook export";
                const auto workbook = output.parent_path() / (openDocumentSpreadsheet ? L"calculated.ods" : L"calculated.xlsx");
                Require(document->methods->saveAs(document, FileUri(workbook).c_str(), openDocumentSpreadsheet ? "ods" : "xlsx", nullptr) != 0, "Calculated workbook export");
            }
            document->methods->registerCallback(document, nullptr, nullptr);
            Require(!fontReports.invalid, "Bounded renderer font reports");
            exported = true;
        } catch (...) { failure = std::current_exception(); }
        finishing = true;
        if (document && document->methods && document->methods->destroy) document->methods->destroy(document);
        document = nullptr;
        destroyer = std::thread([&] { kit->methods->destroy(kit); destroyed = true; });
    };
    const auto timer = SetTimer(nullptr, 0, 100, WorkTimer);
    Require(timer != 0, "Engine readiness timer");
    struct TimerGuard { UINT_PTR value; ~TimerGuard() { KillTimer(nullptr, value); } } timerGuard{timer};
    kit->methods->runLoop(kit, [](void*, int) { return 0; }, [](void*) {}, nullptr);
    if (destroyer.joinable()) destroyer.join();
    work = {};
    if (failure) std::rethrow_exception(failure);
    Require(exported && destroyed, "Complete export and engine shutdown");
    // Loaded runtime modules remain mapped until this single-operation process exits.
    return EncodeFontReports(fontReports);
}
