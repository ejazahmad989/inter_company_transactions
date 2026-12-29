# Inter-Company Transactions for ERPNext: Easy Step-by-Step Handbook

**Edition:** 3.0 (Beginner-Friendly Teacher's Guide)  
**Compatible With:** Frappe Framework v15 & v16 / ERPNext v15 & v16  
**Author:** Ejaz Tech (`ejazahmad989@gmail.com`)  
**License Server:** `https://ict.ayperp.net`

> **How to use this book:** You do not need to watch a single video. Follow the story of three fictional sister companies from Chapter 1 to Chapter 8, copy the exact clicks and numbers, and by the end you will understand every single screen inside out.

---

## Meet Our Example Companies

Every example in this handbook uses the same simple business group so you can easily follow every dollar:

- **Apex Manufacturing (Company A):** Builds and sells products.
- **Bright Retail (Company B):** Buys from Apex and sells to everyday shoppers.
- **Global Logistics (Company C):** Handles shipping and storage for the group *(used in Netting & Elimination)*.

---

## Table of Contents

1. Chapter 1: Welcome — What This App Actually Does (In Plain English)
2. Chapter 2: Your First 10 Minutes — Free Trial, License & 1-Click Setup
3. Chapter 3: Everyday Trading — Automatic Mirroring with Real Examples
4. Chapter 4: Transfer Pricing Policy — All 4 Methods with Simple Dollar Math
5. Chapter 5: Month-End Made Easy — Netting, Elimination & Reports
6. Chapter 6: Fixing Mistakes Safely — Disputes, Cancellations & Unlinking
7. Chapter 7: Two Separate ERPNext Servers (Federated Sync)
8. Chapter 8: Troubleshooting & Frequently Asked Questions
9. Quick 1-Page Cheat Sheet

---

## Chapter 1: Welcome — What This App Actually Does

Imagine you own **two companies** inside ERPNext: **Apex Manufacturing** and **Bright Retail**.

Without this app, when Apex sells 10 chairs to Bright:
1. Accountant #1 types a **Sales Invoice** inside Apex.
2. Accountant #2 walks over (or gets a WhatsApp message) and types the **same Purchase Invoice** again inside Bright.
3. Mistakes happen: wrong quantity, wrong price, forgotten entries, and messy month-end books.

**With Inter-Company Transactions:**
1. Accountant #1 submits the **Sales Invoice** inside Apex.
2. The app **automatically creates the matching Purchase Invoice** inside Bright in seconds.
3. Both companies stay perfectly matched—no typing twice, no forgotten entries.

### What It Solves for You

- **Saves hours every day:** Sales/Purchase Orders, Delivery Notes/Purchase Receipts, Invoices, Payments, Journal Entries, and Stock Entries mirror automatically.
- **Fair pricing for tax audits:** Apply **Transfer Pricing Policies** automatically (cost-plus %, resale margin %, market price, or fixed contract price).
- **Fewer bank transfers:** **Multilateral Netting** combines dozens of back-and-forth invoices into one clean settlement.
- **Clean group financial statements:** **Elimination Runs** remove double-counted internal sales so your consolidated report only shows real outside revenue.

### Plans & Features at a Glance

| Feature | Basic ($49/mo) | Pro ($89/mo) | Enterprise ($179/mo) |
|---|---|---|---|
| Linked Companies | Up to 2 | Up to 10 | Unlimited |
| Core Trade Docs (SO/PO/SI/PI) | Yes | Yes | Yes |
| All 14 DocTypes (DN/PR/JE/PE/SE/etc.) | No | Yes | Yes |
| Multi-Currency Mirroring | No | Yes | Yes |
| Control Console & Setup Wizard | No | Yes | Yes |
| Transfer Pricing Policies | No | Yes | Yes |
| Reconciliation Reports | No | Yes | Yes |
| Multilateral Netting Cycles | No | No | Yes |
| Consolidation Elimination Runs | No | No | Yes |
| Remote Multi-Site Sync & Role Replication | No | No | Yes |

> **Tip — Try Everything Free for 14 Days:** New sites can unlock **Enterprise (all features)** for 14 days via the built-in one-click free trial so you can test every feature before choosing a plan.

---

## Chapter 2: Your First 10 Minutes — Free Trial, License & Setup

### Step 1: Open Inter Company Settings

In ERPNext Desk:
- **ERPNext v16:** go to `/desk/inter-company/inter-company-settings/Inter%20Company%20Settings`
- **ERPNext v15:** go to `/app/inter-company-settings`

### Step 2: Activate Your 14-Day Enterprise Free Trial (or Paid License Key)

- **If you are trying the app for the first time:**
  - When a System Manager opens **Inter Company Settings** with no license saved yet, the app automatically tries to activate a one-time **14-day Enterprise Free Trial** from the license server.
  - You can also click **Actions -> Start 14-Day Free Trial** manually at any time.
  - Once active, the blue banner at the top shows your trial expiry date.
  - After 14 days, if no paid key is entered, the app safely drops back to **Basic** (your data is never deleted).
- **If you already bought a paid license key:**
  1. Paste your key (`ICT-PRO-...` or `ICT-ENT-...`) into the **License Key** field.
  2. Leave **License Server URL** as default (it automatically uses `https://ict.ayperp.net`).
  3. Click **Save**, then click **Actions -> Verify / Refresh License**.
  4. A green popup confirms your **Plan**, **Status: Active**, and **Expires On** date.

> **Important Note About `site_config.json`:** On live sites, editing `"inter_company_transactions_plan"` in `site_config.json` does **not** unlock Pro or Enterprise. Always activate using the **Free Trial** button or a valid **License Key** in **Inter Company Settings**.

### Step 3: Run the 1-Click Setup Wizard

1. Click **Actions -> Open Control Console** (or open `/desk/inter-company-console` on v16, `/app/inter-company-console` on v15).
2. Click **Quick Setup Wizard**.
3. Choose:
   - **Main Company:** `Apex Manufacturing`
   - **Counterparty Company:** `Bright Retail`
   - **Preset:** `Full` *(recommended for most groups — Trading + Financial + Stock)*
4. Click **Confirm & Activate**.

**What the wizard creates automatically:**
- Compliant Bank-typed intercompany clearing accounts named `TMP-<ABBR>` inside a clean `ICT_ACC` group folder for each company (so both **Payment Entry** and **Journal Entry** work smoothly).
- A transit warehouse for same-currency pairs.
- An **Intercompany Transaction Link** document with bidirectional mirroring rules ready to go.

### Step 4: Link Your Internal Customer & Supplier

Open the newly created **Intercompany Transaction Link** record and fill in the **Linked Companies** table:

| Column | What to Pick | Example |
|---|---|---|
| Company | The sister company | `Bright Retail` |
| Main Company Customer | Customer inside Apex that represents Bright | `Bright Retail (Internal)` |
| Main Company Supplier | Supplier inside Apex that represents Bright | `Bright Retail (Internal)` |
| Other Company Customer | Customer inside Bright that represents Apex | `Apex Manufacturing (Internal)` |
| Other Company Supplier | Supplier inside Bright that represents Apex | `Apex Manufacturing (Internal)` |

> **Golden Rule:** Keep regular outside customers/suppliers separate from internal sister-company customers/suppliers. That way, picking an outside customer never accidentally triggers a mirror document.

### Step 5: Check Your Global Settings

Inside **Inter Company Settings**, review these 4 helpful options:

- **Execution Mode:**
  - *Synchronous* (recommended to start): creates the mirror immediately when you click Submit so you see the confirmation popup right away.
  - *Asynchronous (Background Job)*: sends mirroring to the background queue for very busy companies.
- **Auto-Submit Target Document:**
  - *Unchecked* (recommended): mirrored documents arrive as **Draft** so the receiving accountant can review before submitting.
  - *Checked*: mirrored documents are submitted automatically.
- **Auto-Create Missing Items:** When enabled, if an item exists in Apex but not in Bright yet, the app creates it safely instead of stopping with an error.
- **Cancellation Authority:**
  - *Source Company Only (Strict Control)* (recommended): only the company that started the transaction can cancel it (which cancels both sides together).
  - *Bidirectional*: either company can cancel both sides (as long as no payment/delivery blocks it).

---

## Chapter 3: Everyday Trading — Automatic Mirroring

### How "Is Intercompany" Works (Smart & Safe)

Normal daily invoices to outside customers should **never** mirror to another company. Here is how the app protects you:

1. **Default is OFF:** On every transaction form, **Is Intercompany** starts unchecked.
2. **Smart Auto-Detection:** As soon as you select a **Customer** or **Supplier** that is linked inside **Intercompany Transaction Link**, the app automatically ticks **Is Intercompany** and fills in **Intercompany Target Company**.
3. **Outside Party = Back to Normal:** If you switch back to a regular outside customer, it unchecks itself immediately.
4. **Manual Toggle:** You can also tick **Is Intercompany** yourself and choose any linked sister company.

---

### Example 1: Sales Order to Purchase Order

- **Story:** Bright Retail orders 50 desks from Apex Manufacturing at **$200 each** (total **$10,000**).
- **What you do:**
  1. In **Apex Manufacturing**, open a new **Sales Order**.
  2. Choose Customer: `Bright Retail (Internal)`. Notice **Is Intercompany** ticks automatically and Target Company shows `Bright Retail`.
  3. Add Item `Office Desk`, Qty `50`, Rate `$200`.
  4. Click **Save -> Submit**.
- **What happens automatically:** A matching **Draft Purchase Order** appears inside **Bright Retail** with Supplier `Apex Manufacturing (Internal)`, Qty `50`, Rate `$200`, linked back to Apex's Sales Order.

### Example 2: Delivery Note to Purchase Receipt

- **Story:** Apex ships the 50 desks from its warehouse to Bright.
- **What you do:** Create and submit the **Delivery Note** in **Apex Manufacturing** (still marked **Is Intercompany**).
- **What happens automatically:** A matching **Draft Purchase Receipt** is created inside **Bright Retail** ready for the storekeeper to confirm goods arrived.

### Example 3: Sales Invoice to Purchase Invoice

- **Story:** Apex bills Bright **$10,000** for the 50 desks.
- **What you do:** Create and submit the **Sales Invoice** in **Apex Manufacturing**.
- **What happens automatically:**
  - A matching **Draft Purchase Invoice** is created inside **Bright Retail** with Bill No = Apex's Sales Invoice number.
  - A tracking record is saved in **Inter Company Document Reference** so both invoices stay permanently linked.
  - Even if the submitting user only has Account permission in Apex (not Bright), the app handles the cross-company creation safely while keeping that user recorded as the owner.

### Example 4: Payment Entry (2-Way Settlement)

- **Story:** Bright Retail pays Apex Manufacturing **$10,000**.
- **What you do:** In **Bright Retail**, submit a **Payment Entry** (`Pay`) to Supplier `Apex Manufacturing (Internal)` for **$10,000**.
- **What happens automatically:** A matching **Draft Payment Entry** (`Receive`) is created in **Apex Manufacturing** from Customer `Bright Retail (Internal)` using the `TMP-` clearing account.

### Example 5: Stock Entry (Same-Currency Only)

- **Story:** Apex moves 20 spare bolts directly to Bright (both companies use USD).
- **What you do:** In **Apex**, submit a **Stock Entry** (`Material Issue`) with **Is Intercompany** ticked.
- **What happens automatically:** A **Material Receipt** Stock Entry is created in **Bright's** transit warehouse.

> **Multi-Currency Rule:** Stock Entry mirroring is only for companies using the **same currency**. If Apex uses **USD** and Bright uses **PKR**, use **Delivery Note -> Purchase Receipt** or **Sales Invoice -> Purchase Invoice** instead.

---

### All 14 Supported Document Pairs

| # | You Submit (Source) | App Creates (Mirror) | Direction |
|---|---|---|---|
| 1 | Sales Order | Purchase Order | Both Ways |
| 2 | Purchase Order | Sales Order | Both Ways |
| 3 | Delivery Note | Purchase Receipt | Both Ways |
| 4 | Purchase Receipt | Delivery Note | Both Ways |
| 5 | Sales Invoice | Purchase Invoice | Both Ways |
| 6 | Purchase Invoice | Sales Invoice | Both Ways |
| 7 | Quotation | Supplier Quotation | Both Ways |
| 8 | Supplier Quotation | Quotation | Both Ways |
| 9 | Material Request | Sales Order / Purchase Order | Forward |
| 10 | Request for Quotation | Supplier Quotation | Both Ways |
| 11 | Stock Entry | Stock Entry *(same currency only)* | Both Ways |
| 12 | Journal Entry | Journal Entry | Both Ways |
| 13 | Payment Entry | Payment Entry | Both Ways |
| 14 | Landed Cost Voucher | Journal Entry | Forward |

### What Is NOT Mirrored 1-to-1 (And What to Do Instead)

- **Fixed Assets / Depreciation:** Different companies have separate tax asset registers. Sell the asset via **Sales Invoice -> Purchase Invoice** instead.
- **Payroll & Salary Slips:** Labor laws and taxes belong strictly to the employing company. Recharge shared staff costs via a **Sales Invoice (Management Services)** or **Journal Entry**.
- **Subcontracting Orders:** Use **Purchase Order -> Sales Order**, send raw materials with **Stock Entry** (same currency) or **Delivery Note**, and receive finished goods cleanly.
- **Direct LCV-to-LCV:** One company cannot revalue another company's stock ledger. Submitting an intercompany **Landed Cost Voucher** automatically creates a balanced **Journal Entry** recharge in the sister company.

---

## Chapter 4: Transfer Pricing Policy — All 4 Methods Explained Simply

Sometimes tax rules say **Apex** should not simply bill **Bright** any random number—the price needs to follow a clear rule. That is what **Transfer Pricing Policy** does.

> **Crucial Rule to Remember:** A Transfer Pricing Policy **never edits your Seller's Sales Invoice**. It calculates the price placed on the **Buyer's mirrored Purchase Invoice / Order**.

Open **Inter Company -> Transfer Pricing Policy -> New** and pick one of the **4 OECD Methods**:

Suppose for one item in **Apex Manufacturing (Seller)**:
- **Item Cost / Valuation Rate** = **$100**
- **Sales Invoice Rate** (what you typed on Apex's invoice) = **$150**

### Method 1: Cost-Plus Markup %

- **Field shown:** `Arm's Length Markup / Margin %`
- **Formula:** `Seller Cost Rate x (1 + Markup % / 100)` *(uses Sales Invoice rate if cost/valuation is 0)*
- **Example (10%):** `$100 x 1.10` = **$110** on Bright's mirrored Purchase Invoice.
- **Best for:** Manufacturers billing a sister distributor at cost plus a fair profit.

### Method 2: Resale Price Method

- **Field shown:** `Arm's Length Markup / Margin %`
- **Formula:** `Sales Invoice Rate x (1 - Margin % / 100)`
- **Example (10%):** `$150 x 0.90` = **$135** on Bright's mirrored Purchase Invoice.
- **Best for:** Distribution branches that need a guaranteed resale discount margin.

### Method 3: Comparable Uncontrolled Price (CUP)

- **Field shown:** *None (intentionally empty)*
- **Formula:** Copies the **exact Sales Invoice rate** unchanged.
- **Example:** `$150` on Apex's Sales Invoice becomes **$150** on Bright's Purchase Invoice.
- **Best for:** When you charge your sister company the same market price as outside customers.

### Method 4: Fixed Transfer Rate

- **Field shown:** `Agreed Fixed Transfer Rate`
- **Formula:** Always uses your exact fixed price (ignores cost and Sales Invoice rate).
- **Example (`$70` Fixed Rate):** Even if Apex's Sales Invoice says `$75` or `$100`, **Apex's Sales Invoice stays $75 / $100**, and **Bright's mirrored Purchase Invoice is always $70**.
- **Best for:** Fixed annual contract pricing between sister companies.

### Quick Comparison Table

| Method | Field That Appears | Apex Sales Invoice | Bright Mirrored Purchase Invoice |
|---|---|---|---|
| Cost-Plus Markup % (10%) | Arm's Length Markup / Margin % | $150 (unchanged) | **$110** *(Cost $100 + 10%)* |
| Resale Price Method (10%) | Arm's Length Markup / Margin % | $150 (unchanged) | **$135** *($150 - 10%)* |
| CUP | None | $150 (unchanged) | **$150** *(Exact copy)* |
| Fixed Transfer Rate ($70) | Agreed Fixed Transfer Rate | $150 (unchanged) | **$70** *(Contract rate)* |

### Which Policy Wins If You Create More Than One?

The app always picks the **most specific active policy** whose dates include the transaction date:
1. Matching **Specific Item** wins over **Item Group**.
2. Matching **Item Group** wins over a blank "all items" policy.
3. Matching **Seller Company** breaks ties.
4. **BEPS / OECD Arm's-Length Justification Notes:** Just a documentation box for tax auditors—it never changes any math.

---

## Chapter 5: Month-End Made Easy — Netting, Elimination & Reports

### 5.1 Multilateral Netting Cycle *(Enterprise)*

Instead of making 3 bank transfers across 3 companies, **Netting** finds the smallest possible number of payments.

**Simple 3-Company Example:**
- **Apex** owes Bright **$100** and owes Logistics **$50** -> **Net balance: -$150**
- **Bright** is owed **$100** by Apex and owes Logistics **$20** -> **Net balance: +$80**
- **Logistics** is owed **$50** by Apex and **$20** by Bright -> **Net balance: +$70**

Instead of 3 messy transfers, **Inter Company Netting Cycle** calculates just **2 clean settlements**:
1. Apex pays Bright **$80**
2. Apex pays Logistics **$70**

Total settled = **$150**. Everyone is squared up to **$0**!

**How to run it:**
1. Open **Inter Company -> Inter Company Netting Cycle -> New**.
2. Pick the participating companies and click **Fetch Open Invoices**.
3. Click **Calculate Netting** to review the settlement plan.
4. Submit to generate balanced settlement **Journal Entries** automatically.

### 5.2 Consolidation Elimination Run *(Enterprise)*

When preparing a single combined report for the group owner, internal sales must **not** be counted twice.

- Suppose Apex sells **$10,000** to Bright, and Bright sells those desks to outside shoppers for **$14,000**.
- True group revenue from outside shoppers is **$14,000** (NOT `$24,000`).
- Open **Inter Company -> Inter Company Elimination Run -> New**, choose the holding company and date range, calculate, and submit. The app posts a clean **Elimination Journal Entry** removing the internal **$10,000** AR/AP and Revenue/COGS double-count.

### 5.3 Reports You Will Love

- **Inter Company Balance Reconciliation** *(Pro / Enterprise)*: Side-by-side comparison showing whether Apex's receivable matches Bright's payable (highlights any mismatch immediately).
- **Inter Company Transaction Matrix** *(Pro / Enterprise)*: Big-picture grid of every trade flow between all your sister companies.

---

## Chapter 6: Fixing Mistakes Safely — Disputes, Cancellations & Unlinking

### Raising a Dispute (Wrong Price or Missing Goods)

If Apex bills **100 units** but Bright only receives **95 units**:
1. Open the linked invoice or delivery note.
2. Click **Inter Company -> Raise Dispute**.
3. Enter the variance and choose how to resolve it:
   - **Issue Credit Note** *(creates Return Sales Invoice)*
   - **Issue Debit Note** *(creates Return Purchase Invoice)*
   - **Journal Adjustment** *(posts a balancing adjustment entry)*

### Cancelling a Linked Transaction

- Under **Source Company Only** mode, always cancel the **original** document (for example, Apex's Sales Invoice).
- The app automatically cancels Bright's mirrored Purchase Invoice so both ledgers stay balanced.
- If Bright already made a **Payment Entry** or **Delivery Note** against the invoice, cancellation is safely **blocked** until that payment/delivery is cancelled first.

### Draft Cleanup & Unlinking

- If the mirrored document is still a **Draft**, you can delete or edit it cleanly using the form actions.
- Administrators can delete a link inside **Inter Company Document Reference** only when two documents intentionally need to be managed separately.

---

## Chapter 7: Two Separate ERPNext Servers (Federated Sync)

Most businesses keep all companies on **one ERPNext site**. You only need **Federated Sync** if Company A and Company B live on **two completely different servers**.

### Quick Setup Steps

1. In **Inter Company Settings**, set **Deployment Mode** to `Federated Cross-Site (REST API)`.
2. Add the sister server in the **Federated Remote ERPNext Sites** table (Site URL, API Key, API Secret, shared HMAC Secret).
3. Click **Actions -> Diagnose Network & Firewall** to verify DNS, port `443` (HTTPS), SSL certificate, and API authentication in one click.
4. Keep **port 443** open inbound on the destination server (if using UFW on Ubuntu: `sudo ufw allow 443/tcp`).

**Built-in safety features:**
- **Idempotency key:** Retries never create duplicate invoices.
- **HMAC-SHA256 signatures:** Verifies every payload genuinely came from your sister server.
- **Automatic retry:** If Site B goes offline briefly, the transaction is saved in **Inter Company Error Log** and retried automatically every hour.

---

## Chapter 8: Troubleshooting & FAQ

**Q1: Why does my site say "Basic" even after editing `site_config.json`?**  
Once the app's license public key is active, live sites ignore `site_config.json` and only trust a signed trial or paid license token in **Inter Company Settings**. Click **Actions -> Start 14-Day Free Trial** or enter your paid **License Key** and click **Actions -> Verify / Refresh License**.

**Q2: Where is the `%` box in Transfer Pricing Policy?**  
It appears automatically under **Pricing Calculation Rules** only when you pick **Cost-Plus Markup %** or **Resale Price Method**. If you upgraded from an older version and don't see it yet, run `bench --site <your-site> migrate && bench --site <your-site> clear-cache` and press `Ctrl+Shift+R`.

**Q3: I set Fixed Transfer Rate to $70 and made a Sales Invoice at $100—why is the Sales Invoice still $100?**  
By design! Transfer Pricing Policies never alter your source Sales Invoice. Check the **mirrored Purchase Invoice** in the buying company—it will be **$70**.

**Q4: Why did a regular user get "User don't have permissions to select/read this account"?**  
That message comes from ERPNext v16's `party.py` permission check when mirroring into a second company the user can't access. Update to the latest app release (which safely elevates only the mirror operation and restores the user's session). If the user also needs to open the draft Purchase Invoice directly, grant `Select`/`Read` on `Account` in Role Permissions Manager.

**Q5: What is the difference between ERPNext v15 and v16 URLs?**  
On v15, Desk URLs start with `/app/...`. On v16, Desk URLs start with `/desk/...`. The app detects your version automatically.

**Q6: Something failed to mirror—where do I look?**  
Open **Inter Company Error Log**. Fix the missing master/mapping (for example, unmapped Customer/Supplier), then click **Retry Sync**.

**Need help?** Contact **Ejaz Tech** at `ejazahmad989@gmail.com` or open an issue on your app support channel.

---

## Quick 1-Page Cheat Sheet

1. **First visit:** Open **Inter Company Settings** -> start your **14-day Enterprise Free Trial** (or paste your **License Key** -> **Verify / Refresh License**).
2. **Connect companies:** Control Console -> **Quick Setup Wizard** -> pick Main & Sister Company -> **Confirm & Activate**.
3. **Map parties:** Open **Intercompany Transaction Link** -> pick internal **Customer** & **Supplier** for both sides.
4. **Daily use:** Create Sales/Purchase Orders, Invoices, Deliveries, or Payments as usual. Selecting an internal sister party ticks **Is Intercompany** automatically.
5. **Pricing rules:** Add a **Transfer Pricing Policy** (Cost-Plus %, Resale %, CUP, or Fixed Rate). Remember: it sets the price on the **mirrored** doc.
6. **Month-end:** Run **Balance Reconciliation**, **Netting Cycle** (fewer bank transfers), and **Elimination Run** (remove double-counted internal sales).
7. **Cancel safely:** Cancel from the **source** document—both sides cancel together automatically.
8. **Errors:** Check **Inter Company Error Log**, fix the root cause, and click **Retry Sync**.
