# CBE CBS Modernization — Detailed Step-by-Step User Manual (Login to Execution & Executive PDF)

Complete operational manual for the **Commercial Bank of Ethiopia (CBE) CBS Modernization Test Case Management System** covering every stage from **Login & Role Governance** through **Project Name Creation**, **Test Case Creation / Bulk Excel Import**, **Search & Tester Assignment**, **Maker-Checker QA Review**, **Test Run Setup**, **Test Execution (`Passed` / `Failed` / `Idle`)**, **Debug Defect Registration**, and **Director Executive Reports & CBE PDF Exports**.

---

## Visual Workflow Architecture

```
[Step 1] Login & Role Check (/accounts/login/)
    │
    ▼
[Step 2] Create Project Name (/plan/new/ ──► Auto ID: CBE-TP-01+)
    │
    ▼
[Step 3] Enter Test Cases (/cases/new/ OR Import Excel Modal)
    │     • Select mandatory Project Name + Department (RBB / FIN / CR / IBD)
    │     • System reserves unique ID: CBE-RBB-001+, CBE-FIN-001+, CBE-CR-001+, CBE-IBD-001+
    │     • Enter Application Name (+), T24 ROLE, Short Description, T24 Script, Severity (S1–S4)
    ▼
[Step 4] Search, Filter & Attach Responsible Tester (/cases/search/)
    │
    ▼
[Step 5] Review & Approve in QA Workflow (/inventory/workflow/)
    │     • Maker-Checker Policy: Authors cannot approve their own cases
    ▼
[Step 6] Create Test Run (/runs/new/ ──► Auto ID: CBE-TR-001+)
    │     • Select Test Type (Functional -> UAT 1/2/3, Technical -> SIT 1/2/3)
    │     • Bind Project Name + optionally upload Run Excel
    ▼
[Step 7] Execute Tests in Execution Workbench (/inventory/execute/)
    │     • Click PASSED, FAILED, or IDLE
    │     • Top-bar Notification Bell tracks remaining assigned unfinished cases
    │
    ├──► On FAILED ──► [Step 8] Required: Register in Debug (/bugs/new/)
    │
    ▼
[Step 9] Director Executive Dashboard & CBE PDF Export (/inventory/director/)
```

---

## Step 1: Sign In & Role / Department Governance

1. Open `/accounts/login/` in your browser.
2. Enter your assigned **Username** and **Password**, then click **Sign In to CBS Portal →**.
   - Click the eye icon inside the password input at any time to verify your typed password.

![CBE Login Portal](docs/screenshots/01_login.png)

### What You See After Login (CBE 5-Role Matrix)

Access to tabs, buttons, and records is strictly governed by your assigned **CBE Role** and **Department Scope** (configured by an Administrator under **System Admin** → `/inventory/admin-tabs/`):

| Role | What This Role Can Do | Allowed Tabs & Scope |
| :--- | :--- | :--- |
| **Administrator** | Full user/role/tab governance, create/edit/delete Projects, Cases, Runs, Approvals, Execution, Catalog & Exports | All 16 tabs & all 4 CBE Departments |
| **QA Lead** | Create/manage Projects, create/import/edit/delete Test Cases, manage Catalog, create/import Test Runs, approve **others'** Cases | Operational & Analytics tabs within configured department scope |
| **Approver** | Review, **Approve**, or **Request Changes** on **other authors'** Test Cases & Test Runs; view Analytics & Director Reports | Read/Approve only (Maker-Checker prevents self-approval) |
| **Tester** | Run Test Executions (**`Passed`**, **`Failed`**, **`Idle`**) on Execution Workbench and register **Debug / Bugs** for failures | Execution & read tabs within assigned department scope |
| **Director** | Read-only executive oversight on KPIs, graphs, readiness matrices, and **Executive Report PDF** export | Redirects directly from `/` to `/inventory/director/` |

