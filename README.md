# SubOptima AI — Automatic OTT & Subscription Usage Optimizer (Zero-API Edition)

A 100% real-life, offline **AI Subscription & OTT Usage Auditor** built with **Python, Streamlit, SQLite, Scikit-Learn, Plotly, and a Manifest-V3 Chrome/Edge OTT Tracker Extension** — requiring **zero bank/payment APIs and zero external keys**.

## 1. How It Automatically Counts Your OTT & App Usages (No Payments API Needed)

1. **1-Click Local Browser History Auto-Scanner (`auto_usage_tracker.py`):**
   - Automatically finds installed **Google Chrome, Microsoft Edge, Brave, and Mozilla Firefox** SQLite history databases across all profiles (`Default`, `Profile 1..N`) on Windows, macOS, and Linux.
   - Safely copies locked browser SQLite files to a temporary buffer (works even while Chrome is open!) and scans the last 30 days of visits across 18+ platforms (`Netflix`, `Amazon Prime Video`, `Disney+ Hotstar / JioHotstar`, `SonyLIV`, `ZEE5`, `Spotify`, `YouTube`, `ChatGPT`, `Claude`, `Canva`, `Adobe CC`, `Figma`, `Notion`, `iCloud+`, `Google One`, `Cult.fit`, `Swiggy`, `Zomato`).
   - **45-Minute Smart Session Deduplication:** Clicking 10 internal pages or binge-watching 3 episodes in one sitting is grouped into **1 genuine usage session**, preventing inflated usage counts.
2. **Live Desktop App Process Watcher:**
   - Automatically checks running OS desktop applications (`Spotify.exe`, `Netflix`, `Photoshop.exe`, `Premiere`, `Notion`, `Figma`) using built-in OS process inspection (`tasklist` / `ps`) — zero extra C-dependencies.
3. **Included Real-Time Chrome / Edge Extension (`chrome_ott_tracker_extension/`):**
   - Load unpacked in `chrome://extensions` in 10 seconds.
   - Silently tracks active foreground & background audio-playing OTT/music tabs (`tab.active || tab.audible`), filters out `< 2 min` accidental tab opens, and automatically pushes real-time usage counts to `http://127.0.0.1:8503/api/extension-sync`.
4. **Smart TV & Mobile OTT Watch-History Drop (`NetflixViewingHistory.csv`):**
   - Supports Netflix's official 1-click `ViewingActivity` CSV download (`netflix.com/viewingactivity` -> *Download All*) so shows watched on a **Smart TV or Phone App** are counted too!

---

## 2. Quick Start

```bash
cd Subscription_Bill_Optimizer
pip install -r requirements.txt
streamlit run app.py
```
1. Sign in (or click **⚡ 1-Click Instant Viva Demo Login**).
2. Open **Tab 2 (`📺 Auto OTT & App Usage`)** and click **🔍 Scan My Local Browsers & Desktop Apps (30d)** (or toggle **Auto-sync my local Browsers & Desktop Apps** in the left sidebar so it updates automatically every time you launch the app!).
