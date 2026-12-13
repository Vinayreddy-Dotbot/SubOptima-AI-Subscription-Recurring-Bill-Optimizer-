document.addEventListener("DOMContentLoaded", async () => {
  const listEl = document.getElementById("statsList");
  const userIn = document.getElementById("usernameInput");
  const statusEl = document.getElementById("syncStatus");

  const data = await chrome.storage.local.get({ ottSessions: {}, targetUser: "demo_user", lastSyncStatus: "Monitoring tabs..." });
  userIn.value = data.targetUser;
  statusEl.textContent = data.lastSyncStatus;

  const grouped = {};
  for (const s of Object.values(data.ottSessions)) {
    if (s.duration_minutes < 2.0) continue;
    if (!grouped[s.label]) grouped[s.label] = { count: 0, mins: 0 };
    grouped[s.label].count += 1;
    grouped[s.label].mins += s.duration_minutes;
  }

  const keys = Object.keys(grouped);
  if (keys.length === 0) {
    listEl.innerHTML = '<div style="font-size:12px;color:#94A3B8;">Watch Netflix, YouTube, Hotstar, Prime, Spotify, or use ChatGPT for &ge;2 mins to record your first session!</div>';
  } else {
    listEl.innerHTML = keys.map(k =>
      `<div class="row"><span>${k}</span><span class="badge">${grouped[k].count} uses (${Math.round(grouped[k].mins)}m)</span></div>`
    ).join("");
  }

  document.getElementById("syncBtn").addEventListener("click", async () => {
    const uname = userIn.value.trim() || "demo_user";
    await chrome.storage.local.set({ targetUser: uname });
    chrome.runtime.sendMessage({ action: "FORCE_SYNC", username: uname }, () => {
      statusEl.textContent = "Synced to http://127.0.0.1:8503!";
    });
  });
});