> **Unassigned Users:** Any account with no role yet sees `/inventory/no-role/` until an Administrator assigns their role and department.

### Workspace Dashboard Overview (`/`)

Once signed in (non-Director roles), the **Dashboard** displays your quick-action bar, portfolio KPI cards, division distribution, and activity feed:

![CBS Modernization Dashboard](docs/screenshots/02_dashboard.png)

---

## Step 2: Create a Project Name (Mandatory First Step)

Every Test Case and Test Run must belong to a **Project Name**. Create the Project Name first before entering any Test Cases.

1. In the left sidebar under **TEST MANAGEMENT**, click **Project Names** → **New Project Name** *(or click **`+ Quick Create`** in the top bar → **New Project Name**, URL `/plan/new/`)*.
2. **Section 1 — System-Assigned Project ID**:
   - The **Available System Project ID** box automatically allocates the next unused code (`CBE-TP-01`, `CBE-TP-02`, ...). You do not need to type an ID manually.
3. **Section 2 — Project Name Identity & Schedule**:
   - **Project Name** *(Required)*: Enter the clear banking release/UAT project title (for example, `T24 Core Retail UAT Execution Project`).
   - **Test Type** *(Required)*: Choose **`Functional`** or **`Technical`**.
     - *Adding a new Test Type:* Select **`+ Add New Test Type...`** or click the **`+`** button next to the dropdown, enter your custom name, and click **Save** so it stays available in the dropdown for everyone.
   - **Supposed Finish Date**: Pick the target completion date using the calendar picker.
   - **Active**: Keep toggled to **Yes** so the project appears in Test Case and Test Run dropdowns.
4. **Section 3 — Project Document & Notifications**:
   - Enter scope documentation or UAT/SIT instructions in the Markdown editor under **Project document**.
   - Toggle optional email notification switches (`Project Author`, `TestCase author`, `Default tester`, etc.).
5. Click **Save**.

![Create Project Name Screen](docs/screenshots/03_new_project.png)

> **Searching & Exporting Project Names (`/plan/search/`):** Filter projects strictly by **Project ID**, **Project Name**, **Author**, **Amount of Test Cases** (`Min`/`Max`), **Supposed Finish Date** (`From`/`To`), and **Attached** status, and export **CBE PDF** or **CBE Excel**.

---

## Step 3: Enter Test Cases (Single Form or Bulk Excel Import)

You can create Test Cases individually using the guided 3-card form (`/cases/new/`) or import dozens/hundreds at once from Excel.

### Option A: Create a Single Test Case (`/cases/new/`)

1. Click **Test Cases** → **New Test Case** (or **`+ Quick Create`** → **New Test Case**).

![Create Test Case Screen](docs/screenshots/04_new_testcase.png)

2. **Card 1 — Project Name Selection & Auto-Assigned Case ID** *(Mandatory)*:
   - Enter the **Project ID** (e.g., `1` or `CBE-TP-01`) **OR** select the **Project Name** from the dropdown.
   - Once selected, the page automatically fetches the Project details and updates the **Available System Case ID** vault on the right. The system guarantees zero duplicate IDs anywhere in the database.
3. **Card 2 — CBE Department, Application Name & T24 ROLE**:
   - Click one of the 4 **Department** tiles to automatically allocate that department's strict ID prefix:
     - **Retail Banking** → **`CBE-RBB-001+`**
     - **Finance and Treasury** → **`CBE-FIN-001+`**
     - **Credit** → **`CBE-CR-001+`**
     - **International Banking** → **`CBE-IBD-001+`**
   - **Application Name**: Choose an existing application from the dropdown, **or** click the **`+`** button beside it, type the new Application Name (e.g., `T24 Core`, `CBE Birr`, `ATM Switch`), and click **Save** to register it permanently into the shared dropdown.
   - **ROLE**: Type the T24 banking role directly (e.g., `BR.MGR`, `Inputter`, `Authorizer`) or click one of the recommended pills (`+ BR.MGR`, `+ Inputter`, `+ Authorizer`, `+ MBB`, `+ MBO`, `+ Credit Officer`, `+ IB Officer`, `+ Branch Teller`) to insert it cleanly.
