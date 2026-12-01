OpenDocument To PDF
==================

Status: core admission and transport implemented, 2026-12-01. Engine integration
and workflow verification are pending. This goal adds ordinary ODT, ODS, and ODP inputs to the existing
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
