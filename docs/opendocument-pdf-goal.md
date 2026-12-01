OpenDocument To PDF
==================

Status: source implementation and local actual-worker acceptance complete,
2026-12-01. Release and installation remain separate. This goal adds ordinary
ODT, ODS, and ODP inputs to the existing
Convert > PDF command under [decision 0022](decisions/0022-opendocument-pdf.md).


Product Contract
----------------

Right-click one or more documents and choose Convert > PDF. Produce one validated,
collision-safe PDF copy per document, retaining the originals regardless of the
overwrite preference. Keep the existing coordinated batch, quiet success,
progress/cancellation, per-file problems, and retry. Do not introduce a workspace,
routine planner, folder processing, or another Explorer destination.

Reuse the selected local Office engine, isolated document context, bounded worker,
font-substitution review, independent PDF validation, and application publication.
Engine capability alone does not authorize a document variant. Require matching
ordinary package identity, bounded complete admission checks, and explicit refusals
for unsupported protected, active, linked, or ambiguous content. Existing Analyze
and package optimization remain independent.

Spreadsheet formula behavior must be explicit and verified. Preserve saved values
when that mode is selected; never silently recalculate or refresh external data.
Reuse the existing calculation choice only for modes demonstrated by the selected
engine. Presentation export retains saved visible slide order and excludes notes;
unsupported interactive or animated content must receive a truthful result.

Templates, flat XML documents, legacy Office conversion, OCR, and general editing
are outside this goal. Broader layout fidelity must not be inferred from a few
fixtures. Source implementation, engine verification, packaged release, and
installation are separate claims.


Milestones
----------

1. Record the accepted boundary and verification plan.
2. Implement and test exact package admission and typed export contracts without
   enabling unverified Explorer commands.
3. Integrate the engine, existing PDF action, and publication/recovery path;
   verify all three families and mixed selections before advertising support.
4. Review the complete task diff, record evidence and limitations, and commit
   the remaining coherent work. Preserve unrelated working changes.

The owner authorized implementation and meaningful milestone commits. Each commit
requires a concrete diff review and its relevant passing checks. Push, installation,
registration, and public release are not part of this goal.


Acceptance
----------

- Identify ODT/ODS/ODP by agreeing MIME, manifest, and XML content, with matching
  supported variants. Refuse malformed, conflicting, incomplete, and oversized
  inspection instead of passing unchecked documents to the renderer.
- Exercise active/external content, encryption, signatures, embedded objects,
  formula/cache handling, hidden slides, and unsupported variants.
- Export authored text, spreadsheet, and presentation fixtures through the actual
  pinned engine and application/worker route. Independently inspect PDF pages,
  text, geometry, and representative rendered layout; preserve source hashes.
- Verify mandatory copies, output collisions, mixed OOXML/OpenDocument/image
  selections, missing engines, cancellation, failure, and selective retry.
- Run relevant foundation, shell, production-source, and repository checks. Reuse
  existing engines without modifying installed or reserved payloads. Record exact
  tested source/runtime identities and distinguish local results from remote CI.
- Keep task scratch under a unique local-only `.codex-temp` run. Retain concise
  evidence and necessary active inputs; clean only verified task-owned disposable
  outputs after successful checks and process shutdown.


Core Milestone, 2026-12-01
-------------------------

The bounded ODF admission reader and typed Office contracts now distinguish the
three ordinary formats, require explicit ODS calculation policy, and bind a native
ODS validation snapshot. Independent cell-value inspection detects changed saved
values, missing formula caches, and formula errors. Explorer routing remains
unchanged until actual-engine and publication acceptance.

Local foundation verification passed 5,237 contracts. The focused OpenDocument
and Office transport checks also passed. Evidence is local-only under
`.codex-temp/odf-284e20b4` and `.codex-temp/ft-4ccac36fb977`; the latter removed its
successful disposable fixtures. This is core-source evidence, not installation,
native rendering, or remote CI acceptance.


Bounded Conversion Contract
---------------------------

