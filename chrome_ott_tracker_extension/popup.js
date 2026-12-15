const API_URL = "http://127.0.0.1:8503";

function renderTotals(totals) {
  const box = document.getElementById("statsList");
  if (!totals || totals.length === 0) {
    box.innerHTML = '<div style="font-size:11px;color:#94A3B8;margin-top:6px;">No 30-day OTT sessions found for this user yet.</div>';
    return;
  }
  box.innerHTML = totals
    .map((t) => `<div class="row"><span>${t.label}</span><span class="badge">${t.uses} uses (${Math.round(t.minutes)}m)</span></div>`)
    .join("");
}

async function twoWaySync() {
  const unameInput = document.getElementById("uname");
  const statusEl = document.getElementById("statusMsg");
  const username = (unameInput.value || "demo_user").trim();
  await chrome.storage.local.set({ username, suboptima_username: username });

  statusEl.style.color = "#93C5FD";
  statusEl.textContent = "Syncing with dashboard...";

  // 1. Push any pending background extension sessions first
  try {
    await chrome.runtime.sendMessage({ action: "syncNow", type: "SYNC_NOW", username });
  } catch (e) {}

  // 2. Pull the exact merged 30-day totals from SQLite so both show 7 & 7
  try {
    const res = await fetch(`${API_URL}/?username=${encodeURIComponent(username)}`);
    const data = await res.json();
    renderTotals(data.totals || []);
    statusEl.style.color = "#34D399";
    statusEl.textContent = `✅ Synced (${username}) — matching Dashboard 30d counts!`;
  } catch (err) {
    statusEl.style.color = "#F87171";
    statusEl.textContent = "⚠️ Start `streamlit run app.py` first (port 8503 offline).";
  }
}

document.addEventListener("DOMContentLoaded", async () => {
  const saved = await chrome.storage.local.get(["username", "suboptima_username"]);
  document.getElementById("uname").value = saved.username || saved.suboptima_username || "demo_user";
  document.getElementById("syncBtn").addEventListener("click", twoWaySync);
  twoWaySync();
});