4. **Card 3 — Short Description, T24 Test Script & Severity Level**:
   - **Short Description** *(Required)*: Concise summary of the test scenario.
   - **T24 Main Bank Test cases/script** *(Required)*: Step-by-step T24 execution script, input data, and expected accounting/screen result.
   - **Test Type**: Select **`Functional`** or **`Technical`** (or add custom type with `+`).
   - **Severity Level**: Select **`S1 (Critical)`**, **`S2 (High)`**, **`S3 (Medium)`**, or **`S4 (Low)`**.
   - **Responsible / Default Tester**: Optionally assign the tester who will execute this scenario.
   - **Special Tag (Remark)**: Optional batch tag (e.g., `UAT-Batch-01`, `Core-Mig`) to filter batches easily later.
5. Click **Save Case** at the bottom action bar.

---

### Option B: Bulk Import Test Cases from Excel

1. From **New Test Case** (`/cases/new/`) click the gold **Import Test Case** pill in the header banner, **OR** open **Test Cases** (`/cases/search/`) and click **Import Test Case**.

![Import Test Case from Excel Modal](docs/screenshots/06_import_excel_modal.png)

2. Complete the 6 required/optional fields in the modal:
   - **1. Select CBE Department (Required)**: Choose Retail Banking, Finance and Treasury, Credit, or International Banking.
   - **2. Select Project Name (Required)**: Choose the active Project Name to link every imported row to.
   - **3. Test Type**: Select `Functional`, `Technical`, or leave default.
   - **4. Responsible / Default Tester**: Optional — attach a tester to all imported cases immediately (or attach later in Step 4).
   - **5. Special Tag (Remark)**: Optional batch tag applied to every imported case.
   - **6. Upload Excel (`.xlsx` / `.xlsm` / `.csv`)**: Click **Download Excel Template (`.xlsx`)** for the pre-formatted sheet, populate it, and choose the file.
3. **Excel Column Structure**:
   - `Short Description`
   - `T24 Bank Test /Script`
   - `Severity` (`S1 (Critical)` / `S2 (High)` / `S3 (Medium)` / `S4 (Low)`)
   - `Application Table` (Application / Product name)
   - `ROLE`
   - `Special Tag (Remark)` *(optional)*
4. Click **Import & Assign System IDs**.
   - The system registers every row in the Test Case Inventory, attaches your selected Department & Project Name, and assigns sequential unique IDs (`CBE-RBB-001+`, `CBE-FIN-001+`, `CBE-CR-001+`, or `CBE-IBD-001+`).
   - *Need to remove an uploaded batch?* Attach the same Excel file and click **Delete Cases in Excel** (available to users with Delete permission).

---

## Step 4: Search, Filter & Attach Testers (`/cases/search/`)

1. Open **Test Cases** (`/cases/search/`) from the left sidebar.

![Search Test Cases Screen](docs/screenshots/05_search_testcases.png)

2. Filter across any combination of:
   - **ID (Case No.)** (e.g., `CBE-RBB-001`, `CBE-FIN-001`), **Summary / Short Description**
   - **Division (CBE Department)**, **Test Type**, **Priority**, **Severity Level**
   - **Application Name (Product)**, **Project Name**, **Status**, **Category / Section**, **Component**
   - **Entered By (User / Author)**, **T24 Script / Text**, **Created Before / After**, **Special Tag (Remark)**, **Responsible / Default Tester**, **Auto** (`Yes`/`No`/`All`)
3. Click **Search**.
4. **Bulk Attach Default Tester:**
   - Check the boxes next to the target rows in `#resultsTable`.
   - Select the user in **`-- Attach Default Tester --`** in the top hero bar and click **Attach Tester**.
