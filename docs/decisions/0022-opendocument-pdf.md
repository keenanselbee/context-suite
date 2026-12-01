0022: OpenDocument To PDF
========================

Status: Accepted, 2026-12-01.


Decision
--------

Add ordinary ODT, ODS, and ODP to the existing Convert > PDF action. The owner
selected this addition after reviewing remaining reference-program capabilities.
It extends decision 0019's document boundary while preserving decisions 0018 and
0021: a context-menu-first, free, local utility with necessary prompts only.

Each source produces its own validated PDF copy. Reuse the selected Office engine,
isolated execution, font review, independent validation, and publication contracts.
Spreadsheet calculation semantics require explicit, tested policy; external data
must not refresh. Recognized files and engine filters alone do not establish
supported variants or fidelity.

Do not add folder processing, custom presets, a general workspace, flat XML or
template conversion, or legacy Office conversion. Unsupported content remains
available to Analyze and receives an actionable conversion refusal.


Acceptance And Status
---------------------

Source implementation and bounded local verification are complete in the
[OpenDocument PDF goal](../opendocument-pdf-goal.md), including actual-engine export,
application publication, spreadsheet policies and presentation visibility.
Installation and release acceptance remain separate from this source change.