Admission requires an ordinary stored first `mimetype`, agreeing manifest and
body, safe package paths, and complete inspection of supported XML. The existing
ZIP32 reader limits each inspected member to 256 KiB and total expanded inspected
data to 1 MiB; compressed source size alone does not establish eligibility.
Only internal PNG/JPEG images are admitted. Templates, flat XML, embedded objects,
signatures/encryption, scripts/forms, DDE/external data, tracked changes, unsupported
extensions and unreviewed formulas receive refusals. This is a passive subset,
not universal ODF support or a general rendering-fidelity guarantee.

ODS keeps the existing explicit calculation choice. Saved-values mode compares
typed cell values against the renderer's independently inspected ODS snapshot;
missing caches or changed values prevent publication. It cannot promise that
the renderer will preserve every stale cache. Recalculate activates a bounded
temporary spreadsheet view and dispatches one fixed hard-calculation command,
waiting for its successful completion. Formula errors prevent publication. No
source formula or original document is rewritten, and external data is refused.

ODP visibility comes from content automatic drawing-page styles, matching the
pinned importer. Unverified direct visibility and parent-style inheritance are
refused. After export, the inspected visible-slide count must match the independent
PDF readers before publication. Speaker notes and hidden slides are excluded.

The authored host revision is recorded separately from the unchanged pinned
LibreOffice runtime archive and reduction recipe. `hostRevision` binds the new
executable/source identities to that runtime; it does not claim the new host was
present in the historical archive. Engine staging continues to require all exact
runtime members, source pins and notices.

Reproduction uses the current built worker in a separate scratch payload, with
the selected Office host/runtime and existing PDF engines. After building the
worker and contract harness, run:

```powershell
python -B tools/office-engine/Test-OpenDocumentPdf.py `
  --worker '<task scratch worker>/ContextSuite.Worker.exe' `
  --evidence '<new repository .codex-temp evidence directory>' `
  --disposable-profiles
```

The runner verifies input identities, uses disposable native profiles, and retains
results, source hashes, PDF outputs and cleanup evidence. It neither installs nor
registers Context Suite. Native failure diagnosis is available through the PDF
contract harness's `--opendocument-native` entry point for authored scratch inputs;
native diagnostics stay in explicitly selected local test evidence.


Integration Acceptance, 2026-12-01
---------------------------------

The final replay passed 37 actual-worker checks and verified removal of all 17
disposable native profiles, with empty document contexts and a stopped worker.
It exercised mixed ODF/OOXML/image selection, collision-safe mandatory copies,
current formula caches, stale caches from two producer identities, explicit
recalculation, formula-error refusal, hidden slides/notes, external-content refusal,
publication failure/retry, cancellation and native-export worker termination.
All authored originals retained their exact bytes and modification times.

Foundation verification passed 5,257 contracts. Focused admission/transport
checks passed 525 contracts. Explorer verification
passed 1,040 conversion and 182 optimization/Analyze availability checks. The
host-revision checker passed 37 cases from a clean tracked-source snapshot with
only the intended script changes; source-record checks passed 18 cases. Public
production-source and repository documentation checks passed. These are local
results; no remote CI, installation or release was performed for this goal.

The tested host is SHA256
`150F9FEB32C540792BFDF73A9BC5BB600736D36A0124BC1D9D264F0ABE823F49`,
116,736 bytes. The unchanged runtime inventory remains SHA256
`085E2D0DDE0B7F496FBE1E2562E410C569AD22CB44A6C4EA1C77DC0712690ED8`,
2,348 files. Native/source identities and managed inputs are recorded in the
runner receipt. Independent PDF text/page inspection and rendered sample review
cover authored examples only; narrow spreadsheet columns still clip text as
their saved layout dictates. Broader document-layout fidelity is not certified.

Local-only evidence is retained in `.codex-temp/odf-284e20b4/run-09`, with the
runner receipt at
`.codex-temp/opendocument-pdf-runner/09cca193eafb4f3eb4a3fccca2d4d812`.
The task root retains one reusable worker/runtime payload and bounded diagnostic
runs for reproduction. Earlier failures distinguish host dispatch/visibility
findings from harness fixes; they are not passing acceptance runs. Installed and
reserved production payloads were used only as read-only engine inputs.
