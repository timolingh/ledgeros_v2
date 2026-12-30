# LedgerOS User Manual Review

Reviewed 30 November 2026 against repository revision `21f7c2a` and the current working-tree source. This is an author self-assessment against the rubric presented before drafting. It is not an independent acceptance test or certification of LedgerOS accounting correctness.

The deliverable is [LedgerOS User Manual](../../../docs/user/user-manual.md), written for a bookkeeper with formal accounting training. It uses the repository's Markdown documentation format so it can be maintained alongside the product specification.

## Scoring method

Each criterion receives an integer rating from 1 to 5, where 1 is inadequate, 3 is usable with gaps, and 5 is complete and verified for the stated scope. Weighted points equal rating divided by 5 times weight. Acceptance requires at least 90/100, ratings of at least 4 for accuracy and accounting controls, and no known material error or unsupported feature presented as available.

## Draft and revision

| Criterion | Weight | First draft rating | Revised rating | Revised weighted points |
|---|---:|---:|---:|---:|
| Accuracy and verification | 20 | 4 | 4 | 16 |
| Workflow coverage | 20 | 5 | 5 | 20 |
| Procedural clarity | 15 | 3 | 4 | 12 |
| Accounting effects and controls | 15 | 5 | 5 | 15 |
| Exceptions and recovery | 10 | 4 | 4 | 8 |
| Audience fit | 10 | 5 | 5 | 10 |
| Organization and reference value | 5 | 4 | 5 | 5 |
| Readability and presentation | 5 | 4 | 5 | 5 |
| **Total** | **100** | **86 points** | | **91 points** |

The first draft provided setup, journals, corrections, AR/AP, settlements, credits/refunds, banking, reporting, tax mapping, close, and audit procedures. The review identified slow task discovery, insufficient worked practice, and scattered error-recovery guidance.

The revision added a task-to-interface index with outcome checks, a document/settlement status reference, ten common exception scenarios with next actions and resolution evidence, and an end-to-end invoice/bill/payment example tied to trial balances, financial statements, and the operational bank limitation. It also replaced an awkward generated model label with a plain reference to the match list and clarified posted versus derived unpaid status.

## Evidence for the final ratings

| Criterion | Evidence and rating rationale |
|---|---|
| Accuracy and verification | Procedures were compared with the active PRD, Admin registration/actions, URL routing, serializers, posting/reversal, bank services, reporting, and settlement selectors. Availability and defects are stated next to the affected procedure. Rating 4 because no live browser walkthrough or deployed-client acceptance test was performed. |
| Workflow coverage | All current bookkeeper-relevant areas in the PRD are covered, including opening-balance planning, reference data, AR/AP handoffs, historical bill linking, tax mapping, saved views, close/reopen/lock, and audit review. Missing capabilities are identified without inventing workflows. API credential administration and deployment engineering are assigned to technical support. |
| Procedural clarity | Major procedures specify prerequisites, actor/interface, ordered steps and completion checks. Exact available Admin action names are used. Rating 4 because connected application navigation varies by installation and service-only activities necessarily require operator handoffs. |
| Accounting effects and controls | Journal templates, date/period behavior, draft exclusion, reversal history, settlement identity, duplicate prevention, inactive-account risk, operational-versus-GL bank balance, report signs, credit allocation/date defects and terminal locking are explained with practical checks. No new accounting policy is invented for unresolved treatment. |
| Exceptions and recovery | Ten recovery scenarios, uncertain-response retry controls, linked-record correction boundaries, escalation inputs and evidence retention are provided. Rating 4 because several application defects have no supported self-service recovery; the manual can define investigation and escalation but cannot supply an absent repair workflow. |
| Audience fit | Uses AR/AP control accounts, accruals, cutover, signed balances, funding and workpapers directly. Explains LedgerOS-specific behavior without introductory bookkeeping lessons. |
| Organization and reference value | Linked contents, task index, task-focused sections, state reference, journal-effect tables and exception matrix support both sequential learning and desk reference. |
| Readability and presentation | Consistent Markdown headings, numbered procedures, compact comparison/reference tables, visible completion checks and a numerically consistent worked example. Text uses interface labels and code formatting consistently. This rating concerns the delivered Markdown, not a separately typeset Word/PDF layout. |

## Source traceability

These are implementation references for maintaining the manual, separate from its bookkeeper-facing procedures.

| Manual area | Primary repository evidence |
|---|---|
| Product boundary and known limitations | [Active product specification](../../../docs/PRD.md) |
| Human navigation, available models and action labels | [Admin implementation](../../../apps/accounting/admin.py) |
| Authentication and human report access | [Runtime settings](../../../config/settings/base.py), [API views](../../../apps/accounting/api/views.py) |
| Setup and historical reference data risks | [Shared writes](../../../apps/accounting/services/writes.py), [chart import](../../../apps/accounting/services/chart_import.py) |
| Journal and reversal instructions | [Posting service](../../../apps/accounting/services/posting.py), [reversal service](../../../apps/accounting/services/reversal.py), [journal model](../../../apps/accounting/models/journals.py) |
| Period lifecycle | [Period service](../../../apps/accounting/services/periods.py), [transition rules](../../../apps/accounting/transition_rules.py) |
| Invoice, bill, settlement and credit behavior | [AR/AP services](../../../apps/accounting/services/ar_ap.py), [submission services](../../../apps/accounting/services/api_ingestion.py), [submission validation](../../../apps/accounting/api/ingestion_serializers.py) |
| Current bill settlement status | [Bill status selector](../../../apps/accounting/selectors/bill_status.py) |
| Banking and reconciliation | [Banking services](../../../apps/accounting/services/banking.py), [operational balance selector](../../../apps/accounting/selectors/banking.py) |
| Report paths and execution | [API routes](../../../apps/accounting/api/urls.py), [report services](../../../apps/accounting/services/reporting.py) |
| Balance signs and as-of schedules | [Balance selectors](../../../apps/accounting/selectors/balances.py), [as-of selectors](../../../apps/accounting/selectors/reporting.py) |
| Saved report and tax configuration | [Report and tax models](../../../apps/accounting/models/reporting.py) |

## Verification and acceptance

Source review checked the described accounting behavior against current implementation and the PRD's explicit defect disclosures. The manual does not claim that those defects have been fixed.

A read-only documentation validation was run in the project's Docker `web` container. It checked all contents anchors, Markdown table column consistency, the five exact Admin action labels used in procedures, and the worked example's cash, asset, income and trial-balance arithmetic. All checks passed. No application code, database records, accounting behavior, or user permissions were changed.

The manual meets the requested threshold at **91/100**: accuracy is 4/5 and accounting controls are 5/5. No known material documentation error remains after review. The remaining limitations are source-level rather than live UI verification, installation-dependent connected software, and unavailable self-service repairs. Reassess the affected procedures when those capabilities or defects change.