5. **CBE Exports:** Click **CBE PDF** or **CBE Excel** in the hero bar to export matching test cases with the CBE logo and custom formatting.

---

## Step 5: QA Review & Approval Workflow (`/inventory/workflow/`)

Before or alongside execution, **Approvers** and **QA Leads** review authored Test Cases in the **Approval Queue**.

1. Click **Approval Queue** in the left sidebar (`/inventory/workflow/`).
2. Switch between pipeline tabs (**In Review**, **Draft**, **Changes Requested**, **Approved**, **Deprecated**, **All Cases**).
3. Review the test script, department classification, and risk level, then click **Approve** or **Request Changes** (with review notes).
   - **Maker-Checker Enforcement:** The system prevents any user (including QA Lead / Approver) from approving or rejecting a Test Case they authored themselves. Every transition is permanently recorded in the **Inventory Audit Log** at the bottom of the page.

![Approval Workflow Queue Screen](docs/screenshots/07_approval_queue.png)

---

## Step 6: Create a Test Run (`/runs/new/`)

A **Test Run** groups Test Cases for a specific **UAT** or **SIT** testing cycle (`UAT 1`, `UAT 2`, `UAT 3`, `SIT 1`, `SIT 2`, `SIT 3`).

1. Open **Test Runs** → **New Test Run** (`/runs/new/`).

![New Test Run Screen](docs/screenshots/08_new_testrun.png)

2. **Card 1 — CBE Test Run Classification, Project Name & Excel Import**:
   - **Run ID**: Auto-generated by the system in **`CBE-TR-001+`** format on save.
   - **Test Type**: Select **`Functional`** or **`Technical`**.
   - **UAT / SIT Cycle**:
     - Under **`Functional`**, select **`UAT 1`**, **`UAT 2`**, or **`UAT 3`**.
     - Under **`Technical`**, select **`SIT 1`**, **`SIT 2`**, or **`SIT 3`**.
   - **Approved By**: Optional username/email of the Test Run approver.
   - **Project Name** *(Required)*: Select the Project Name from the dropdown (or click `+` to create a new Project Name).
   - **Run Excel** *(Optional)*: Download the **Test Run Template (`.xlsx`)** and upload a sheet to import executions directly (`Short Description`, `Script`, `Dept`, `App`, `Role`, `Tester`, `Pass/Fail/Deferred`).
3. **Card 2 — Ownership, Build Target & Schedule**:
   - Fill in **Summary**, **Manager**, **Default Tester**, **Product / Build**, **Planned Start / Stop**, and **Notes**.
4. Click **Save** (all cases linked to the selected Project Name can then be executed directly inside the Test Run or Execution Workbench).

> **Search Test Runs (`/runs/search/`):** Search runs by **Test Run ID (`CBE-TR-001`)**, **Summary**, **Project Name**, **UAT / SIT Cycle**, **Test Type**, **Category**, **Tester**, or **Approved Person**.

---

## Step 7: Execute Test Cases (`Passed`, `Failed`, `Idle`)

### Unfinished Work Alerts
Every logged-in user sees a **Notification Bell** in the top navigation header showing the exact count of **unfinished / pending Test Cases** assigned to them so nothing is missed before closing a cycle.

### Executing Tests in Execution Workbench (`/inventory/execute/`)

1. Open **Execution Workbench** (`/inventory/execute/`) from the left sidebar.

![Execution Workbench Screen](docs/screenshots/09_execution_workbench.png)

2. In **Select Active Test Run**, select the run (e.g., `CBE-TR-004 [Functional • UAT 1]`) and click **Load Run**.
   - If the linked Project Name has cases not yet added to this run, click **Load N Plan Case(s) into Execution** — or import a **Run Excel** directly using **Import Excel to Execution**.
