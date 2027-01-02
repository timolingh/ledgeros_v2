# LedgerOS product requirements

Updated 2026-12-30. LedgerOS is a generic accounting backend for a single set of books per deployment. It owns the double-entry ledger, accounting documents, settlement records, bank reconciliation records, and accounting reports. External applications own their business workflows and submit accounting facts through controlled APIs.

This specification describes current functionality and desired behavior together. **Available** means implemented on the stated surface. **Partial** means an implemented path has a stated limitation or defect. **Planned** means desired functionality is absent and its implementation/disposition remains pending. **Out of scope** means it is outside the current product boundary. No planned capability has an implied delivery date.

The documentation dispositions for G18, G19, G20, G25, G29, G32 and G33 have been applied. [G01 · #30](https://github.com/timolingh/ledgeros_v2/issues/30)–[G17 · #45](https://github.com/timolingh/ledgeros_v2/issues/45) are now tracked as high-priority public issues; G01 (#30), G02 (#31), G03 (#32), G04 (#33), G05 (#34), G06 (#35), G07 (#2), G08 (#36), G09 (#37), G10 (#38), G11 (#39), G12 (#40), G16 (#44), and G17 (#45) are implemented under the approved operator and audit policy below; the remaining code findings are unresolved. GitHub closure and release publication are separate steps. Nine other findings await disposition. The [gap review](../archived_docs/reviews/2026-11-25/gap-review.md) supplies detailed evidence and disposition status. Every gap is explained beside its affected capability below; reading historical documents is unnecessary to understand the product.

## Contents

- [Purpose and boundaries](#purpose)
- [Users and permissions](#access)
- [Records and relationships](#records)
- [Setup and configuration](#setup)
- [General ledger and accounting periods](#ledger)
- [Receivables and payables](#documents)
- [Banking and reconciliation](#banking)
- [Reports and tax](#reports)
- [Integration contract](#integration)
- [Audit and recovery](#audit)
- [Deployment and quality](#quality)
- [Deferred and excluded capabilities](#scope)

<a id="purpose"></a>
## Purpose and boundaries

**STACK-001–006, UI-010, REPORT-014/015/018.** The implementation uses Python 3.12+, Django, Django REST Framework, PostgreSQL, and Docker Compose. Django Admin is the existing human interface. There is no separate SPA or dedicated bookkeeping application. Accounting mutations belong in transactional domain services; API/admin/command surfaces should invoke those services. Reports use accounting-owned queries rather than client-supplied SQL or external business tables.

Primary users are technical accounting operators who configure accounts and periods, accountants who inspect and correct entries, and integration developers who submit accounting documents and payments. A nontechnical bookkeeper cannot complete all daily work through the current Admin surface. The product is useful as an integrated backend; it is not a complete standalone bookkeeping UI.

LedgerOS records accounting cash movements; it does not send money, charge cards, fetch bank feeds, or execute payment rails. Recording a liability-funded bill payment represents funding already determined by the caller. Customer/vendor records are accounting counterparties, not CRM or purchasing workflows. Property, lease, tenant, security-deposit lifecycle, payroll, inventory operations, and other industry-specific workflows belong in external products.

**ENTITY-000, ENTITY-001-MVP–004-MVP — available with boundary limits; G32 documentation applied.** Services normally resolve the entity with slug `default`, lazily creating it when needed. Accounts, periods, documents, integration records, and reports follow that default entity. There is no CompanyWorkspace model, per-workspace provisioning, or supported multi-company tenancy. Entity foreign keys provide a possible future schema path, not an isolation guarantee. `/entities/` exposes all entity metadata to authenticated Django users; AuditLog has no entity field and audit reads are global. Unknown `entity_id` input is generally ignored by serializers rather than explicitly rejected. Clients must not use entity input to select books.

Acceptance for the current boundary: supported accounting workflows operate against the deployment default; documentation makes global metadata/audit exposure explicit and does not claim multi-entity access control. Rejecting alternate entity input or hiding metadata remains a future explicit behavior decision rather than an implemented guarantee. Evidence: [entity model](../apps/accounting/models/accounts.py), [view scoping](../apps/accounting/api/views.py).

<a id="access"></a>
## Users and permissions

**UI-001–014, STACK-004, PERM-001/002 — current Admin/auth scope; G18 documentation applied.** The current human operating model is one accounting operator role using built-in Django authentication and Admin. There is no product-specific multi-role workflow or approval model. The shared accounting access rule requires an active staff user in the `Accounting Operator` group, or an active superuser. Staff status or individual accounting model permissions alone do not grant access. Django auth administration remains controlled by its existing permissions; the operator group does not grant user/group administration.

| Surface | Current access and capabilities | Limits |
|---|---|---|
| Django Admin `/admin/` | Shared Accounting Operator rule; setup for accounts, bank accounts, periods, saved reports and tax codes; journal entry editor with post/reverse actions; audit inspection | Customer, vendor, invoice, bill, payment and credit models are not registered; banking transaction, statement, match, reconciliation and sync-event records are read-only |
| Core API under `/api/v1/` | Django session or Basic authentication plus the shared Accounting Operator rule; accounts, periods, journals, saved report views, tax codes, reports, entity metadata and audit reads | Same human access boundary as Admin; no per-record/entity isolation |
| Integration submissions and bank/bill reads | HMAC-only API client authentication for reads and writes; resource scope, plus allowed event type on submissions | These clients do not automatically authenticate to the core session/Basic API |
| Health `/api/v1/health/` | Public; checks database connectivity | Not a business-integrity, migration, backup or full readiness check |

Admin status fields for journals and periods are read-only; actions call posting/reversal/period services. Posted journals are read-only and cannot be deleted through these application surfaces. Banking workflow mutations are service-only except deposit/withdrawal submissions. Saved report definitions can be managed in Admin, but there is no custom financial-report UI.

**PERM-003/004, NFR-SEC-001/002/006 — available; G01 (#30) implemented.** The operator predicate applies to core reads, writes and actions, including entity and audit reads. Integration clients are separate principals authorized by scope/event permissions. Inactive users, nonstaff group members and staff without group membership are denied. Migration creates the named group without granting membership to existing users. Superusers retain accounting access but cannot bypass posted-record, locked-period or audit-immutability restrictions. Membership is checked on each request. Evidence: [permission rule](../apps/accounting/permissions.py), [settings](../config/settings/base.py), [Admin](../apps/accounting/admin.py).


Complete AR/AP entry, reconciliation, dashboards, report export, client status and error-queue screens are absent. They must not be advertised as Admin functionality. A future UI must use explicit service-backed actions, preserve posted facts and show validation/audit history; the former dedicated-screen list is deferred product work, not a current release requirement.

<a id="records"></a>
## Records and relationships

Money fields generally use fixed decimal values with two decimal places; API monetary values are represented as decimal strings. There is no currency or exchange-rate model. A deployment must use one agreed currency; multi-currency validation/conversion is unavailable.

| Record | Meaning, relationships and identity | States |
|---|---|---|
| Entity | Deployment default accounting context; accounts and operational records refer to it | Active flag, default flag |
| Account | Entity-unique code, name, type, normal balance, active flag; journal lines reference it | Active/inactive |
| AccountingPeriod | Inclusive start/end dates, name, status and close/lock timestamps; journals reference a period | `open`, `closed`, `locked` |
| JournalEntry / JournalLine | Dated header, source, actor/timestamps, period, debit/credit lines; a reversal references its original | `draft`, `posted`, `reversed` |
| Customer / Vendor | Entity-unique accounting code and name, optional default AR/AP account; invoices/bills reference them | `active`, `inactive` |
| Invoice / InvoiceLine | Customer, internal number, optional external number/client, date, due date, total and account lines | `draft`, `posted`, `partially_paid`, `paid`, `voided` |
| Bill / BillLine | Vendor equivalent; separate optional supplier invoice reference | Same document states |
| Payment / PaymentApplication | Payment stores source type/source ID, funding account, date and amount; application links it to an invoice or bill and an applied amount | No separate payment lifecycle status; `is_credit_adjustment` distinguishes synthetic credits |
| CreditMemo | Customer/vendor credit amount, date and reason; a synthetic Payment/Application reduces the document balance | No separate credited document state |
| BankAccount / BankTransaction | Bank identity linked to a dedicated asset GL account; deposit/withdrawal identifies its exact posted GL line; ambiguous legacy linkage requires review | Account active/inactive; transaction deposit/withdrawal |
| BankStatementLine / BankReconciliation / Match | Signed statement line; reconciliation bank/date range/opening and ending balances, GL completion snapshot and replacement link; one-to-one current match between statement line and bank transaction | Reconciliation `open`, `completed` |
| ReportView / TaxCode | Saved report type/basis/dates/settings; tax code rate/jurisdiction mapped to a liability account | Tax active flag; report type and basis enums |
| ApiRequestNonce | Client/nonce pair, reservation time and expiry; independent of accounting transactions | Retained for 15 minutes |
| ApiRequestRecord | Entity/client/event/key identity, nonce, request hash/payload, original response and resulting object/journal identifiers | Response status stored after successful processing |
| SyncEventRecord | Shared source system/event/external identity, owning client, source object/time/payload, request hash, original response/status and protected journal link | `received`, `processed`, `failed` enum; ambiguous legacy records require review; failed is not a wired failure workflow |
| AuditLog | Action, record type/ID, optional Django actor, source, timestamp and metadata | Immutable through normal model/Admin/API operations; no entity relationship |

Operational document-to-journal relationships are not uniformly direct foreign keys. Invoice/bill posting journal IDs are recorded in audit/submission results. Bill applications created by the current settlement service have a unique optional journal link; older applications and current invoice applications may not. These distinctions affect reversal detection and recovery.

Evidence: [models](../apps/accounting/models/__init__.py), [AR/AP](../apps/accounting/models/ar_ap.py), [integration](../apps/accounting/models/integration.py), [banking](../apps/accounting/models/banking.py).

<a id="setup"></a>
## Setup and configuration

**GL-001, CONFIG-001–005/008/009/011/012/015 — available within the fields described here.** Accounts have entity-unique codes, valid accounting types and matching normal balances: assets/expenses are debit-normal; liabilities/equity/revenue are credit-normal. There is no parent hierarchy or separate nonposting/control-account flag. Operators configure reference records through supported Admin/API/service paths; `.env` and YAML provide runtime/file configuration. Markdown is documentation, not machine configuration.

The setup sequence is database schema migration, default chart/account setup, creation of non-overlapping periods covering activity dates, and explicit counterparty/bank mapping. `import_coa PATH` reads YAML with a nonempty `accounts` list. Each account requires `code`, `name`, `type`, `normal_balance`; `is_active` is optional. Codes must be distinct, types/sides valid, and normal balances match type. The import creates/updates matching codes atomically, leaves omitted accounts intact, and audits created/updated/unchanged counts. The command applies immediately; it has no preview. The sample chart is setup material, not accounting transaction data.

**GL-002, CONFIG-013/016 — available; [G07 · #2](https://github.com/timolingh/ledgeros_v2/issues/2) implemented.** Account type and normal balance cannot change after posted or reversed history exists, through shared saves, Admin, API or chart import. Names and active status remain editable. Inactive accounts retain their historical trial-balance, balance-sheet and report-detail amounts; new postings require active accounts. A 100 Cash/Revenue posting remains visible and balanced after deactivation. Corrections preserve original ledger records.

**CONFIG-010/014/017–020 — planned; G26 open.** Dry-run create/update/reject preview, create-only mode, safe metadata mode, replace-draft-setup mode, explicit schema version and hierarchy validation are absent. Acceptance: implement typed, validated modes with a nonmutating preview before approved apply; preserve posted account history. Account editing/import is not evidence that these modes exist. Evidence: [writes](../apps/accounting/services/writes.py), [chart import](../apps/accounting/services/chart_import.py), [command](../apps/accounting/management/commands/import_coa.py).

**IMPORT-001–008, BANK-002, REPORT-007/013 — deferred executable CSV; G25 documentation applied.** There is no general CSV importer/exporter, bank-statement CSV parser, customer/vendor CSV loading, opening-balance CSV workflow, or report/journal CSV output. The approved current scope describes file movement limitations rather than adding a dedicated import/export UI. YAML chart import remains available. Desired CSV row validation, balanced opening journals and configurable report export remain deferred capabilities; prose examples must not imply an executable CSV path.

**BASIS-001, CONFIG-007, UI-003 — planned; G28 open.** Workspace default accounting basis, fiscal/numbering settings and feature flags have no settings model/workflow. P&L defaults to accrual and accepts a report-level basis. Acceptance for future defaults: define persisted settings and override precedence without changing historical accounting dates or journal facts.

<a id="ledger"></a>
## General ledger and accounting periods

### Journal entry workflow

**GL-003–006/008/009, NFR-REL-001 — available; [G08 · #36](https://github.com/timolingh/ledgeros_v2/issues/36) implemented.** Create a draft using date, description and at least two debit/credit lines with positive amounts, active default-entity account codes and equal nonzero debit/credit totals. A period must exist for the date even for a draft. Drafts are validated, unposted entries rather than incomplete work-in-progress. Draft updates can replace date, description and lines through the shared service. Drafts never affect ledger balances.

Posting reloads/locks the entry, requires draft status, resolves its date's period and requires `open`, rechecks balance, and atomically sets period/status/posting timestamp and audit record. Creating and posting in one transaction rolls back the entire entry on posting failure; posting a previously saved draft leaves that draft unposted on failure. Direct API status writes and generic journal PUT/DELETE are rejected. The intended immutability guarantee is through supported surfaces; arbitrary ORM/SQL writes are not an approved accounting interface.

**[G08 · #36](https://github.com/timolingh/ledgeros_v2/issues/36) implemented — posting-time validation.** Posting locks and revalidates the persisted journal, lines, accounts and resolved period: at least two lines, valid sides, finite positive amounts, equal nonzero totals, same-entity active accounts and an open period. An account deactivated after draft creation blocks posting. Draft edits recheck persisted status under lock. Rejection leaves posting fields and success audits unchanged; existing boundary rejection auditing remains in effect.

Reversal requires an original normal posted entry and an explicit valid reversal date (API defaults to today's date; Admin uses today's date). It posts a new entry with debit/credit sides swapped, links it through `reversal_of`, marks the original reversed with actor/time, and audits. The original can be reversed once; reversal entries cannot themselves be reversed. The reversal date must have an open period even if the original period is closed. On rejection the original remains posted and no reversal persists. Restoring an economic effect requires a new normal entry with an explanatory description, not a reversal chain.

Ledger-affecting statuses are **posted and reversed**. A reversed original stays in historical balances; its posted reversal offsets it on the reversal date. Debit-normal balance = debits minus credits; credit-normal balance = credits minus debits. Example: post Dr Cash 100 / Cr Revenue 100, then reverse in a later period: the original period retains the sale, cumulative balances after reversal net to zero.

Evidence: [posting](../apps/accounting/services/posting.py), [reversal](../apps/accounting/services/reversal.py), [balance selectors](../apps/accounting/selectors/balances.py), [posting tests](../apps/accounting/tests/test_posting_service.py).

### Period workflow

**PERIOD-001–005 — current lifecycle; G19 documentation applied.** Period ranges are inclusive and the shared save service rejects overlaps within the entity. Allowed transitions are open to closed/locked, closed to open/locked, and unchanged status. Locked is terminal. Both closed and locked reject postings. There is no soft-close override, elevated posting mode, or locked-period reopening workflow. Closed-period reopening accepts an optional reason; a nonempty reason is not currently required. Status changes audit before/after status and supplied reason.

The close process is to review period activity and reporting exceptions, resolve them, then explicitly close or lock. These reviews are an operator responsibility; no automated checklist or approvals gate the status action. A closed period may be reopened through the existing service/action for corrections and closed again. A locked period has no supported reopen recovery path; bypassing the status rule is not a product workflow.

**[G16 · #44](https://github.com/timolingh/ledgeros_v2/issues/44) implemented — date-history protection.** Shared saves reject locked-period metadata/date changes and any date bounds that exclude assigned posted or reversed journals. API and Admin use these checks; Admin keeps locked fields read-only. Safe bounds changes retain all posted history and must still avoid overlapping periods. Drafts are revalidated at posting. Saves and status transitions read current persisted state under lock, so stale callers cannot overwrite a lock. Closed periods can reopen; locked remains terminal.

Evidence: [transitions](../apps/accounting/transition_rules.py), [period services](../apps/accounting/services/periods.py), [save service](../apps/accounting/services/writes.py), [period model](../apps/accounting/models/periods.py).

Ledger-history acceptance (#2, #36, #44):

| Requirement | Enforcement | Verification |
|---|---|---|
| Preserve account classification and inactive history | Shared account saves and balance selectors | [History regression tests](../apps/accounting/tests/test_ledger_history.py): API/Admin/import rejection, 100 Cash/Revenue retained, reversed history |
| Revalidate persisted posting facts atomically | Posting service and shared row locks | Same tests: corrupted drafts, changed configuration, audit rollback and concurrent posting |
| Preserve locked periods and assigned posted dates | Period saves/transitions and Admin forms | Same tests: API/Admin/service edits, stale lock state and safe lifecycle |

Run acceptance in disposable Docker data: `docker compose -p ledgeros-history-qa -f docker-compose.nginx-dev.yml run --rm -e DJANGO_SETTINGS_MODULE=config.settings.test web pytest apps/accounting/tests/test_ledger_history.py`. No schema migration or historical-data rewrite is introduced. Signed drill-down totals (#35) and document/settlement validation are covered by their implemented sections below. Cash recognition (#42) is implemented below; other reporting gaps remain explicitly deferred.

<a id="documents"></a>
## Receivables and payables

### Counterparty setup and document posting

**AR-001/002/003/010/011/012, AP-001/002/003 — available API/service workflows; G20 documentation applied.** Create counterparties explicitly before submitting documents. Customer/vendor upsert finds the entity accounting code, creates missing records or updates name/status and supplied default AR/AP mapping. Creating a counterparty requires a default active account. Existing records without a default must receive one before use. Accounts must resolve to the default entity; the current mapping validators do not enforce AR asset/AP liability account types. Counterparty active/inactive states are stored; a complete inactive-counterparty posting policy is not enforced.

Strict customer provisioning creates a missing customer, verifies an exact name/status/AR match without updating an existing one, or rejects a conflict without mutation. It also rechecks live data on retry; a prior successful response cannot hide a later counterparty conflict. There is no vendor equivalent. Recovery for provisioning conflict is operator review of the mapping; silently falling back to mutable upsert changes the contract.

Invoice and bill submissions resolve existing party codes, require a nonempty line list, active account codes, matching header/line totals, valid dates, and due date on/after document date. They create a draft operational document and immediately post it atomically. Unknown parties are rejected; document submissions never implicitly create them. Service callers may create draft documents separately, but Admin has no document editor and there is no API draft-document endpoint.

| Action | Current journal effect |
|---|---|
| Post invoice | Dr customer default AR for line sum; Cr each invoice line account |
| Post bill | Dr each bill line account; Cr vendor default AP for line sum |
| Apply customer payment | Dr payment funding account; Cr customer default AR |
| Apply vendor payment | Dr vendor default AP; Cr payment funding account |
| Customer credit | Dr first invoice line account; Cr AR |
| Vendor credit | Dr AP; Cr first bill line account |

Invoice line accounts normally represent revenue; bill lines may represent expense or asset accounts. Current API resolvers validate existence/activity rather than a complete semantic account-role policy. Tax computation is not part of these journal templates.

**[G10 · #38](https://github.com/timolingh/ledgeros_v2/issues/38) implemented — shared posting consistency (AR-003, AP-003).** `post_invoice` and `post_bill` lock and reload the persisted draft, its lines and counterparty, then lock the accounting period and mapped accounts through the posting transaction. They require a finite positive header equal to the sum of finite positive lines, due date on/after document date, a default-entity document/counterparty, and active same-entity line and AR/AP accounts. The document date must belong to an open period. Concurrent or stale callers cannot post the same document twice. Callers must save intended draft changes before posting; unsaved caller values are not posting inputs.

A 100 header with 80 in lines is rejected before journal creation, with persisted status and success audits unchanged. A valid 100 invoice posts Dr AR 100 / Cr line accounts 100; a valid 100 bill posts Dr line accounts 100 / Cr AP 100. With no settlements, each has 100 outstanding. Journal, document status and success audits commit or roll back together. Existing posted history is not repaired by this change. Account-type restrictions and inactive-counterparty policy remain as described above; payment and credit validation remain separately tracked.

Acceptance: [document-posting regression tests](../apps/accounting/tests/test_document_posting.py) cover API/direct-service rejection, balances, persisted versus stale inputs, concurrent posting, entity/code collisions, period/account eligibility and audit rollback. Run in disposable Docker data with `docker compose -p ledgeros-docpost-qa -f docker-compose.nginx-dev.yml run --rm -e DJANGO_SETTINGS_MODULE=config.settings.test web pytest apps/accounting/tests/test_document_posting.py`.

Internal numbers are entity-unique. API-generated numbers use `API-INV-`/`API-BILL-` plus a scanned numeric suffix with at least four digits. This is not a workspace numbering sequence or a concurrency-safe numbering guarantee. External numbers are preserved separately and unique per entity/client/number. Bill `supplier_invoice_number` is optional, blank allowed, maximum 255 characters and not unique; it is distinct from both internal and external identity. Historical bills remain blank without backfill. Retrying old responses can omit the new field because responses are replayed unchanged.

Evidence: [ingestion serializers](../apps/accounting/api/ingestion_serializers.py), [document services](../apps/accounting/services/ar_ap.py), [submission services](../apps/accounting/services/api_ingestion.py), [supplier-reference tests](../apps/accounting/tests/test_supplier_invoice_number.py).

### Payments and settlement status

**AR-004/005, AP-004/005 — available; [G09 · #37](https://github.com/timolingh/ledgeros_v2/issues/37) implemented.** API payment input selects `invoice` or `bill`, a client-owned external source reference, positive amount and payment date. It rejects amounts above current outstanding. The payment and application post together on an open accounting date and update target status to partially paid or paid. No network money transfer occurs.

Default API funding is reserved account `1000 Cash` (asset/debit). Account `1010 Undeposited Funds` is available for explicit clearing use, but payments are not forced through it. Existing reserved codes must have their expected name/type/normal balance. Bill payments alone accept `funding_account_code`: an active asset or liability account distinct from the vendor AP account. Invoice requests reject funding selection and historical-event linking fields. Example: a 100 bill paid by card creates Dr AP 100 / Cr card liability 100, settles the bill, and leaves Cash unchanged.

[G09 · #37](https://github.com/timolingh/ledgeros_v2/issues/37) implemented: both shared payment services lock and reload the target, then the payment, before checking source type, target ID, default entity, counterparty and active same-entity funding/control accounts. Funding must differ from the document AR/AP account. Only posted or partially paid targets accept finite positive whole-cent amounts within both outstanding and cumulative unused payment funds. Credit-adjustment payments cannot be reused as cash payments. All existing applications consume availability, including historical unlinked applications; reversing a journal does not automatically release funds or repair the subledger. A payment of 60 may be applied as 20 plus 40, but cannot settle 120. Concurrent applications serialize; rejection leaves application, journal, target status and success audits unchanged. New invoice and bill applications link their settlement journal. Existing records are preserved without backfill.

Acceptance: [payment regression tests](../apps/accounting/tests/test_payment_applications.py) cover partial/full settlement and GL balances, repeated use, stale persisted identities, ineligible targets/accounts, API validation/authorization, rollback, and same/different-payment concurrency. Run in disposable Docker data with `docker compose -p ledgeros-payment-qa -f docker-compose.nginx-dev.yml run --rm -e DJANGO_SETTINGS_MODULE=config.settings.test web pytest apps/accounting/tests/test_payment_applications.py`. Credit eligibility/dates and payment refunds are implemented under #39/#40/#41 below; cash recognition is implemented under #42 below. These changes do not repair previously invalid settlements.

**AR-006 — planned; G21 open.** The API rejects overpayment; it does not create unapplied customer/vendor credit. Desired acceptance: explicitly store and allocate excess without losing its funding, counterparty or audit linkage. This is separate from a credit memo.

For verified historical bill settlement, a bill payment may supply `existing_sync_event_id`. The service requires the event to belong to the default entity, exactly one successful request journal owned by the authenticated client, a posted unreversed non-reversal journal with exactly the expected AP debit/funding credit/amount, and no previous application of that journal. It links the original journal without reposting, uses the original journal date as payment date, and creates the application/status change. This linking path is not a new posting into the original period. Failure leaves journal count/balances unchanged; missing ownership, ambiguity, mismatch or reversal requires operator reconciliation rather than replacement posting or guessing. Arbitrary manual journal IDs are not accepted.

**API-BILL-STATUS-001 — available.** Bill GET accepts 1–100 repeated `external_bill_number` filters and returns only the client's matching bills. Results include document status, total, net amount paid, amount credited, amount refunded, outstanding and supplier reference. Outstanding = header total minus all applications plus recorded refunds; credits are distinguished using the payment credit-adjustment flag. Derived payment statuses are `not_posted`, `voided`, `needs_review`, `paid`, `partially_paid`, `unpaid`. Draft/void status takes precedence; invalid balances or a linked application/refund journal that is not posted trigger review. Older applications without links cannot be assumed unreversed. Missing references are omitted, not a cross-client lookup facility. GET does not mutate accounting state.

Example: bill 100, payment 40 and credit 10 reports paid 40, credited 10, outstanding 50. It is a current settlement view, not as-of aging or GL attribution of unallocated journals. Evidence: [bill selector](../apps/accounting/selectors/bill_status.py), [settlement tests](../apps/accounting/tests/test_api_ingestion.py).

### Credits, refunds and document corrections

**AR-007, AP-006 — partial; G29 documentation applied.** Credits offset the **first source line account**, not a proportional or selected-line allocation. An invoice with revenue lines 60 and 40 receiving credit 10 debits the first revenue account 10 and credits AR 10; the second line account is unchanged. A synthetic credit-adjustment Payment/Application reduces outstanding; cash P&L excludes these synthetic applications. This describes the current allocation limit and does not approve alternative accounting treatment. Partial credits mark a document partially paid; full settlement marks it paid. There is no credited state.

**[G11 · #39](https://github.com/timolingh/ledgeros_v2/issues/39) implemented — credit eligibility/amount/status.** Approved policy: reject the entire credit if it exceeds current outstanding; do not truncate it, create unapplied credit, or permit negative document outstanding. For a document of 100 with 60 already paid, a credit of 50 is rejected and a credit of 40 clears the balance. Fully paid, draft and voided targets are ineligible. Both shared credit services lock and reload the target before validating a finite positive whole-cent amount, default entity, same-entity counterparty and active source/control accounts. Credit and payment applications serialize on the same target lock. Partial settlement sets `partially_paid`; zero outstanding sets `paid`. Memo, synthetic payment, linked application, journal, status and success audit are atomic. Existing records are preserved; no historical settlement repair or unapplied-credit workflow is introduced.

**[G12 · #40](https://github.com/timolingh/ledgeros_v2/issues/40) implemented — date.** Both API and direct service callers must supply `credit_date` (a Python `date` for direct calls). The memo date, synthetic payment date and posted journal date all use that date. The requested date must resolve to an open period; closed, locked and missing periods reject the entire operation even when another period is open. There is no server-current-date fallback. New refunds use the separate payment-return workflow below.

Acceptance: [credit integrity tests](../apps/accounting/tests/test_credit_integrity.py) cover partial/full settlement, payment-plus-credit limits, invalid targets/accounts, repeated and concurrent credit/payment applications, rollback, first-line allocation, API authorization, retries and requested dates. Run in disposable Docker data with `docker compose -p ledgeros-credit-qa -f docker-compose.nginx-dev.yml run --rm -e DJANGO_SETTINGS_MODULE=config.settings.test web pytest apps/accounting/tests/test_credit_integrity.py`. First-line allocation remains the documented limitation; payment refunds are implemented below. Cash recognition is implemented under #42 below; unapplied credit and coordinated reversals remain separate work.

**[G13 · #41](https://github.com/timolingh/ledgeros_v2/issues/41) implemented — payment returns.** Approved policy: a refund returns an original applied payment and reopens document outstanding; cancellation of the sale/purchase is a separate credit. A customer refund debits the original AR line and credits the original funding account. A vendor refund received debits original funding and credits original AP. Card-funded vendor payments return to the original card liability. No network money transfer occurs, and no second CreditMemo or synthetic payment is created.

`POST /api/v1/refunds/` retains scope `credits` and event `refund.post_requested`. Required fields are `payment_application_id` (the original payment response's `application.id`), `refund_reference` (a stable business reference), `refund_date`, and positive whole-cent `amount`; `reason` is optional. Only applications on this client's documents are eligible. New credit-shaped requests fail with migration guidance; historical successful refund-alias requests replay their stored response unchanged and their credit records remain untouched. Use `/credits/` for credit memos.

The shared `refund_payment_application` service locks the persisted document, payment, application and settlement journals. It requires a posted, unreversed exact two-line original settlement, active same-entity original accounts and a non-credit payment. Partial/full refunds cannot exceed the original application less all prior refunds. Refunded funds never replenish the original payment's application availability. The explicit date must be on/after the original document and payment/settlement dates and in an open period. Original control accounts are preserved even if the counterparty's default mapping changes. A fully paid 100 document refunded 30 becomes `partially_paid` with 30 outstanding; refunding the remaining 70 makes it `posted` with 100 outstanding. Revenue/expense is unchanged. A separate credit may subsequently reduce reopened outstanding.

Refund records, journals, status and audit commit atomically. A reference is unique per entity/client (blank client for direct operator calls); same details replay the same refund even under a new request key, and changed details reject. API request-key replay remains unchanged. Records are read-only in Admin. A generic reversal does not restore refund availability or repair the subledger; reversed source/refund journals block further refunds and bill status reports `needs_review`. Bill reads expose `amount_refunded`, net `amount_paid`, and reopened outstanding. Bank balances include the refund GL line automatically; `link_bank_journal_line` links it for reconciliation without reposting. Backdated refunds can invalidate completed reconciliation evidence under #43.

| #41 requirement | Status | Implementation and verification |
|---|---|---|
| Customer/vendor journals, source linkage, limits, dates, atomic audit and retries | Implemented | [refund service](../apps/accounting/services/refunds.py), [refund tests](../apps/accounting/tests/test_refunds.py) |
| API migration, authorization and historical response replay | Implemented | [ingestion](../apps/accounting/services/api_ingestion.py), [refund tests](../apps/accounting/tests/test_refunds.py) |
| Document balances, bill reads and bank linkage | Implemented | [models](../apps/accounting/models/ar_ap.py), [bill selector](../apps/accounting/selectors/bill_status.py), [refund tests](../apps/accounting/tests/test_refunds.py) |
| Cash-basis refund recognition and allocation | Implemented | #42 below; refunds subtract original payment allocations on the refund journal date |
| Unapplied-credit refunds, alternate refund funding, coordinated reversals and historical repair | Out of scope | Separate workflows; no inferred backfill or automatic repair |

Container acceptance: `docker compose -p ledgeros-refund-qa -f docker-compose.nginx-dev.yml run --rm -e DJANGO_SETTINGS_MODULE=config.settings.test web pytest apps/accounting/tests/test_refunds.py`. Migration `0016_payment_refunds` adds refund records without changing historical applications or credits.

**AR-008, AP-007 — planned; G21 open.** The `voided` enum has no service-backed void workflow. A generic journal reversal does not void the associated invoice/bill, reopen its balance or remove applications. Desired acceptance: a coordinated, auditable correction/void workflow preserves original facts and synchronizes document, applications and GL. Until implemented, document/settlement exceptions require explicit operator investigation; there is no automatic repair operation.

<a id="banking"></a>
## Banking and reconciliation

**BANK-001/003/004/005/006/007 — service workflow implemented; entry UI deferred.** Each bank requires a dedicated, same-entity, debit-normal asset GL account. New shared mappings are rejected. Migration preserves and flags legacy shared mappings; balances are unavailable and bank operations blocked until accounting review resolves attribution. History-bearing mappings cannot be reassigned automatically. Deposit posts Dr bank / Cr offset; withdrawal posts Dr offset / Cr bank. Posting, transaction linkage and audit creation are atomic.

**[G15 · #43](https://github.com/timolingh/ledgeros_v2/issues/43) implemented — reconciliation to GL.** Current/as-of bank balance includes all posted and reversed-original lines on the dedicated GL account: opening entries, payments, manual journals and reversal entries. Drafts are excluded. `link_bank_journal_line` makes an existing exact GL line matchable without another journal; repeated linkage returns the same bank transaction. Migration links historical transactions only when attribution is unambiguous, preserving ambiguous rows for review.

Create a non-overlapping bank/date-range reconciliation with statement opening and ending balances. For the initial cutover, explicitly identify pre-start GL lines already cleared at opening; their sum must equal the opening balance. Later reconciliations carry cleared lines from the latest verified completed predecessor and require the same opening as its ending. Match every statement line one-to-one to an exact bank GL transaction. Statement dates must be within the range; book dates may be earlier outstanding items but cannot be later than the ending date. Bank/entity, signed amounts and full matched amounts must agree. Split, partial and automatic matches remain unsupported.

Completion requires opening plus statement activity to equal ending, all statement lines matched, and explicit confirmation of the complete set of outstanding GL line IDs. Ending plus signed outstanding items must equal GL book balance. Completion stores dated GL evidence, matches, outstanding items and balances in a snapshot, then audits; it creates no journal. Cleared balance remains the sum of this reconciliation's matched signed activity. Bank/account locks serialize reconciliation with posting and other bank operations.

Completed records retain their original status and evidence. Read-only API/Admin review detects changed evidence or backdated book activity; a reversal after the cutoff does not change that historical balance. Legacy completions without snapshots require review. `replace_bank_reconciliation` creates a linked open replacement with an operator reason; rematch the evidence and explicitly confirm outstanding items. Successful replacement atomically supersedes active match claims while retaining old matches and snapshots. Failure preserves the original claims. Later reconciliations require review when their predecessor evidence changes. No balancing plug, destructive reopening, or automatic historical division is performed.

CSV import, feeds, automatic matching, coordinated bank transfers, open-match editing and a human reconciliation workspace remain deferred. Admin and integration GETs expose records, current review reasons and completion evidence; mutations use the supported services. Evidence: [bank services](../apps/accounting/services/banking.py), [bank models](../apps/accounting/models/banking.py), [selector](../apps/accounting/selectors/banking.py), [GL integrity tests](../apps/accounting/tests/test_bank_gl_integrity.py), [bank service tests](../apps/accounting/tests/test_banking_services.py).

<a id="reports"></a>
## Reports and tax

### Definitions and available outputs

**REPORT-001–003/014–017, BASIS-002/003/006/008.** Ledger reporting includes posted and reversed original entries; drafts are excluded. Date ranges are inclusive. Money is signed according to account meaning, with revenue credits positive/debits negative, expense debits positive/credits negative; assets debit-positive, liabilities/equity credit-positive. Derived earnings do not require a closing journal.

| Output | Scope and source | Current surface and limitations |
|---|---|---|
| Account posted balance | All-time posted/reversed journal debits/credits interpreted by normal balance | Account API/Admin; no report basis override |
| Trial balance | Account debit/credit aggregates and normal balance, all-time or service as-of | Selectors include inactive-account history; no dedicated trial-balance route |
| Balance sheet | Accrual, cumulative journal balances through `as_of`; assets, liabilities, equity plus derived revenue minus expense through the same date | Report GET or saved view; `difference = assets - liabilities - equity` after earnings; includes inactive-account history |
| Accrual P&L | In-range revenue/expense journal lines, including contra activity and reversed originals | Report GET or saved view; net income = revenue minus expense |
| Cash P&L | Verified settlements, refunds, reversals and unambiguous direct cash journals on GL dates; explicit funding roles and exact source-line allocations | Report GET or saved view; `complete` and `review_items` expose unverifiable or ambiguous activity |
| Period summary | Posted/reversed entries and lines dated within the period, count/debits/credits/balance check plus period status | Period detail action; activity only, not cumulative ending balance |
| Tax summary | Active tax codes and current linked liability-account balances | Report GET; mapping summary rather than collected-tax calculation |

Balance sheet's synthetic `current_earnings` is labeled “Current period earnings” in output but is actually cumulative revenue minus expense through as-of, without a fiscal-year boundary. Its net income is included in equity; the absence of a closing entry is intentional. Balance sheet is accrual-only; cash-basis balance sheet is unsupported. P&L output labels selected basis. Saved-view validation rejects inappropriate balance-sheet dates/basis and invalid P&L date order; direct P&L generation also rejects missing or reversed date ranges. Period metadata identifies the report end/as-of period when one exists, not a transaction filter replacing the report dates.

### Cash recognition and drill-down

**BASIS-004/005/007/009 — implemented; [G14 · #42](https://github.com/timolingh/ledgeros_v2/issues/42).** Approved recognition is on the posted settlement journal's accounting date, not payment metadata, bank clearing, deposit or reconciliation. Cash P&L and account detail use one read-only recognition stream. Accrual reporting and the GL are unchanged; no conversion or adjusting journals are posted.

**Funding classification.** Account `cash_role` is `unclassified`, `none`, `cash`, `bank`, `undeposited` or `card`. Cash/bank/undeposited roles require assets; card requires a liability. A vendor payment funded by an explicitly classified card recognizes the purchase when applied; later payment of the card balance is a transfer, with no second expense. An arbitrary asset or liability is not presumed eligible. `none` explicitly excludes a noncash-funded application; `unclassified` flags it for review and excludes it from known totals. New exact reserved Cash/Undeposited Funds definitions receive their contract roles; new bank mappings classify previously unclassified ledger accounts as bank funding. Migration `0017_cash_recognition_roles` classifies exact reserved definitions, unambiguous dedicated bank mappings and known counterparty control accounts, with revenue/expense/equity marked nonfunding. Other historical assets and liabilities remain unclassified; card-like names alone are not evidence.

Operators can classify accounts through Admin, core account API or chart YAML, using the same audited save service. An unclassified historical account may receive its first explicit role. Once classified and used in posted/reversed history, its role cannot change through those surfaces. Initial classification can change recomputed historical cash reports; reports are not frozen snapshots. The sample chart explicitly marks card and control roles. No existing journals or applications are rewritten.

**Allocation and credits.** Allocate each settlement across all original document lines before selecting P&L accounts. Original line amounts/account identities must agree with the posted source journal identified by the immutable posting audit reference. Missing, ambiguous, draft, foreign or mismatched source/settlement evidence requires review. A 100 bill containing asset 80 and expense 20 recognizes expense 10 on a 50 payment, and expense 20 when fully paid. Source-journal signs are retained, including contra revenue/expense. Credits alone recognize no cash and do not redistribute previous or later payments away from the original line proportions; first-line credit posting remains the separate documented credit limitation.

**Exact cents.** Process source events through the report end date in journal date/ID order and source lines in line-ID order. Allocate whole-cent proportional shares capped by each line's remaining capacity; assign residual cents to the largest cumulative shortfall from its original proportion, breaking ties by source-line ID. Prior receipts never lose allocated cents to a later receipt. Full settlement exhausts original line amounts exactly. Refunds use the original application's allocated cents as their capacities and weights, with cumulative tracking for partial refunds. Full refunds exactly undo the original allocation, including its residual cents. Non-P&L shares consume their own capacity and never inflate P&L.

**Refunds and reversals.** Customer/vendor refunds subtract the original payment's P&L shares on the refund journal date. A settlement reversal subtracts its original recognition on the reversal date; a refund reversal restores its exact shares on that date. Earlier-period activity remains. Reversal dates before the original or inconsistent reversal evidence require review. Reversing only the source invoice/bill does not prove cash returned: keep the verified cash activity and flag affected reporting through that reversal date onward. Inconsistent refund/settlement combinations are flagged; reporting does not repair the subledger or release payment availability.

**Direct cash activity.** Include unclaimed posted/reversed journal P&L lines when all explicitly classified funding lines are on one side and all other lines are on the opposite side. This includes direct receipts, expenses, card activity and bank fees, with debit/credit signs. Transfers, including card repayment and undeposited-funds clearing, have no second P&L recognition. Application, refund, document and credit journals and their reversals are reserved to their domain workflow and cannot be counted again as direct cash. Mixed cash/noncash sources on the same side, unknown funding roles or cash/control movements without an application link require review rather than invented allocation.

**Incomplete output.** Cash report and drill-down responses include `complete` and `review_items` with reason codes and available application/journal/account identifiers. If `complete` is false, displayed totals are known subtotals, not a complete financial result. Unverifiable events are excluded; independently verified activity remains visible. Relevant settlement history through the end date is inspected because it controls cumulative allocation, even when a problematic earlier event falls before the requested start date. Direct journal review is scoped to the requested period. Detail includes signed `amount` and compatibility `allocated_amount`, recognition date, source-line and journal IDs, and applicable payment/application/refund IDs. The same review list appears in parent and detail. Draft journals never contribute, inactive-account history remains, and reads create no accounting or audit records.

| #42 requirement | Status | Implementation and verification |
|---|---|---|
| Funding roles, audited adoption and history protection | Implemented | [account saves](../apps/accounting/services/writes.py), [migration](../apps/accounting/migrations/0017_cash_recognition_roles.py), [cash tests](../apps/accounting/tests/test_cash_recognition.py) |
| Mixed lines, credits, exact cents, signed dated refunds/reversals | Implemented | [recognition selector](../apps/accounting/selectors/cash_recognition.py), [cash tests](../apps/accounting/tests/test_cash_recognition.py) |
| Direct cash, bank fees, transfers and duplicate exclusion | Implemented | Same selector and tests; bank services retain existing journals |
| Matching totals/detail and visible incomplete API output | Implemented | [report services](../apps/accounting/services/reporting.py), cash tests and existing reporting API/service suites |
| Ambiguous historical attribution and coordinated accounting repair | Deferred | Reports identify exceptions; no inferred historical allocation or repair writes |
| Cash-basis balance sheet and tax compliance conversion | Out of scope | Balance sheet remains accrual-only; tax scope remains below |

Container acceptance: `docker compose -p ledgeros-cash-qa -f docker-compose.nginx-dev.yml run --rm -e DJANGO_SETTINGS_MODULE=config.settings.test web pytest apps/accounting/tests/test_cash_recognition.py apps/accounting/tests/test_reporting_service.py apps/accounting/tests/test_reporting_api.py`.

**REPORT-010 — accrual detail implemented; [G06 · #35](https://github.com/timolingh/ledgeros_v2/issues/35) implemented.** Saved-view accrual P&L and balance-sheet drill-down return signed journal-line `amount` values whose sum is `total_amount`, matching the selected account in the parent report. Revenue/liability/equity credits are positive; expense/asset debits are positive. Contra entries subtract. A sale of 100 plus its reversal yields detail total 0. The positive source amount remains available as `unsigned_amount`, alongside `side`; consumers must not apply the debit/credit sign a second time to `amount`.

For a balance-sheet view, request `account_code=current_earnings` to obtain the synthetic earnings bridge. It includes cumulative revenue and expense journal lines through the same inclusive as-of date, with expense balances negated so each row's `amount` is its contribution to earnings. Revenue 100 and expense 40 produce contributions +100 and -40, total 60. Contra revenue reduces earnings and contra expense increases it. The result is marked `synthetic: true`; each row retains its real source account and journal identifiers. Zero and negative earnings are supported even when the zero synthetic line is omitted from the parent report. This preserves the existing cumulative earnings definition, without introducing a fiscal-year boundary or posting a closing entry.

P&L detail uses inclusive start/end dates; balance-sheet detail is cumulative through as-of. Responses include those dates. Posted and reversed originals are included, drafts and out-of-scope dates are excluded, and inactive accounts retain historical detail. Unknown/other-entity accounts, account types outside the selected report, unsupported report/basis, missing dates and reversed P&L date ranges raise validation errors (HTTP 400 through the saved-view endpoint). Detail reads do not mutate journals or audits. Cash P&L detail uses the shared #42 recognition stream, with signed `amount` and `allocated_amount` fields that reconcile to parent account totals and the same completeness flags.

Acceptance: [drill-down integrity tests](../apps/accounting/tests/test_report_drilldown_integrity.py) cover all five account types, contra lines, reversals and date scope, inactive history, cumulative signed earnings, zero/negative earnings, read-only behavior, and API validation/authentication. Run in disposable Docker data with `docker compose -p ledgeros-report-qa -f docker-compose.nginx-dev.yml run --rm -e DJANGO_SETTINGS_MODULE=config.settings.test web pytest apps/accounting/tests/test_report_drilldown_integrity.py apps/accounting/tests/test_reporting_service.py apps/accounting/tests/test_reporting_api.py`.

### Saved views and missing reports

**REPORT-008/009/011/012 — partial; G23 open.** A saved view has entity-unique name, report type, basis, dates, filters and display settings. Running it recomputes current data, not a frozen snapshot. Only type/basis/dates affect execution: filters, grouping, visible columns and sort settings are stored but ignored. Views are entity-shared, not creator-private permission scopes. Acceptance: implement a typed supported settings contract or reject unsupported settings and ensure saved output honors it.

**GL-007, AR-009, AP-008, REPORT-004–006 — planned; G22 open.** There is no AR/AP aging report or full account/date/status-filtered GL report. Journal listing and account drill-down do not meet those requirements. Desired aging reports list counterparty, document, due date, outstanding and aging buckets as-of, reconciling to AR/AP control balances with explicit adjustments. Desired GL/trial-balance reports expose date/account filtering and totals tied to posted lines. No dedicated trial-balance endpoint exists even though selectors do. CSV export is deferred under G25.

Evidence: [report services](../apps/accounting/services/reporting.py), [as-of selectors](../apps/accounting/selectors/reporting.py), [report model](../apps/accounting/models/reporting.py), [report service tests](../apps/accounting/tests/test_reporting_service.py), [report API tests](../apps/accounting/tests/test_reporting_api.py).

### Tax scope

**TAX-001 — available; TAX-002–006 — partial/planned; G24 open.** TaxCode stores code, name, fractional rate, jurisdiction `us` or `ca`, active flag and same-entity active liability account. A rate cannot be negative. This is a configurable liability-account mapping with US/California labels, not a tax-compliance engine. Invoice lines have no tax-code field and posting does not calculate sales tax, exemptions, use tax or tax liability.

Current tax summary repeats the linked account's current ledger balance for each active code; multiple codes sharing one account can repeat the same balance. There is no tax-collected attribution by code, jurisdiction or period. Desired acceptance: separately model taxable/exempt invoice-line treatment, journal tax liabilities and credit adjustments, then produce reconciled period/jurisdiction collected-tax reports; tax export/filing is absent. A manually posted tax liability can appear in the mapping summary without implying automatic tax calculation.

<a id="integration"></a>
## Integration contract

### Routes, scopes and input

All paths below are under `/api/v1/` with trailing slash. Integration submission paths are POST-only except bill GET. Methods and field names are contractual; there is no generic event-envelope endpoint. **API-001/004–008/011–013, APIAUTH-001–004/007/008/013/015 — available with the explicit gaps below.**

| Integration route | Required scope / allowed POST event | Payload and result |
|---|---|---|
| `customers/` | `customers` / `customer.upsert_requested` | Accounting code, name, optional status/default AR code; customer result; create 201 or update 200 |
| `customers/provision/` | Same authorization as customer upsert | Same payload but AR required; create 201, exact-match 200, conflict 400; stored request event is `customer.provision_requested` |
| `vendors/` | `vendors` / `vendor.upsert_requested` | Vendor equivalent using default AP; create/update result |
| `invoices/` | `invoices` / `invoice.post_requested` | Customer code, external invoice number, invoice/due dates, total, lines of account code/amount/optional description; document and journal result |
| `bills/` POST | `bills` / `bill.post_requested` | Vendor equivalent with bill/due dates, external bill number and optional supplier reference; bill and journal result |
| `bills/` GET | `bills`; no event-type check | Repeated external bill filters; current scoped settlement results as specified above |
| `payments/` | `payments` / `payment.post_requested` | Source type/reference, date, amount; bill-only funding/link options; payment, application and journal result |
| `credits/` | `credits` / `credit.post_requested` | Source type/reference, credit date, amount, optional reason; CreditMemo and journal result; [G11 · #39](https://github.com/timolingh/ledgeros_v2/issues/39)/[G12 · #40](https://github.com/timolingh/ledgeros_v2/issues/40) apply |
| `refunds/` | `credits` / `refund.post_requested` | Original `payment_application_id`, stable `refund_reference`, `refund_date`, positive `amount`, optional `reason`; returns payment funds and reopens outstanding |
| `bank-deposits/`, `bank-withdrawals/` | `banking` / `bank.deposit_requested`, `bank.withdrawal_requested` respectively | Bank account ID, date, amount, offset account code, optional memo; bank transaction and journal result |
| `bank-accounts/`, `bank-reconciliations/` GET list/detail | `banking`; no event-type check | Default-entity records, GL balances, completion evidence and current review reasons; not scoped to creating client |
| `sync-events/` | `sync_events` / `sync.event_received` | Source system, domain event type, external ID, source object type/ID, occurred-at datetime, arbitrary JSON payload; event result and optional journal |

The core session/Basic API exposes GET/POST/PATCH for accounts, periods, draft journals, saved reports and tax codes; generic PUT/DELETE are disabled. Explicit actions are `periods/{id}/change_status/`, `periods/{id}/summary/` GET, `journal-entries/{id}/post/`, `journal-entries/{id}/reverse/`, `reports/{id}/run/` POST and `reports/{id}/drilldown/` GET with `account_code`. Standard report GETs are `reports/balance_sheet/?as_of=YYYY-MM-DD`, `reports/profit_and_loss/?start_date=...&end_date=...&basis=accrual|cash`, and `reports/tax_summary/`. Entity and audit routes are read-only. Core resource detail routes follow DRF IDs. This is not a public arbitrary query interface.

### Authentication and configuration

API client YAML is loaded using `LEDGEROS_API_CLIENTS_CONFIG`; no configured path disables integration clients. A configured file must have exactly one `api_clients` key containing a nonempty list. Each entry requires `client_id`, boolean `enabled`, `secret_env`, and nonempty lists of known `scopes` and `allowed_event_types`. Identifiers are unique strings of 1–64 letters, digits, underscores, dots or hyphens. Secret references must name populated environment variables. Duplicate mapping keys/IDs/list values, unknown fields, unsupported vocabulary, wrong types and plaintext-secret fields are rejected without echoing YAML or secret values. Disabled clients are rejected. Legacy `api_key_env` is accepted only as a syntactically valid environment-variable name for transition; it never enables authentication and need not resolve. No credential is stored as a database secret or returned through client management.

Run `python manage.py validate_api_clients /path/to/api_clients.yml` inside the application container before enabling integrations, with the intended secret environment available. Omitting the argument selects `LEDGEROS_API_CLIENTS_CONFIG`. The command reports the client count, not secret values. Runtime requests also validate the registry; automatic startup loading/caching is not required. Supported scopes are `customers`, `vendors`, `invoices`, `bills`, `payments`, `banking`, `sync_events`, and `credits`; supported allowed events are those in the submission route table. Strict customer provisioning uses the customer-upsert permission.

HMAC headers are `X-LedgerOS-Client-Id`, `X-LedgerOS-Timestamp` (Unix seconds), `X-LedgerOS-Nonce` and `X-LedgerOS-Signature` (hex HMAC-SHA256). Timestamp skew is at most 300 seconds. Canonical signature input is the six fields below separated by newline:

```text
client_id
UPPERCASE_HTTP_METHOD
request_path_without_query_string
timestamp_header
nonce_header
SHA256_HEX(canonical_body)
```

For JSON, canonical body sorts object keys and uses compact separators with UTF-8 encoding. A request with no body hashes empty bytes, not `{}`. Path includes the trailing slash. Query parameters are not signed by the current implementation. Scope/event authorization remains required after successful authentication.

**APIAUTH-005, NFR-SEC-008 — available; G02 (#31) implemented.** All integration accounting reads and submissions require HMAC. An API key alone never authenticates a request. When both are supplied, only HMAC is evaluated; a key cannot downgrade signature checking. Human Django login and the public health route remain separate. Authenticated clients must still satisfy scope and event restrictions before submission validation.

**APIAUTH-014 — available; G04 (#33) implemented.** Registry validation enforces the typed, known configuration contract above. Quoted `"false"` is rejected rather than enabling a client. The validation command supplies the explicit pre-use check; unreadable/malformed YAML errors never reproduce source lines.

**APIAUTH-009/011 — planned; G30 open.** Each client has one HMAC secret reference; simultaneous active/next secrets, timed rotation and Integration Console/request observability are absent. Acceptance: bounded dual-secret validity and non-secret status/failure visibility without exposing credential values. Changing one environment reference is possible but not seamless overlapping rotation.

### Idempotency, events and retries

**API-002/003, APIAUTH-006 — partial.** POST needs `Idempotency-Key` or a nonempty `idempotency_key` in the raw request payload; the header takes precedence. The payload fallback is read by the view even though ingestion serializers do not declare that field. Idempotency identity is entity/client/event type/key. Hashes are based on validated payloads, including resolved account metadata/objects rather than exclusively raw request JSON. Same identity and matching validated hash returns the original stored status/payload; different hash is rejected. Some live party/account validation precedes replay; strict customer provisioning intentionally rechecks current data. Replay is not an unconditional bypass of current validation.

**[G03 · #32](https://github.com/timolingh/ledgeros_v2/issues/32) implemented — nonce protection.** Every HMAC request with a valid signature and timestamp reserves its client/nonce pair before authorization or business processing, including reads. Reservations commit independently for 15 minutes and survive permission denials, validation failures, accounting rollback and server errors. Nonces are nonempty, at most 255 characters, and client-scoped. Invalid signatures/timestamps do not reserve them. Concurrent reuse has one winner. Reuse is rejected even for identical idempotent retries; a fresh nonce with the same operation key and unchanged payload returns the original result without another success audit or posting. Unavailable reservation storage or an enclosing transaction rejects authentication rather than proceeding without protection.

`purge_api_nonces` deletes only expired reservations; successful request history and accounting records remain. Expired reservations can be replaced atomically without waiting for cleanup. Existing five-minute timestamp tolerance remains, so deleting a 15-minute reservation cannot make its old signed request valid again. Integrations should always generate fresh nonces, including after expiry. Request authentication must run outside accounting transactions; trusted direct service callers do not constitute HMAC requests.

Acceptance: [nonce regression tests](../apps/accounting/tests/test_nonce_protection.py) cover reads, denied/failed writes, fresh-nonce replay, concurrent requests, expiry, failure to reserve and migration preservation. Run in disposable Docker data with `docker compose -p ledgeros-nonce-qa -f docker-compose.nginx-dev.yml run --rm -e DJANGO_SETTINGS_MODULE=config.settings.test web pytest apps/accounting/tests/test_nonce_protection.py`.

**API-SYNC-001 — available.** Sync payload may carry `accounting_entries`: a nonempty list of account code, `direction` debit/credit, amount and optional line description. These post one balanced journal on `occurred_at.date()` using active accounts and an open period. Event and response both report `processed` when posting occurs, otherwise `received`. An empty/non-list entries value does not cause posting. Generic payload storage does not transfer ownership of downstream business semantics into LedgerOS.

**[G05 · #34](https://github.com/timolingh/ledgeros_v2/issues/34) implemented — source-event uniqueness (API-003, NFR-REL-001).** Source identity remains globally unique within entity/source system/domain event/external ID. The first successful submission owns that identity through a separate client field; another client is rejected even with identical data. Identical content from the owner returns the original response and HTTP status across operation keys, including concurrent retries, without another journal or success audit. New retry keys are saved as references to that result and cannot subsequently be reused for different content. Operation-key uniqueness is client-scoped in request history; the former source-level operation-key constraint is removed. Conflicting content fails atomically. Informational events cannot later acquire accounting entries under the same source identity. Original results remain replayable after account or period changes because replay does not post again; stored journal status describes the original result, not later reversals.

Migration `0014_sync_event_identity` infers ownership and result links only from consistent successful request history. It corrects the legacy response's stale event status for unambiguous records, preserves historical request responses, and never changes journals or audit history. Missing, conflicting or multiple-result evidence leaves the event marked `requires_review`; replay and historical payment linking are blocked pending operator review. Automatic ledger repair, client ownership transfer, and an administrative review-resolution write path are out of scope for this change.

Acceptance mapping: [source-event regression tests](../apps/accounting/tests/test_sync_event_identity.py) verify shared identity/ownership, concurrent retries, exact results/status, balances, audit counts, atomic conflicts/failures and conservative migration. The service is `submit_sync_event`; the model/migration enforce identity and preserve the result. Run with disposable Docker data: `docker compose -p ledgeros-sync-qa -f docker-compose.nginx-dev.yml run --rm -e DJANGO_SETTINGS_MODULE=config.settings.test web pytest apps/accounting/tests/test_sync_event_identity.py`.

On schema/mapping/period failure, expected accounting services raise validation errors and roll back their transactional changes. Views return DRF field/message errors, normally 400; not every database/config exception is translated into a stable structured error code. Authentication/permission failures use DRF's configured responses; no custom universal 401 contract is promised. On uncertain network delivery, retain the same operation key and unchanged payload, sign with a fresh nonce and retry; never generate a new key simply to evade a conflict. On changed-payload conflict, investigate the original operation before submitting a separately identified correction.

Evidence: [routes](../apps/accounting/api/urls.py), [views](../apps/accounting/api/views.py), [authentication](../apps/accounting/api/authentication.py), [ingestion](../apps/accounting/services/api_ingestion.py), [API ingestion tests](../apps/accounting/tests/test_api_ingestion.py).

<a id="audit"></a>
## Audit and recovery

**AUDIT-001–004, CONFIG-006, APIAUTH-010, NFR-SEC-005 — available for supported application paths; G17 (#45) implemented.** Material changes create domain audit rows with action, record identity, timestamp, source, and human actor or authenticated client context. Account and period creation/metadata edits, journal workflows, chart imports, banking, saved reports/tax mappings, document/settlement/credit workflows, customer/vendor upserts and successful submissions are covered. Relevant changed fields use before/after snapshots; creation has no prior snapshot. Django Admin user/group access configuration changes are audited without passwords. Audit reads expose the `user` ID and client identity in metadata. All operators can read the global audit history; no entity-isolation schema was added.

A change and its success audit commit together; failure to save the audit rolls back the change. Idempotent response replay does not emit another accounting-success event. Failed login/authentication, scope/permission denials and rejected accounting writes at API/Admin boundaries are recorded after view transactions unwind, so accounting rollback does not erase the rejection. Events include stable reason codes and route/method/status context, never raw request bodies, credentials, signatures, authorization headers or unrestricted exception dumps. Unverified client/user identifiers are marked as claimed. Failure logging is best effort: persistence failure emits a safe operational error and never permits the rejected action. Ordinary successful reads produce no audit rows.

Direct database/ORM changes and out-of-band YAML/host edits are not intercepted. Trusted service/management callers supply their actor/source; external rejection capture is provided at the API/Admin boundary. The audit log is not a rejected-event retry queue or a record of every internal Python exception. Review events alongside linked records and retained source evidence.

Normal AuditLog model instance edits/deletes are rejected, Admin disallows additions/changes/deletes, and API is read-only. There is no database-level tamper-proof log, retention policy, or protection against privileged raw SQL/queryset bypass.

**API-009, NFR-REL-003 — planned; G27 open.** Success records retain request payload/hash and original response/result IDs. Failed submissions roll back their request record; there is no durable rejected-event queue, public event-status lookup or idempotency lookup endpoint. Sync `failed`/`last_error` fields are not an implemented retry processor. Acceptance: non-secret durable failure evidence and client-scoped status lookup, preserving accounting atomicity. Request payloads can contain arbitrary sync data; clients must not submit credentials or sensitive business data merely to use the storage boundary.

Recovery is explicit: invalid draft inputs can be corrected and retried; rejected accounting writes must be fixed at their source; valid posted GL corrections use reversal/new entry. Bill settlement GET can flag linked reversals as needs_review but does not repair them. Unlinked legacy applications cannot infer journal reversal status. There is no supported blanket repost, delete-history, force-status, automatic allocation of arbitrary journals, failed-event reprocessor or locked-period reopening operation.

Evidence: [audit model](../apps/accounting/models/audit.py), [audit service](../apps/accounting/services/audit.py), [login hook](../apps/accounting/signals.py), [auth-audit tests](../apps/accounting/tests/test_auth_audit.py).

<a id="quality"></a>
## Deployment and quality

**NFR-DEP-001–014, CONFIG-001–003, NFR-REL-002/004, NFR-SEC-003/004/007 — container capability with production gaps; G31 open.** PostgreSQL is the supported database; versioned Django migrations are present. Compose provides PostgreSQL 16 with persistent named storage and a web container. No Windows-only or cloud-provider-specific runtime is required; access is browser/HTTP based. This does not establish tested browser/OS compatibility or hosted-service availability.

The root Dockerfile/Compose remain development configurations with local settings and database port publication. `.env.example` contains development defaults; the root Dockerfile's `COPY .` can include local secrets/data. They are not the production entry point. The separate [Ubuntu deployment package](../deploy/ubuntu/README.md) supplies a root-run, non-clobbering installer, production Gunicorn image and Dockerfile-specific context exclusions, an HTTP gateway for static files and Gunicorn, private PostgreSQL networking, a fixed loopback publication, exact host/secure-cookie settings, preflight, logical backup/recovery scripts and systemd boot/timer templates. Separately managed host Caddy serves private HTTPS and uses a delegated Google Cloud DNS validation zone for ACME DNS-01 issuance and renewal. The package supplies the LedgerOS site fragment. Installation generates independent secrets, keeps runtime files outside the checkout, preserves existing files/secrets/data on rerun and starts no services. Site administrators supply Docker Engine 28 or newer, shared Caddy with its own DNS credential and persistent certificate storage, private-network access controls, internal DNS, reviewed image references and encrypted off-host backup/monitoring. Existing configuration updates are explicitly reviewed rather than silently overwritten. The minimal database profile uses the PostgreSQL initialization superuser; separated runtime/migration privileges require additional provisioning.

Production serving, static delivery and database backup/restore can now be exercised from packaged files rather than hand-assembled documentation examples. Installer and failure-path tests provide package-level evidence. Previous Nginx TLS smoke and restore results apply to the earlier package. Shared Caddy issuance and target Ubuntu acceptance require site validation. Actual host boot, real certificate trust/renewal, network denial across restarts, role/credential policy, monitored off-host encrypted backups and site RPO/RTO acceptance remain required. The Caddy site uses the Google Cloud DNS module for ACME automation. Monitoring and the shared Caddy service are administered on the site. Public health still checks only database connectivity, not migrations, book integrity or backup readiness. G31 remains partial until target-site acceptance is demonstrated.

| Deployment requirement | Current package status | Evidence or remaining acceptance |
|---|---|---|
| Reproducible installation with preserved secrets/data | Implemented | `deploy/ubuntu/setup.py`; temporary-install, repeat-run, invalid-input and symlink tests |
| Production serving and static delivery | Implemented with site acceptance pending | Local HTTPS smoke test through Caddy verified health, login and CSS with a test certificate. Verify through target-site Caddy and its issued certificate |
| Backup and restoration | Implemented with recovery acceptance pending | Backup failure/checksum tests and isolated PostgreSQL restore/fingerprint comparison; encrypted off-host recovery and RPO/RTO remain site work |
| Ubuntu boot, scheduled backups and private access | Packaged; host acceptance pending | LedgerOS systemd units plus separately administered host and network policy; verify actual units, access denial and reboot recovery |
| Automatic TLS and monitoring | Caddy DNS-01 configuration; site acceptance pending | Verify TXT issuance and renewal with the shared proxy; configure renewal alerts, independent monitoring and backup-transfer receipts |

**NFR-PERF-001–004, OQ-013 — evidence limits; G33 documentation applied.** There are no agreed numeric latency/throughput SLOs, maximum supported data volume, or browser support matrix. Report code includes per-account/per-application loops and number generation scans current documents; no claim of safe concurrent numbering or bounded report latency follows from functional tests. Performance/load/concurrency, browser, restart, restore and live integration acceptance remain unverified. Optional roadmap ideas have no approved implementation/date commitments.

The preserved validation entry point is [scripts/check.sh](../scripts/check.sh), which runs containerized Django system check, migration drift check and pytest. For accounting behavior changes, validation must assert journal lines, balance/subledger/report effects, audit and rollback/permission failures. Existing tests cover supported ledger, AR/AP, banking, reporting and ingestion scenarios; that is not evidence of complete requirements coverage. Focused checks that assert a reproduced defect are evidence of that defect, not accounting acceptance. Deployment, browser, load, concurrency and restore acceptance require separate evidence before those guarantees can be claimed.

Evidence: [Dockerfile](../Dockerfile), [Compose](../docker-compose.yml), [dependencies](../pyproject.toml), [production settings](../config/settings/production.py). Historical run results and documentation validation are retained with the [review evidence](../archived_docs/reviews/2026-11-25/gap-review.md), outside the product requirements.

<a id="scope"></a>
## Deferred and excluded capabilities

**ENTITY-001–006, API-010, APIAUTH-012, REPORT-018, NFR-DEP-003/009.** Multi-entity selection/isolation, consolidation, intercompany accounting, multi-currency, OAuth client credentials, outbound webhooks, managed hosting, native clients and controlled SQL analytics are deferred possible extensions. They are not available functionality or committed delivery work. Any native client would be optional; direct unrestricted production SQL is not a reporting product interface.

Additional optional capabilities are attachments, recurring documents, accounting approvals and automated bank feeds/matching. CSV execution and dedicated bookkeeping UI are deferred under their scope decisions above. Tax filing, payment processing, payroll, inventory operations, CRM, ERP-wide operations and industry-specific business workflows are out of scope for this accounting backend. Their absence must not be reclassified as a defect in current accounting calculations.
