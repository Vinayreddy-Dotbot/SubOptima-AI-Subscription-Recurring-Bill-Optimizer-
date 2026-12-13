// SubOptima AI — Automatic OTT & SaaS Foreground/Audio Session Tracker
const TRACKED_SERVICES = [
  { key: "NETFLIX", label: "Netflix", domains: ["netflix.com"] },
  { key: "PRIME", label: "Amazon Prime Video", domains: ["primevideo.com", "amazon.in/minitv"] },
  { key: "HOTSTAR", label: "Disney+ Hotstar / JioHotstar", domains: ["hotstar.com", "jiocinema.com", "jiohotstar.com"] },
  { key: "SONYLIV", label: "SonyLIV", domains: ["sonyliv.com"] },
  { key: "ZEE5", label: "ZEE5", domains: ["zee5.com"] },
  { key: "SPOTIFY", label: "Spotify", domains: ["open.spotify.com"] },
  { key: "YOUTUBE", label: "YouTube", domains: ["youtube.com/watch", "music.youtube.com"] },
  { key: "CHATGPT", label: "ChatGPT", domains: ["chatgpt.com", "chat.openai.com"] },
  { key: "CLAUDE", label: "Claude", domains: ["claude.ai"] },
  { key: "CANVA", label: "Canva", domains: ["canva.com"] },
  { key: "ADOBE", label: "Adobe CC", domains: ["adobe.com"] },
  { key: "FIGMA", label: "Figma", domains: ["figma.com"] },
  { key: "NOTION", label: "Notion", domains: ["notion.so"] },
  { key: "SWIGGY", label: "Swiggy", domains: ["swiggy.com"] },
  { key: "ZOMATO", label: "Zomato", domains: ["zomato.com"] }
];

const SESSION_SLOT_MS = 45 * 60 * 1000; // 45-minute deduplicated session bucket

function matchService(url) {
  if (!url) return null;
  const low = url.toLowerCase();
  for (const svc of TRACKED_SERVICES) {
    if (svc.domains.some(d => low.includes(d))) return svc;
  }
  return null;
}

function formatTimestamp(ms) {
  const d = new Date(ms);
  const pad = n => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}:${pad(d.getSeconds())}`;
}

chrome.runtime.onInstalled.addListener(() => {
  chrome.alarms.create("suboptima_ott_tick", { periodInMinutes: 0.5 }); // Every 30 seconds
});

chrome.alarms.onAlarm.addListener(async (alarm) => {
  if (alarm.name !== "suboptima_ott_tick") return;

  const tabs = await chrome.tabs.query({});
  const now = Date.now();
  const cutoff30d = now - (30 * 24 * 60 * 60 * 1000);
  const slotId = Math.floor(now / SESSION_SLOT_MS);

  const data = await chrome.storage.local.get({ ottSessions: {}, targetUser: "demo_user" });
  const ottSessions = data.ottSessions || {};
  let updated = false;

  for (const tab of tabs) {
    // Count tab if user is actively viewing it OR if it is playing audio/video (e.g. Spotify / YouTube in background)
    if (!tab.active && !tab.audible) continue;
    const svc = matchService(tab.url);
    if (!svc) continue;

    const bucketKey = `${svc.key}__slot_${slotId}`;
    if (!ottSessions[bucketKey]) {
      ottSessions[bucketKey] = {
        canonical_key: svc.key,
        label: svc.label,
        url: tab.url,
        title: tab.title || svc.label,
        startMs: now,
        timestamp: formatTimestamp(now),
        duration_minutes: 0.5
      };
    } else {
      ottSessions[bucketKey].duration_minutes = Math.round((ottSessions[bucketKey].duration_minutes + 0.5) * 10) / 10;
      if (tab.title) ottSessions[bucketKey].title = tab.title;
    }
    updated = true;
  }

  // Prune sessions older than 30 days
  for (const k of Object.keys(ottSessions)) {
    if (ottSessions[k].startMs < cutoff30d) {
      delete ottSessions[k];
      updated = true;
    }
  }

  if (updated) {
    await chrome.storage.local.set({ ottSessions });
    await pushToLocalDashboard(ottSessions, data.targetUser);
  }
});

async function pushToLocalDashboard(ottSessions, username) {
  // Only push valid sessions >= 2.0 minutes (filters accidental tab bounces)
  const validList = Object.values(ottSessions).filter(s => s.duration_minutes >= 2.0);
  if (validList.length === 0) return;

  try {
    const resp = await fetch("http://127.0.0.1:8503/api/extension-sync", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ username: username || "demo_user", sessions: validList })
    });
    if (resp.ok) {
      await chrome.storage.local.set({ lastSyncStatus: "Connected & Auto-Synced (" + new Date().toLocaleTimeString() + ")" });
    }
  } catch (err) {
    await chrome.storage.local.set({ lastSyncStatus: "Tracking Offline (Start Streamlit app to auto-sync)" });
  }
}

chrome.runtime.onMessage.addListener((msg, sender, sendResponse) => {
  if (msg.action === "FORCE_SYNC") {
    chrome.storage.local.get({ ottSessions: {}, targetUser: "demo_user" }).then(async (d) => {
      await pushToLocalDashboard(d.ottSessions, msg.username || d.targetUser);
      sendResponse({ ok: true });
    });
    return true;
  }
});