3. The live **KPI Strip** shows **Total Executions**, **Passed (%)**, **Failed / Blocked (%)**, and **Idle / Pending**.
4. For each Test Case row under **Enter Status (Pass / Fail / Idle)**, click:
   - **`PASSED`** — When the T24 / CBS scenario produces the exact expected result.
   - **`FAILED`** *(or `BLOCKED` / `ERROR`)* — When an error, incorrect posting, or defect occurs.
   - **`IDLE`** — When testing is still pending / deferred.
5. The system updates **Current Status**, **Tested By**, timestamp, and run completion percentages immediately.

---

## Step 8: Register Defects in Debug (When a Test Fails)

Whenever an execution row is marked **`FAILED`** (or another failure status) and no bug is linked yet:

1. The **Debug / Defects** column in Execution Workbench immediately displays a red action button: **`Required: Register in Debug`**.
2. Click **`Required: Register in Debug`** to open `/bugs/new/` pre-linked to the failed execution and test run.

![Register Bug in Debug Screen](docs/screenshots/10_register_bug.png)

3. Fill in:
   - **Summary**: Clear defect title.
   - **Severity**: Defect severity level.
   - **Product / Version / Build / Assignee**.
   - **Description**: Steps to reproduce, actual results, and expected results.
4. Click **Save**.
   - The system creates **`BUG-<id>`**, links it directly to the **Execution Workbench** row, the **Test Case**, and the **Traceability Matrix** (`/inventory/traceability/`).
   - View and filter all logged defects anytime under **Defects / Bugs** (`/bugs/search/`).

---

## Step 9: Executive Director Report, Analytics & CBE Exports

1. Open **Director Report** (`/inventory/director/`) *(the default landing portal for the **Director** user)*.

![Director Executive Report Top View](docs/screenshots/11_director_top.png)

2. **Interactive Scope Filtering**: Filter the entire dashboard and exports simultaneously by **CBE Department**, **Application / Product**, **Project Name**, **Test Result**, **Approval Status**, or **Entered By (User)** and click **Apply Scope**.
3. **Portfolio Graphs & Executive Telemetry**:
   - **Section 1**: Total Test Cases & UAT 1 / UAT 2 / UAT 3 / SIT Multi-Series Area Wave Curve, Tri-Arc Radial Ring Gauges, **Test Result Outcome Mix** donut, and Project Name UAT/SIT progression.
   - **Section 2**: CBE Department Multi-Chart Report (**Department Passed, Failed & Idle** grouped bars, **Department Radar Polygon**, **CBE Department Share** donut).
   - **Section 3**: Application Table Bubble Constellation, Readiness Ring Matrix, **100-Cell Portfolio Readiness Waffle**, and **Severity Risk Pyramid Funnel (S1–S4)**.
   - **Section 4 & 5**: Executive KPI scorecards, Spotlights, **14-Day Test Case Authoring Velocity**, **Cases by Application / Product**, **Severity & Priority Distributions**, **Test Case Lifecycle Status**, **Top Application Table Volume**, **Top T24 Banking Roles Coverage**, **CBE Department Readiness Health Matrix**, **Active Project Names Readiness**, and **Official CBE Executive Sign-Off Block**.

![Director Report Executive Charts View](docs/screenshots/12_director_graphs.png)

4. **CBE Branded Exports (Top Action Bar)**:
   - **Executive Report PDF** (`/inventory/director/export/`): Multi-page CBE-branded landscape PDF synchronized with your selected scope filters, containing KPI cards, UAT/SIT multi-series wave curve, grouped bars, radar polygon, waffle & funnel charts, donuts, velocity curve, department/project tables, and the **Official CBE Executive Sign-Off & Seal Block**.
   - **Cases PDF / Cases Excel** (`/inventory/export/`): Scoped Test Case Inventory export.
   - **Projects PDF / Projects Excel** (`/plan/export/`): Project Names export.
   - **Print**: Opens the print-optimized browser PDF layout with full CBE colors preserved.
