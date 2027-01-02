# LedgerOS User Manual

For bookkeepers with formal accounting training  
Edition 30 November 2026

LedgerOS maintains a single set of books per deployment. Use this manual to configure accounting reference data, prepare and post journals, review transactions submitted by connected software, reconcile records, and close accounting periods. It assumes knowledge of double-entry bookkeeping, control accounts, accruals, and reconciliation.

The current human interface is Django Admin. It supports setup and journal work, but it does not provide invoice, bill, payment, or reconciliation entry screens. Those activities require connected software or a technical operator using the supported application services. Instructions below identify who performs each part. A connected application's button names and navigation depend on that application.

LedgerOS records payments; it does not execute bank transfers, charge cards, or send money. Use one agreed currency for the deployment. There is no currency field, conversion, or supported company-switching workflow.

## Contents

1. [Access and navigation](#access-and-navigation)
2. [Operating controls](#operating-controls)
3. [Set up the books](#set-up-the-books)
4. [Prepare and post journals](#prepare-and-post-journals)
5. [Correct a journal](#correct-a-journal)
6. [Process customer invoices and supplier bills](#process-customer-invoices-and-supplier-bills)
7. [Record and review payments](#record-and-review-payments)
8. [Handle credits and refunds](#handle-credits-and-refunds)
9. [Record bank activity](#record-bank-activity)
10. [Reconcile bank records](#reconcile-bank-records)
11. [Run and review reports](#run-and-review-reports)
12. [Review tax mappings](#review-tax-mappings)
13. [Close and reopen periods](#close-and-reopen-periods)
14. [Investigate errors and retain evidence](#investigate-errors-and-retain-evidence)
15. [Worked bookkeeping example](#worked-bookkeeping-example)

## Find the right workflow

| Task | Where to work | What to verify afterward |
|---|---|---|
| Enter a manual adjustment | Admin journal editor and Post action | Posted journal, date, lines, audit event |
| Correct a posted manual journal | Admin Reverse action for server-today date; operator API for another date | Linked reversal, original status, net accounting effect |
| Post an invoice or bill | Connected software or technical operator | Document and journal totals, references, outstanding |
| Record receipt or supplier payment | Connected software or technical operator | Funding, application, journal, remaining balance |
| Issue a credit or record a refund | Accountant review, then supported operator path where appropriate | Allocation, actual posting date, document and cash effects |
| Reconcile bank activity | Bookkeeper workpapers plus technical service workflow | Independent bank-to-GL agreement and operational matches |
| Obtain period reports | Authenticated report GET paths or connected software | Dates, basis, signed totals, supporting schedules |
| Close the period | Admin period action after workpaper review | Intended period closed and audit event retained |

If connected software lacks a required workflow, give the technical operator the inputs and completion checks in the relevant section. A missing screen requires a handoff; it is not a reason to substitute an unrelated journal or banking submission.

## Access and navigation

Obtain the deployment URL and your individual staff login from the administrator. Open `/admin/` at that URL and sign in. Accounting access requires an active staff login in the Accounting Operator group, or an active superuser. Operators share the supported accounting workflows; record-state restrictions still apply. Ask the administrator to resolve missing access; do not borrow another person's login.

The Accounting area contains these record lists when permission allows:

| Record | Work available in Admin |
|---|---|
| Accounts | Add and maintain reference data; inspect all-time posted balances |
| Accounting periods | Add periods; use explicit open, close, and lock actions |
| Journal entries | Add/edit drafts; post drafts; reverse normal posted entries |
| Bank accounts | Maintain bank identity and linked ledger account |
| Bank transactions, statement lines, reconciliations, matches | Inspect only |
| Report views | Save report definitions; execution requires the API or connected software |
| Tax codes | Maintain liability mappings |
| Audit logs, sync event records | Inspect only |

Customers, vendors, invoices, bills, payments, and credits are not registered in Admin. Their absence is an interface limitation, not proof that no such records exist.

In a record list, use the displayed search and filters, then open a record to review details. Journal search uses description; filters include status, source, and date. Account search uses code or name. For list actions, select the intended row, choose the named action, and select **Go**. Use one record at a time for posting, reversal, and period status changes so that the outcome is easy to verify.

## Operating controls

Apply these controls alongside your organization's approval and retention policies. LedgerOS has no product-specific approval queue or separation of bookkeeping roles.

- Verify the deployment, accounting date, account mapping, amount, and source reference before posting. A successful validation response does not establish correct accounting treatment.
- Keep source documents and approvals in your organization's controlled records repository. There is no documented source-document attachment workflow in LedgerOS.
- Use positive amounts and explicit debit/credit sides for journal lines. Dates in API requests use `YYYY-MM-DD`; API money values use decimal strings such as `"125.00"`.
- Correct posted facts through an investigated correction. Never force status fields, alter database records, or delete history to make balances agree.
- Review old drafts again before posting. Posting does not currently recheck every account and line condition after draft creation.
- Account type and normal balance are protected after posting. Deactivation blocks new postings while retaining historical report balances; obtain approval before changing account availability.
- Preserve the business operation's identity on retries. An uncertain response is not authorization to submit a replacement transaction with a new identity.

Human core API and accounting Admin access use the same Accounting Operator rule. Ask the administrator to resolve access problems. Entity metadata and audit reads are global, and entity fields do not provide supported multi-company isolation.

## Set up the books

Before activity begins, agree the chart, control accounts, period calendar, single currency, cutover date, opening balances, and responsibility for connected software. Have the technical administrator confirm deployment readiness and backup arrangements. A healthy database endpoint alone does not confirm backup or accounting integrity.

### Create an account

**Prerequisite:** An approved, unused account code and its accounting classification.

1. Open **Accounts** and select **Add**.
2. Enter account code, name, type, normal balance, and active flag.
3. Use debit normal balance for assets and expenses; credit for liabilities, equity, and revenue.
4. Save and reopen the account. Verify code, classification, and activity flag.

**Completion check:** The account appears once under the intended code with the approved attributes. Its **Posted balance** is all-time, not an as-of balance. LedgerOS has no parent-account hierarchy or separate nonposting/control-account flag.

Technical support can import a YAML chart using `import_coa`. The import immediately creates or updates matching codes, leaves omitted accounts in place, and has no preview. Review the proposed file and existing accounts before authorizing it. There is no general CSV or opening-balance importer.

### Create an accounting period

**Prerequisite:** An agreed calendar and no overlapping period for the dates.

1. Open **Accounting periods** and select **Add**.
2. Enter a descriptive name and inclusive start and end dates.
3. Save, then verify the dates and status `open` in the list.
4. Confirm periods cover all intended opening and operating journal dates.

Period edits must retain all assigned posted and reversed journals within the date range. Locked periods cannot be edited. Obtain approval for calendar changes and review affected drafts, which are validated again when posted.

### Map counterparties and bank accounts

Ask the connected application operator to create customer/vendor accounting codes before submitting their documents. Supply the exact name, active status, and default AR asset or AP liability account. LedgerOS does not fully enforce those semantic account roles or inactive-counterparty restrictions. Verify mappings yourself. Customer provisioning can reject an existing-name/status/AR mismatch; investigate the conflict before anyone switches to an updating operation.

For each bank account, open **Bank accounts**, select **Add**, enter name, bank name, account number, linked ledger account, and status, and save. The ledger account must be an active debit-normal asset in the same books. Reopen the record and verify the mapping against the bank statement. Avoid linking multiple bank records to one ledger account unless the accounting design explicitly requires it; uniqueness is not enforced.

API payments default to reserved `1000 Cash`, an asset/debit account with that expected name. Reserved `1010 Undeposited Funds` exists for explicit clearing use; payments do not automatically pass through it. Verify reserved accounts with technical support before integrating payments. Customer payment API requests cannot select a different funding account; bill payments can.

### Enter opening balances

Prepare a supported opening trial balance and an approved cutover journal using the journal procedure below. Use a date covered by an open period and retain the source balance schedule. Independently reconcile the resulting balances to the schedule.

Opening AR/AP journals alone do not create open invoices, bills, or payment applications. Before loading both documents and control-account balances, agree a cutover plan with the accountant and integration operator to prevent double counting. There is no automatic opening-balance or subledger migration workflow.

## Prepare and post journals

**Prerequisites:** Supported accounting treatment, source evidence, active accounts, at least two lines, and an existing period for the date. Posting requires that period to be open. A draft must already balance; it is not an incomplete scratchpad.

### Save a draft

1. Open **Journal entries** and select **Add**.
2. Enter date and a description containing the business purpose and source reference. Use an appropriate source label, ordinarily `manual` for manual work.
3. Add the journal lines using the inline add-row control. Select account, debit or credit side, positive amount to two decimals, and a useful line description.
4. Calculate debit and credit totals independently. They must be equal and nonzero.
5. Save. Reopen the entry and verify its ID, date, resolved period, description, and every line. Period assignment follows the date; selecting a different period is not a posting override.

**Completion check:** Status is `draft`, the correct lines are saved, and no ledger balance has changed. To correct a draft, edit it and save again, then recheck the full entry.

### Post the draft

1. Recheck the source evidence, date, accounts and activity flags, line amounts, and equal totals. Resolve any changed account mapping before proceeding.
2. Confirm the date's period is `open`.
3. Return to the journal list and select only the intended draft.
4. Choose **Post selected draft journal entries** and select **Go**.
5. Reopen the entry and verify `posted`, its period, and posting timestamp. Inspect the related domain audit record and relevant balances.

**Completion check:** The posted entry and its audit evidence agree with the approved journal. Posted entries become read-only through the supported interfaces.

If posting fails, inspect the saved entry before retrying. Posting an existing draft normally leaves it unposted on failure; a create-and-post integration operation rolls back its newly created entry on failure. Do not assume a browser error proves nothing happened.

## Correct a journal

Use this procedure for a normal manual GL entry. If the entry came from an invoice, bill, payment, credit, bank transaction, or sync event, first investigate its related records with technical support. A GL reversal does not automatically repair those operational records.

**Prerequisites:** Original status `posted`, no previous reversal, approved correction, and an open period for the reversal date. A reversal entry cannot itself be reversed.

1. Open the original and record its ID, date, lines, source, and reason for correction.
2. Decide the appropriate reversal date. The Admin action uses the server's current date without a date prompt. Verify that date with support if timing matters. For another approved date, ask an authorized operator to use the explicit API reversal date.
3. For an Admin reversal dated today, select the original in the journal list, choose **Reverse selected posted journal entries**, and select **Go**.
4. Verify the original is `reversed` and a new `posted` entry exists with opposite sides, the intended date, and a **Reversal of** link to the original.
5. Where replacement accounting is needed, prepare and post a new normal journal with the original and reversal IDs in its description. Retain the correction approval.

**Completion check:** Both entries remain in history; the net balance changes on the reversal date. A rejected reversal leaves the original posted and creates no reversal. Investigate before repeating it.

The `reversed` status does not exclude the original from reports. For a 100 revenue journal in January reversed in February, January retains the 100 revenue; February carries the offset. Cumulative revenue after both entries is zero.

## Process customer invoices and supplier bills

**Performed through:** Connected software; technical support if no suitable interface exists. There is no Admin document editor or API draft-document endpoint. API submissions create and post the document together.

**Prerequisites:** Approved source document; existing customer/vendor code and correct AR/AP mapping; active line accounts; open document-date period.

1. Verify counterparty code, name, and control account. Do not rely only on a display name.
2. Prepare the document date, due date, external reference, header total, and account-coded lines. Due date must be on or after document date; header total must equal the line sum.
3. For bills, record the supplier's invoice number separately from the connected application's external bill reference. Check for duplicate supplier invoices against your source register; that supplier field is optional and not unique.
4. Submit once through the connected application's supported integration. It must retain the operation key and response.
5. Capture the internal document ID/number, external reference, resulting journal ID, date, and posted status. Review the journal accounts and total against the source.

| Posting | Debit | Credit |
|---|---|---|
| Customer invoice | Customer default AR | Invoice line accounts, normally revenue |
| Supplier bill | Bill line accounts, expense or asset as appropriate | Vendor default AP |

**Completion check:** One posted document and its accounting journal represent the source transaction. With no settlements or credits, outstanding equals the approved document total.

Internal numbers generated by the API use `API-INV-` or `API-BILL-`; they differ from external references. External identity also includes the submitting client. Keep all identities when asking support to trace a transaction. Do not recreate a document under another client merely because a reference lookup returned nothing.

API and shared posting services require the document total to equal its positive line amounts and reject invalid dates or account mappings. Always compare the posted journal with the header and source total, especially for historical records. Escalate any mismatch rather than compensating with a payment or credit.

## Record and review payments

**Performed through:** Connected software or an authorized technical operator. Complete the actual receipt or disbursement in the external banking/payment process; LedgerOS records its accounting effect.

1. Identify the posted invoice or bill using its client-owned external reference. Confirm total, prior settlements, credits, and current outstanding.
2. Verify payment date, positive amount, source evidence, and funding account. API payment amount must not exceed outstanding; unapplied excess is unsupported.
3. For customer payments, confirm that `1000 Cash` is the intended funding account. For bills, specify an approved active asset or liability funding account where needed; it must differ from the vendor AP account.
4. Submit the payment once. The API records payment and application together, posts the settlement journal, and updates document status.
5. Capture payment, application, and journal IDs. Verify journal date, funding, applied amount, resulting outstanding, and document status.

| Settlement | Debit | Credit |
|---|---|---|
| Customer receipt | Funding account | Customer default AR |
| Supplier payment | Vendor default AP | Funding account |

**Completion check:** Partial settlement leaves the correct outstanding balance; full settlement gives zero outstanding and `paid`. There is no separate payment lifecycle status. Review document settlement as well as the existence of a Payment record.

A 100 bill paid by credit card records Dr AP 100 / Cr card liability 100 and leaves Cash unchanged. LedgerOS does not charge the card.

Shared services require an eligible posted or partially paid target and a payment matching its document, source type, and entity. Each application must fit both the document outstanding balance and the payment’s unused funds. Partial applications are supported: a payment of 60 can be applied as 20 plus 40, but cannot be applied twice for 60. Concurrent payment applications enforce the same limits. New applications retain their settlement journal link. Historical records are not repaired automatically, and reversing a journal does not release payment funds or repair the document balance; investigate those cases with technical support.

For bills, the connected client can request current settlement status for its external references. Review total, amount paid, amount credited, outstanding, and derived payment status. Outstanding equals header total less all applications. `needs_review` can indicate a negative balance or reversed/nonposted linked settlement journal. Older unlinked applications need separate investigation. A missing result may mean wrong client/reference; it does not prove the bill was never posted. This lookup is not an as-of aging report.

| Document or derived status | Meaning for review |
|---|---|
| `draft` / `not_posted` | Not evidence of a posted receivable or payable |
| `posted` | Document has posted; inspect applications and outstanding separately |
| `unpaid` | Derived bill status with no applied payment or credit; confirm balance |
| `partially_paid` | Applications leave a positive amount outstanding; distinguish cash from credits |
| `paid` | Applications reduce outstanding to zero; this can include full credits |
| `voided` | Stored state exists, but no supported void workflow is provided; investigate its history |
| `needs_review` | Derived bill status identifying a settlement exception; resolve before relying on it |

Document status and the bill lookup's derived payment status are separate fields. Reconcile amounts even when the labels appear consistent.

### Previously posted bill settlements

Before recording a payment for a historical bill, determine whether its settlement journal already exists. A supported linking path can use an eligible existing sync event to attach the original client-owned settlement journal without another posting. Technical support must verify the event, exact AP/funding/amount, ownership, journal status, and unused linkage. The linked payment uses the original journal date, not a newly requested payment date. Arbitrary manual journal IDs are not accepted. If linking fails, reconcile the facts before authorizing any replacement posting.

## Handle credits and refunds

Use connected software or technical support, with explicit accountant review of the following limitations before submission.

1. Confirm the original document is posted or partially paid and approve a positive credit no greater than its current outstanding. Services enforce these limits under lock. An excess credit is rejected in full; it is not reduced or stored as unapplied credit. Fully paid, draft and voided documents cannot receive credits through this workflow.
2. Inspect the first source line's account. A customer credit debits that account and credits AR; a vendor credit debits AP and credits that first bill line account. No proportional or selected-line allocation is available.
3. Confirm that this allocation is appropriate. For mixed accounts or an unsuitable first line, stop and obtain an approved correction plan.
4. Supply the intended `credit_date`. The memo, synthetic payment and journal use this date, which must be in an open period. Historical dates are supported when their period is open. Closed, locked or missing periods reject the entire credit. Technical operators calling credit services directly must also pass an explicit date.
5. After submission, verify CreditMemo and journal IDs, requested date, accounts, linked application, and outstanding. Partial settlement is labeled `partially_paid`; full settlement is labeled `paid`, with no distinct credited status.

**Completion check:** The credit reduces both the correct control balance and document outstanding by the approved amount, with no unintended cash effect or negative outstanding.

To record a return of payment funds, use `/refunds/` with the original payment response's `application.id` as `payment_application_id`, a stable `refund_reference`, explicit `refund_date`, positive `amount`, and optional `reason`. Arrange the actual transfer externally: this records the accounting only. Customer refunds debit original AR and credit original funding; vendor refunds received debit original funding and credit original AP. A card-funded vendor payment returns to that card liability. Another funding account cannot be selected.

Partial and full refunds are limited to the original application minus prior refunds. Synthetic credit payments, unlinked historical settlements and reversed settlement/refund journals are ineligible. Dates must be on/after the original document and payment/settlement dates, in an open period. A paid 100 document refunded 30 has 30 outstanding again; returning all 100 restores 100 outstanding. If the sale/purchase also decreases, record a separate credit against that reopened balance. Refunds do not change revenue/expense themselves.

Keep the same refund reference and details on retries, including when changing request keys. Use a fresh request nonce. Changed details under the same reference are rejected. Old successful `/refunds/` credit requests replay their original response; new requests in that old shape fail and must migrate. Historical credits are not reclassified as refunds.

Verify the refund ID, linked original application, journal, date, funding/control accounts and reopened outstanding. Refund records are read-only in Admin. Bill reads show refunded amounts and net paid amounts. Bank balances include the GL movement; link the existing refund bank line for statement matching without posting another withdrawal/deposit. Review any completed reconciliation affected by a backdated refund. Cash-basis reports subtract the original payment allocation on the refund date and restore it if the refund journal is reversed later.

There is no supported coordinated document void workflow. Reversing a document or settlement journal does not void the document, restore outstanding, or remove applications. Escalate these corrections as linked-record investigations.

## Record bank activity

**Performed through:** Connected software or technical support using deposit/withdrawal submissions. Admin bank transaction records are read-only.

1. Confirm bank account, date, positive amount, offset account, memo, and source evidence.
2. Check whether a payment, journal, or sync event already recorded the same economic movement. Deposits and withdrawals post new journals; do not create one solely to make an existing payment appear in bank records.
3. Submit the approved movement once and capture bank transaction and journal IDs.
4. Inspect **Bank transactions** in Admin. Verify the bank, date, type, amount, and linked journal.

| Movement | Debit | Credit |
|---|---|---|
| Deposit | Bank ledger account | Offset account |
| Withdrawal | Offset account | Bank ledger account |

**Completion check:** The operational transaction and new posted journal agree with the intended movement and no duplicate accounting was created. Automated feeds, statement CSV loading, and a coordinated bank transfer workflow are unavailable.

## Reconcile bank records

**Prerequisites:** Bank statement, opening/ending balances, agreed dates, complete source transactions, and technical support. Each bank needs a dedicated GL account. Statement creation, matching and completion use application services; Admin displays the results.

1. Verify opening balance, deposits in transit, outstanding disbursements, fees, direct journals, payments and reversals against the bank GL. For initial cutover, give support the pre-start GL line IDs already cleared at the statement opening. Later openings must equal the prior verified statement ending.
2. Give support the bank account, dates, opening/ending balances and signed statement lines (positive deposits, negative withdrawals). Support links existing payment/manual/reversal GL lines with `link_bank_journal_line`; linking does not post another settlement.
3. Review exact one-to-one matches. Bank/entity and signed amounts must agree. Statement dates must fall within the range; book dates may be earlier for outstanding items but cannot be after the statement ending date. Split, partial and automatic matching are unsupported.
4. Inspect statement lines, bank transactions and matches in Admin. Explicitly approve every outstanding book line. All statement lines must be matched; opening plus statement activity must equal ending; ending plus signed outstanding items must equal GL book balance.
5. Support completes with the exact outstanding GL line IDs. Check `completed`, the completion snapshot, GL book balance, outstanding items and **GL verification**. Retain the bank statement and workpapers. Outstanding items carry forward until matched on a later statement.

**Current balance** is GL debits minus credits, including payments, opening/manual entries and reversals; drafts are excluded. **Cleared balance** is matched signed activity for this statement, not a closing balance. Completion and linkage create no journal.

Review warnings do not rewrite completed records. Backdated entries or reversals within the cutoff require review. A reversal dated after the cutoff leaves the historical balance intact. Support can create an audited replacement with `replace_bank_reconciliation`, a reason and verified evidence, then rematch and complete it. The original snapshot and matches remain available; active match claims transfer only after successful completion. Review subsequent reconciliations after replacing a predecessor.

Legacy shared GL mappings show an unavailable balance and require accounting review; the system never guesses how to divide historical cash. Historical transactions with ambiguous GL attribution and legacy completions without snapshots also require review. Failed completion leaves the reconciliation open and its matches intact. There is no open-match editing screen; investigate an incorrect match with technical support.

## Run and review reports

**Prerequisites:** Appropriate report dates and basis, completed posting review, and authorized access to the report API through connected software or a browser session configured by support. Outputs are structured JSON; there is no custom report viewer or report CSV export.

### Request a report

1. Choose the report and dates below. Replace placeholders with actual values; paths are relative to the deployment URL. Date endpoints are inclusive.
2. For a human browser request, sign in to Admin, then open the relevant GET path on the same deployment. If the deployment does not expose a usable authenticated API page, ask support to retrieve the output with your authorized session or connected software. Do not supply credentials in a URL.
3. Confirm returned dates, selected basis where applicable, account codes, and totals. Save the output in the period workpapers using the organization's records tools.
4. Reconcile material balances and exceptions before distributing the report.

| Report | GET path | Interpretation |
|---|---|---|
| Balance sheet | `/api/v1/reports/balance_sheet/?as_of=YYYY-MM-DD` | Accrual balances cumulatively through the date |
| Profit and loss | `/api/v1/reports/profit_and_loss/?start_date=YYYY-MM-DD&end_date=YYYY-MM-DD&basis=accrual` | In-range journal revenue less expense; replace basis with `cash` only with the checks below |
| Period summary | `/api/v1/periods/ID/summary/` | Period activity count, debit/credit totals and balance check; not ending balances |
| Tax mapping summary | `/api/v1/reports/tax_summary/` | Current liability-account balances by active mapping; not collected tax for a period |

**Completion check:** Dates and scope match the request and totals reconcile to supporting accounting records. An error response is not a zero report. Always ensure start date is on or before end date; direct report requests do not enforce all saved-view date checks.

For an as-of trial balance, request a selector-based schedule from support and reconcile it to posted/reversed journal lines. There is no dedicated trial-balance endpoint, full filtered GL report, or AR/AP aging report. Prepare outstanding/aging schedules externally from verified source records and reconcile them to control accounts, including direct journals and credits.

### Interpret totals and detail

Drafts are excluded. Posted entries and reversed originals remain included according to their dates. Revenue is credit-positive; expense is debit-positive. Assets are debit-positive; liabilities/equity are credit-positive.

On the balance sheet, `difference` is assets less liabilities less equity after derived earnings. Investigate a nonzero difference. The output's “Current period earnings” is cumulative revenue less expense through the as-of date, without a fiscal-year boundary. Do not interpret that label as current-year income or post a closing entry solely because the system derives earnings.

The account list's posted balance is all-time; it will not necessarily equal a period report. Inactive accounts remain in trial balance and balance sheet with their historical amounts. Deactivation prevents new postings, including drafts created before deactivation. Investigate unexplained differences; do not add a balancing plug.

Saved-view accrual drill-down provides signed `amount` values that sum to `total_amount` and reconcile to the selected report account. Revenue credits, expense/asset debits, and liability/equity credits are positive; opposite sides subtract. A sale of 100 plus its reversal totals zero. `unsigned_amount` and `side` preserve the original journal facts. Do not apply another sign to the already signed `amount`.

For a saved balance-sheet view, request `GET /api/v1/reports/ID/drilldown/?account_code=current_earnings`. The rows show cumulative revenue and expense contributions through the as-of date: revenue increases earnings, expense reduces it, and contra entries reverse those effects. Their signed sum equals the displayed earnings amount, including losses. Each row identifies its original account and journal. This detail uses the same cumulative scope as the balance sheet, not a current-year cutoff. Inactive-account history remains available; unknown accounts and account types outside the selected report return validation errors.

### Cash basis checks

Cash P&L recognizes verified payment applications on their settlement journal dates. Refunds reduce the original allocation on the refund journal date; settlement reversals subtract on their reversal date, and refund reversals restore recognition on theirs. Earlier periods retain their original activity. Credits alone have no cash recognition and do not redistribute payment allocations.

Before relying on a cash report, inspect **`complete`** and **`review_items`** in both the report and drill-down. If incomplete, totals are only the verified portion. Review the listed application, journal and account identifiers with technical support; do not treat an omitted or ambiguous event as zero economic activity. Reports do not repair records.

Classify funding accounts using **Cash role** in Accounts, core account API `cash_role`, or chart YAML. Choose cash, bank, undeposited funds, card, or explicitly not cash funding (`none`). Unclassified funding is flagged rather than assumed eligible. Asset accounts support cash/bank/undeposited roles; liability accounts support card. The initial classification of historical accounts is audited and can change recomputed reports. Once classified with posted history, the role is protected against changes. Existing exact reserved accounts and unambiguous bank mappings are adopted during migration; review other accounts, including credit cards. Do not classify ordinary loan liabilities as cards.

A card-funded vendor payment recognizes the purchase when applied; paying the card balance does not recognize it again. Bank clearing and transfers between funding accounts also create no second recognition. Unambiguous direct cash journals and bank fees are included. Compound journals mixing cash and noncash sources, or cash movements against AR/AP without an application link, require review.

Payments allocate across every original document line. A 100 bill with asset 80 and expense 20 recognizes expense 10 on a 50 payment, and expense 20 when fully paid. Residual cents are allocated deterministically with cumulative tracking; full refunds exactly undo the original allocated cents. Detail rows expose signed amounts, recognition dates and supporting journal/source IDs and sum exactly to their parent account total.

### Save a reusable definition

1. Open **Report views** in Admin and select **Add**.
2. Enter a unique meaningful name, report type, and basis.
3. For balance sheet use accrual and **As of date**, leaving start/end blank. For P&L enter start/end in order and leave as-of blank.
4. Leave unsupported **Filters** and **Display settings** at empty objects `{}`; these values are stored but ignored during execution.
5. Save and note the view ID. Ask support or connected software to execute `POST /api/v1/reports/ID/run/` and return the result. There is no Admin Run action.
6. If needed, request account detail with `GET /api/v1/reports/ID/drilldown/?account_code=CODE`, applying the signed-detail checks above.

**Completion check:** Execution uses the intended type, basis, and dates. A saved view is shared across the books and recomputes current data; it is not a frozen period snapshot. Retain the actual close output separately.

## Review tax mappings

Tax codes map a code, name, fractional rate, jurisdiction, and active flag to an active liability account. To create one, open **Tax codes**, select **Add**, enter approved values, save, and reopen to verify them. For example, a rate of `0.0750` represents 7.5%; it is not a tax-rate recommendation. Jurisdiction `us` means United States and `ca` means California.

**Completion check:** The approved code and liability mapping are saved. Saving a tax code does not calculate or post tax. Invoice lines have no tax-code field. Exemptions, use tax, returns, and filing/export workflows are unavailable.

The tax summary repeats the linked account's current balance for each active code. If two codes share an account, summing those rows double-counts that balance. Reconcile liability movements to external tax workpapers; do not treat the summary as collected tax by code, jurisdiction, or period. Any manual tax journal requires independently approved accounting and source support.

## Close and reopen periods

**Prerequisites:** Completed period workpapers and approval under your organization's policy. Closing has no automated completeness check or approval gate.

1. Confirm connected submissions are complete and investigate errors, uncertain responses, duplicate operations, and unposted drafts.
2. Reconcile AR/AP schedules, applications and credits to control accounts; review direct journals and document reversals separately.
3. Complete independent bank-to-GL reconciliation and investigate operational/GL differences.
4. Review tax workpapers, accruals, deferrals, and adjusting journals; post approved adjustments into the open period.
5. Obtain the as-of trial balance, balance sheet, P&L, and period summary. Verify balanced journal activity and balance-sheet difference; resolve unexplained balances and signed-detail discrepancies. Retain dates, basis, output, exceptions, and approvals.
6. In **Accounting periods**, select the intended period, choose **Mark selected periods closed**, and select **Go**.
7. Reopen the period record to verify `closed` and close timestamp. Review the period status audit event. Check other periods were unaffected.

**Completion check:** Workpapers support the balances, exceptions are resolved or formally dispositioned, and the intended period is closed. Both `closed` and `locked` reject new postings; no soft-close override exists.

To correct a closed period, obtain approval and document the reason externally. Select that period and use **Mark selected periods open**, verify `open`, post approved corrections, rerun and retain affected reports, and close it again. The API status action can store an optional reason; Admin's action does not prompt for one, so retain the authorization in workpapers. Reopening does not automatically update other schedules.

Use **Mark selected periods locked** only after final review and explicit organizational authorization. Verify the intended period first, then verify `locked` and its timestamp afterward. Locked is terminal; there is no supported reopen recovery. Resolve later corrections with the responsible accountant rather than attempting database changes. Closing or locking does not execute a year-end journal or reset account balances.

## Investigate errors and retain evidence

### Resolve common exceptions

| Symptom | Check and next action | Evidence that resolves it |
|---|---|---|
| No accounting period for date | Verify the source date. If correct, create the approved missing non-overlapping period; do not move a transaction to an arbitrary date. | Correct period covers the source date; intended posting succeeds once. |
| Period closed or locked | Verify date and status. For closed, follow approved reopening; for locked, ask the accountant for a correction plan. | Supported correction is posted in the approved period; no forced status change. |
| Journal does not balance or lacks lines | Recalculate the draft, use positive line amounts with explicit sides, and correct the source coding. | Saved draft has at least two lines and equal nonzero totals. |
| Account or counterparty not found | Verify deployment, exact code, activity and AR/AP mapping with the operator. | Existing approved mapping is confirmed or explicitly provisioned; no duplicate party. |
| Header and line totals differ | Reconcile source document, header and line sum before submitting again. If already posted, investigate all linked records. | Source, document and journal totals agree through an approved correction. |
| Payment exceeds outstanding | Review prior payments, credits and uncertain submissions. Do not split or relabel an overpayment to bypass validation. | Applied amount is supported; any excess is handled under an external approved plan. |
| Authentication or permission failure | Ask the administrator to check active staff status and Accounting Operator membership, or integration client configuration, scope and signing. | Correct authorized access succeeds without shared credentials. |
| Timeout or repeated submission | Preserve the original operation identity and ask support to check its outcome before retrying. | One intended accounting result is traced; unchanged retry returns the original result. |
| Wrong reconciliation match or completion failure | Compare signed amounts, bank, dates, prior matches, opening balance and outstanding GL items. | Support investigates; completed records use an audited replacement with verified evidence. |
| Report or drill-down disagrees | Check dates, basis, draft status, inactive accounts, reversal signs and report-specific limits. | A documented signed reconciliation explains every material difference. |

If any correction would affect a posted document or application, include both the GL and operational records in the investigation. Do not close an exception solely because a compensating journal restores a control-account total.

### Inspect the audit trail

1. Open **Audit logs**. Filter by action, record type, or source; search record identity/action as needed.
2. Open the relevant event. Compare timestamp, action, record type/ID, source, user where present, and metadata with the transaction.
3. Trace original, reversal, document, payment/application, and integration references as applicable. Retain those IDs with the source evidence.

**Completion check:** The event supports the action performed and its accounting result. Domain audit logs are read-only in normal application use. Audit API reads include the human user ID; integration events identify the verified client, while failed authentication records label unverified identities as claimed. Rejections do not indicate that an accounting change succeeded. Django Admin history is separate and does not replace them.

Account/period metadata changes and rejected API/Admin writes are audited. Failure logging is best effort if audit storage is unavailable. API-submitted actions identify the client in metadata rather than a Django user. Audit records are global and are not database-level tamper-proof evidence; direct database and host configuration edits are not intercepted. Keep external approval and exception records where application evidence is absent.

Sync event records can help trace source identity, payload, and response, but status alone is insufficient: a submission response can say `received` even though its journal posted. Verify journal IDs and ledger effects. There is no durable rejected-event queue, public operation-status lookup, or automated failure reprocessor.

### Request technical help

Send the deployment identity, record IDs and references, intended action, accounting date, amount/accounts, exact error text, time of attempt, client identity, and operation key where available. Describe observed versus expected status, journal, balance, and outstanding. Include links to controlled source evidence. Exclude passwords, secrets, authentication headers, and signatures.

For an uncertain submission, ask support to inspect the original response and resulting journals before another attempt. An unchanged retry must keep the same client, operation/event, key, and payload while using a fresh nonce. A valid signed attempt consumes its nonce even when the operation fails; retrying the same signed request is rejected. If facts must change, investigate the original outcome first and explicitly approve the corrected operation. An identical sync source event from its owning client returns its original result even with a new operation key. Changed content or a different client is rejected. If an older event requires review, ask support to reconcile its request and journal history before proceeding.

When a rejected input is corrected, retry through the supported interface and verify the result. When a posted transaction is wrong, preserve it and follow the investigated correction path. System acceptance, a `paid` label, a completed reconciliation, or a zero difference is one check within the workpaper review, not a substitute for the supporting reconciliation.

## Worked bookkeeping example

This example uses one currency, no tax, no opening balances, no other transactions, and an open January 2026 period. Account names are illustrative; use approved codes in your deployment. The customer/vendor and their control mappings already exist. All documents and payments below are submitted through connected software, with a distinct stable operation key for each business operation.

| Date | Source transaction | Debit | Credit | Remaining document balance |
|---|---|---|---|---|
| 15 January | Customer invoice for services 1,000.00 | AR 1,000.00 | Service revenue 1,000.00 | Invoice 1,000.00 |
| 18 January | Supplier bill for supplies 250.00 | Supplies expense 250.00 | AP 250.00 | Bill 250.00 |
| 20 January | Partial receipt 600.00 applied to invoice | Cash 600.00 | AR 600.00 | Invoice 400.00 |
| 25 January | Supplier payment 250.00 from Cash | AP 250.00 | Cash 250.00 | Bill 0.00 |

After each submission, retain document/payment/application IDs as applicable and its journal ID. Check that the invoice is `partially_paid` after the receipt and the bill is `paid` after payment. No credit is involved in this example.

At 31 January, the expected balances are Cash debit 350.00, AR debit 400.00, AP zero, revenue credit 1,000.00, and supplies expense debit 250.00. Ending debit balances total 1,000.00 and ending credit balances total 1,000.00. Accrual P&L net income is 750.00. Balance-sheet assets are 750.00, liabilities zero, and derived earnings in equity 750.00, giving `difference` zero.

With verified settlement links and classified funding accounts, cash P&L for this example yields revenue 600.00, expense 250.00, and net income 350.00. Confirm the report is complete and retain its supporting detail.

Do not add separate bank deposits/withdrawals for the same receipt and payment just to populate operational bank records; they would post additional journals. Request support to link these existing GL lines for matching without reposting, then verify the completed reconciliation snapshot against the statement.
