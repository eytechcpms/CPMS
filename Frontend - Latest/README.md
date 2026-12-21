# Installer Pulse - CPMS Smart Meter Performance Management System

A high-fidelity React + Vite + Tailwind CSS application replicating the **Installer Pulse** platform (`cpms-pulse.dkden.com`), complete with the exact landing/login screen, Region scorecard, Sub-Division Station operational page, and Executive 12-month dashboard.

---

## 🚀 Key Features

### 1. Pixel-Perfect Landing & Sign-In Page (Matches Uploaded Screenshot)
- **Top Dark Navy Navigation Bar (`#0b3558`)**:
  - Distinctive orange pulse activity logo + **Installer Pulse** typography.
  - Smooth navigation links: *Why*, *What it does*, *How the month runs*, *Who it is for*, *Rules and limits*.
  - Bright orange `Sign in` CTA button.
- **Hero Section**:
  - Orange kicker: `PERFORMANCE MANAGEMENT FOR METER INSTALLATION`.
  - Main headline: *"Every meter, every installer, **every day** on one scorecard."* with the orange keyword highlight.
  - Sub-paragraph explaining plan vs actual, daily feed file, and red item ownership.
  - **4 Stat Metrics**:
    - **5** line roles on one hierarchy
    - **19** KPIs in seven result areas
    - **12** months in one financial year view
    - **Daily** from one feed file
  - Styled demonstration notice banner with left orange accent border.
- **Floating Sign-In Card**:
  - Title: **Sign in** with subtitle *"You land on the screen for your role."* and `DEMO DATA` badge.
  - Quick-select role preset buttons for 1-click demo login.
  - Username & Password inputs with active focus states.
  - Orange `Sign in` submit button and account setup link.
- **Rich Context Sections**:
  - **Why it exists**: Breakdown of single daily feed, red item ownership, slow-week early alerts, and live latching verification.
  - **What it does**: 5 line roles hierarchy breakdown.
  - **How the month runs**: 4-week rollout cadence (Survey & Indexing $\to$ Mass Installation $\to$ Network Latching $\to$ First Bill Generation).
  - **Rules and audit limits**: Strict commissioning gates.

---

### 2. Region Dashboard & Scorecard
- Regional overview (North, South, West, East, Central Zones).
- Today's Run Rate and MTD performance comparison.
- **The 19 KPIs across 7 Result Areas**:
  1. *Daily Run Rate & Velocity*
  2. *Consumer Indexing & GIS*
  3. *Old Meter Dismantling*
  4. *Installation Quality & Sealing*
  5. *SIM & HES Live Latching*
  6. *Safety & SLA Resolution*
  7. *First AMR Billing Sync*
- *"Each Red Item Has an Owner"* alert box with named engineers and SLA targets.
- Regional comparison table with search, status filters (On Track, Lagging), and station drill-down.

---

### 3. Sub-Division Station Cockpit (Station 04 Metro North)
- Operational station in-charge details (Vikram Singh, AE).
- Feed file status indicator (`Feed File Synced Today at 06:15 AM`).
- Field gangs breakdown: **Gang Alpha**, **Bravo**, **Charlie**, **Delta**, **Echo**.
- Station red bottlenecks with SLA notice dispatch.
- **Live Consumer Meter Work Orders Table**:
  - Consumer ID, Name, Address, Category (Domestic 1-Phase / Commercial 3-Phase).
  - Old meter final kWh vs New smart meter barcode.
  - Feeder / DTR details and NIC signal strength (`-72 dBm`).
  - Search by name, meter number, installer, and status filters.
- **Interactive Simulation**:
  - **Log New Meter Installation**: Modal allowing technicians to log a new meter installation with automated simulated cellular latching.
  - **Work Order Details**: Modal inspecting single meter work orders.

---

### 4. 12-Month Financial Year Executive View
- National cumulative progress ($2.6\text{M} / 4.35\text{M}$ smart meters).
- 12-Month FY Bar Chart showing plan vs actual targets.
- Unified 5-role hierarchy overview.

---

### 5. Daily Feed Engine Simulation
- Visualizes the 06:00 AM ingestion of the daily `.DAT` feed file merging data from AMI HES, Installer Mobile APK, and Discom MDM.
- Interactive button to trigger re-sync and recalculate all 19 KPIs.

---

## 💻 Tech Stack
- **React 18**
- **Vite 6**
- **Tailwind CSS 3**
- **Lucide React** (icons)
- **Plus Jakarta Sans** font

---

## 🛠️ How to Run

1. **Install Dependencies** (already done):
   ```bash
   npm install
   ```

2. **Start Development Server**:
   ```bash
   npm run dev
   ```

3. **Build for Production**:
   ```bash
   npm run build
   ```
