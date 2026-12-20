/* Persistent localStorage memory & general-purpose tool executor for T PWA */
(() => {
  const KEYS = {
    config: "t_pwa_config",
    history: "t_pwa_history",
    facts: "t_pwa_facts",
    tasks: "t_pwa_tasks",
    reminders: "t_pwa_reminders",
  };

  const DEFAULT_SETTINGS = {
    provider: "auto", // auto | gemini | groq
    geminiApiKey: "",
    geminiModel: "gemini-2.5-flash",
    groqApiKey: "",
    groqModel: "openai/gpt-oss-120b",
    groqSttModel: "whisper-large-v3-turbo",
    wakePhrase: "hey t",
    ttsVoiceName: "",
    ttsRate: 1.05,
    bluetoothKeepalive: true,
    phoneUrl: "", // e.g. http://100.109.0.6:1821/command or https://phone.tailnet.ts.net/command
    phoneAuthToken: "",
    laptopUrl: "", // e.g. https://shivansh.tailnet.ts.net or http://100.72.161.34:8765
    laptopAuthToken: "",
  };

  function readJson(key, fallback) {
    try {
      const raw = localStorage.getItem(key);
      return raw ? JSON.parse(raw) : fallback;
    } catch (_) {
      return fallback;
    }
  }

  function writeJson(key, val) {
    try {
      localStorage.setItem(key, JSON.stringify(val));
    } catch (_) {}
  }

  const Store = {
    DEFAULT_SETTINGS,

    loadSettings() {
      const saved = readJson(KEYS.config, {});
      return { ...DEFAULT_SETTINGS, ...(saved && typeof saved === "object" ? saved : {}) };
    },

    saveSettings(patch) {
      const merged = { ...Store.loadSettings(), ...(patch || {}) };
      writeJson(KEYS.config, merged);
      return merged;
    },

    getHistory(limit = 14) {
      const items = readJson(KEYS.history, []);
      return Array.isArray(items) ? items.slice(-limit) : [];
    },

    addMessage(role, content, limit = 16) {
      const items = readJson(KEYS.history, []);
      items.push({ role, content: String(content || ""), ts: Date.now() });
      writeJson(KEYS.history, items.slice(-limit));
    },

    clearHistory() {
      writeJson(KEYS.history, []);
    },

    rememberFact(key, value, category = "general") {
      const norm = String(key || "").trim().toLowerCase();
      if (!norm) return;
      const facts = readJson(KEYS.facts, []);
      const filtered = facts.filter((f) => f.key !== norm);
      filtered.unshift({
        key: norm,
        value: String(value || "").trim(),
        category: String(category || "general").trim().toLowerCase(),
        updatedAt: Date.now(),
      });
      writeJson(KEYS.facts, filtered.slice(0, 100));
    },

    recallFacts(query = "", limit = 12) {
      const facts = readJson(KEYS.facts, []);
      const q = String(query || "").trim().toLowerCase();
      if (!q) return facts.slice(0, limit);
      return facts
        .filter(
          (f) =>
            String(f.key).toLowerCase().includes(q) ||
            String(f.value).toLowerCase().includes(q) ||
            String(f.category).toLowerCase().includes(q)
        )
        .slice(0, limit);
    },

    listFacts(limit = 12) {
      return Store.recallFacts("", limit);
    },

    queueTask(device, action, details) {
      const tasks = readJson(KEYS.tasks, []);
      const id = tasks.length ? Math.max(...tasks.map((t) => Number(t.id) || 0)) + 1 : 1;
      tasks.push({
        id,
        device: String(device || "").toLowerCase(),
        action: String(action || ""),
        details: String(details || ""),
        status: "pending",
        createdAt: Date.now(),
      });
      writeJson(KEYS.tasks, tasks);
      return id;
    },

    listPendingTasks() {
      return readJson(KEYS.tasks, []).filter((t) => t.status === "pending");
    },

    addReminder(message, dueAtMs) {
      const list = readJson(KEYS.reminders, []);
      const id = list.length ? Math.max(...list.map((r) => Number(r.id) || 0)) + 1 : 1;
      list.push({ id, text: String(message || "").trim(), dueAt: dueAtMs, status: "pending" });
      writeJson(KEYS.reminders, list);
      return id;
    },

    getDueReminders(nowMs = Date.now()) {
      return readJson(KEYS.reminders, []).filter((r) => r.status === "pending" && r.dueAt <= nowMs);
    },

    markReminderFired(id) {
      const list = readJson(KEYS.reminders, []).map((r) =>
        r.id === id ? { ...r, status: "fired" } : r
      );
      writeJson(KEYS.reminders, list);
    },
  };

  // Standard JSON Schema tool declarations shared by Gemini & Groq
  const TOOL_SCHEMAS = [
    {
      name: "open_app",
      description: "Opens any installed Android app directly on the tablet (e.g. Spotify, YouTube, YouTube Music, Instagram, WhatsApp, Gmail, Maps, Netflix, Telegram, Discord, Clock, Settings, Calendar, or any package name).",
      parameters: {
        type: "object",
        properties: {
          app_name: { type: "string", description: "App name (e.g. 'spotify', 'youtube', 'settings') or Android package name." },
          query: { type: "string", description: "Optional search query inside the app." },
        },
        required: ["app_name"],
      },
    },
    {
      name: "play_media",
      description: "Plays any song, artist, playlist, or video by launching the native Spotify, YouTube Music, or YouTube app on the tablet.",
      parameters: {
        type: "object",
        properties: {
          query: { type: "string", description: "Song, artist, or playlist name to play." },
          service: { type: "string", description: "Optional: 'spotify', 'youtube_music', or 'youtube' (defaults to 'youtube_music')." },
        },
        required: ["query"],
      },
    },
    {
      name: "open_url",
      description: "Opens any website URL or app link on the tablet browser.",
      parameters: {
        type: "object",
        properties: {
          url: { type: "string", description: "Full http/https URL or domain to open." },
        },
        required: ["url"],
      },
    },
    {
      name: "set_timer",
      description: "Starts a live countdown timer on the smart display with spoken alert when finished.",
      parameters: {
        type: "object",
        properties: {
          seconds: { type: "integer", description: "Timer duration in seconds." },
          label: { type: "string", description: "Optional short label for the timer." },
        },
        required: ["seconds"],
      },
    },
    {
      name: "set_reminder",
      description: "Schedules a spoken reminder on T after a given number of minutes.",
      parameters: {
        type: "object",
        properties: {
          message: { type: "string", description: "What to remind the user about." },
          minutes_from_now: { type: "integer", description: "Minutes from now to fire the reminder." },
        },
        required: ["message", "minutes_from_now"],
      },
    },
    {
      name: "get_current_datetime",
      description: "Returns the current local date, day of week, and time on the tablet.",
      parameters: { type: "object", properties: {} },
    },
    {
      name: "get_weather",
      description: "Fetches current weather conditions for any city or location.",
      parameters: {
        type: "object",
        properties: {
          location: { type: "string", description: "City or location name." },
        },
        required: ["location"],
      },
    },
    {
      name: "remember_fact",
      description: "Saves a long-term personal fact, preference, or note to T's persistent memory.",
      parameters: {
        type: "object",
        properties: {
          key: { type: "string", description: "Short key name for the fact." },
          value: { type: "string", description: "Value or detail to remember." },
          category: { type: "string", description: "Optional category (e.g. preference, note)." },
        },
        required: ["key", "value"],
      },
    },
    {
      name: "recall_memories",
      description: "Searches T's persistent memory for saved facts matching a query.",
      parameters: {
        type: "object",
        properties: {
          query: { type: "string", description: "Search keyword, or empty string for recent facts." },
        },
      },
    },
    {
      name: "queue_offline_task",
      description: "Queues a task for the phone or laptop when that device is asleep or offline.",
      parameters: {
        type: "object",
        properties: {
          device: { type: "string", description: "'phone' or 'laptop'." },
          action: { type: "string", description: "Short action name." },
          details: { type: "string", description: "Command, message, or task details." },
        },
        required: ["device", "action", "details"],
      },
    },
    {
      name: "list_pending_tasks",
      description: "Lists pending tasks queued for offline devices.",
      parameters: { type: "object", properties: {} },
    },
    {
      name: "make_phone_call",
      description: "Places a phone call using the primary phone to ANY contact name or raw phone number.",
      parameters: {
        type: "object",
        properties: {
          recipient: { type: "string", description: "Contact name or phone number." },
        },
        required: ["recipient"],
      },
    },
    {
      name: "send_phone_message",
      description: "Sends a message via 'whatsapp', 'sms', or 'instagram' using the primary phone to ANY contact name, phone number, or handle.",
      parameters: {
        type: "object",
        properties: {
          recipient: { type: "string", description: "Contact name, phone number, or Instagram handle." },
          platform: { type: "string", description: "'whatsapp', 'sms', or 'instagram'." },
          message: { type: "string", description: "Message text to send." },
        },
        required: ["recipient", "message"],
      },
    },
    {
      name: "run_laptop_task",
      description: "Runs a general task on the user's laptop over Tailscale when awake: 'shell', 'open', 'email', 'find_file', 'read_file', or 'system_status'.",
      parameters: {
        type: "object",
        properties: {
          task_type: { type: "string", description: "shell | open | email | find_file | read_file | system_status" },
          target: { type: "string", description: "Command, app/file/URL, email address, or search pattern." },
          extra: { type: "string", description: "Optional 'Subject|Body' when task_type is 'email'." },
        },
        required: ["task_type"],
      },
    },
  ];

  async function fetchWithTimeout(url, options = {}, timeoutMs = 4000) {
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), timeoutMs);
    try {
      return await fetch(url, { ...options, signal: controller.signal });
    } finally {
      clearTimeout(timer);
    }
  }

  function mixedContentHint(targetUrl) {
    if (window.location.protocol === "https:" && /^http:\/\//i.test(targetUrl || "")) {
      return " Note: Chrome blocks http:// requests from an https:// page — use an https:// Tailscale Serve URL.";
    }
    return "";
  }

  async function dispatchPhone(cfg, payload) {
    const url = String(cfg.phoneUrl || "").trim();
    if (!url) {
      return "Your phone Tasker URL is not configured yet. Open Settings to add it.";
    }
    const headers = { "Content-Type": "application/json" };
    if (cfg.phoneAuthToken) {
      headers.Authorization = `Bearer ${cfg.phoneAuthToken}`;
    }
    try {
      const res = await fetchWithTimeout(
        url,
        { method: "POST", headers, body: JSON.stringify(payload) },
        3500
      );
      const txt = (await res.text()).trim();
      if (res.ok) return txt || "Done on your phone.";
      return `Phone returned status ${res.status}: ${txt.slice(0, 120)}`;
    } catch (_) {
      return "Your phone is currently offline or out of reach." + mixedContentHint(url);
    }
  }

  async function dispatchLaptop(cfg, payload) {
    const rawBase = String(cfg.laptopUrl || "").trim().replace(/\/+$/, "");
    if (!rawBase) {
      return "Your laptop agent URL is not configured yet. Open Settings to add it.";
    }
    const url = rawBase.endsWith("/task") ? rawBase : `${rawBase}/task`;
    const headers = { "Content-Type": "application/json" };
    if (cfg.laptopAuthToken) {
      headers.Authorization = `Bearer ${cfg.laptopAuthToken}`;
    }
    try {
      const res = await fetchWithTimeout(
        url,
        { method: "POST", headers, body: JSON.stringify(payload) },
        4000
      );
      const txt = await res.text();
      if (!res.ok) {
        return `Laptop returned status ${res.status}: ${txt.slice(0, 140)}`;
      }
      try {
        const data = JSON.parse(txt);
        return String(data.output || data.result || "Done on your laptop.").slice(0, 1000);
      } catch (_) {
        return txt.slice(0, 1000) || "Done on your laptop.";
      }
    } catch (_) {
      return "Your laptop is currently asleep or offline." + mixedContentHint(rawBase);
    }
  }

  function isAndroid() {
    return /Android/i.test(navigator.userAgent || "");
  }

  function launchAndroidIntent(intentUrl, webFallback) {
    if (isAndroid()) {
      window.location.href = intentUrl;
    } else if (webFallback) {
      window.open(webFallback, "_blank", "noopener");
    }
  }

  const APP_INTENTS = {
    spotify: { pkg: "com.spotify.music", web: "https://open.spotify.com" },
    "youtube music": { pkg: "com.google.android.apps.youtube.music", web: "https://music.youtube.com" },
    "yt music": { pkg: "com.google.android.apps.youtube.music", web: "https://music.youtube.com" },
    youtube: { pkg: "com.google.android.youtube", web: "https://www.youtube.com" },
    whatsapp: { pkg: "com.whatsapp", web: "https://web.whatsapp.com" },
    instagram: { pkg: "com.instagram.android", web: "https://www.instagram.com" },
    gmail: { pkg: "com.google.android.gm", web: "https://mail.google.com" },
    maps: { pkg: "com.google.android.apps.maps", web: "https://maps.google.com" },
    "google maps": { pkg: "com.google.android.apps.maps", web: "https://maps.google.com" },
    netflix: { pkg: "com.netflix.mediaclient", web: "https://www.netflix.com" },
    telegram: { pkg: "org.telegram.messenger", web: "https://web.telegram.org" },
    discord: { pkg: "com.discord", web: "https://discord.com/app" },
    calendar: { pkg: "com.google.android.calendar", web: "https://calendar.google.com" },
  };

  function buildMediaIntent(query, service) {
    const q = String(query || "").trim();
    const encQ = encodeURIComponent(q);
    const svc = String(service || "youtube_music").toLowerCase().trim().replace(/\s+/g, "_");
    if (svc === "spotify") {
      const web = `https://open.spotify.com/search/${encQ}`;
      const intent = `intent://search/${encQ}#Intent;scheme=spotify;package=com.spotify.music;S.browser_fallback_url=${encodeURIComponent(web)};end`;
      return { intent, web, label: "Spotify" };
    }
    if (svc === "youtube") {
      const web = `https://www.youtube.com/results?search_query=${encQ}`;
      const intent = `intent://www.youtube.com/results?search_query=${encQ}#Intent;scheme=https;package=com.google.android.youtube;S.browser_fallback_url=${encodeURIComponent(web)};end`;
      return { intent, web, label: "YouTube" };
    }
    const web = `https://music.youtube.com/search?q=${encQ}`;
    const intent = `intent://music.youtube.com/search?q=${encQ}#Intent;scheme=https;package=com.google.android.apps.youtube.music;S.browser_fallback_url=${encodeURIComponent(web)};end`;
    return { intent, web, label: "YouTube Music" };
  }

  async function executeTool(name, args = {}, hooks = {}) {
    const cfg = Store.loadSettings();

    switch (name) {
      case "open_app": {
        const rawApp = String(args.app_name || "").trim();
        const lower = rawApp.toLowerCase();
        const q = String(args.query || "").trim();
        if (!rawApp) return "Please tell me which app to open.";

        if (lower === "settings") {
          if (isAndroid()) {
            launchAndroidIntent("intent:#Intent;action=android.settings.SETTINGS;end", "");
            return "Opening Settings.";
          }
          return "Opening device Settings is only supported on Android.";
        }

        if (lower === "clock" || lower === "alarm") {
          if (isAndroid()) {
            launchAndroidIntent("intent:#Intent;action=android.intent.action.SHOW_ALARMS;end", "");
            return "Opening Clock.";
          }
          return "Opening Clock is only supported on Android.";
        }

        if (q && (lower === "spotify" || lower === "youtube" || lower === "youtube music" || lower === "yt music")) {
          const media = buildMediaIntent(q, lower === "yt music" ? "youtube_music" : lower);
          launchAndroidIntent(media.intent, media.web);
          return `Opening ${q} in ${media.label}.`;
        }

        const known = APP_INTENTS[lower];
        if (known) {
          const fallback = encodeURIComponent(known.web);
          const intentUrl =
            lower === "spotify"
              ? `intent://open#Intent;scheme=spotify;package=${known.pkg};S.browser_fallback_url=${fallback};end`
              : `intent:#Intent;action=android.intent.action.MAIN;category=android.intent.category.LAUNCHER;package=${known.pkg};S.browser_fallback_url=${fallback};end`;
          launchAndroidIntent(intentUrl, known.web);
          return `Opening ${rawApp}.`;
        }

        if (/^[a-z][a-z0-9_]*(\.[a-z0-9_]+)+$/i.test(rawApp)) {
          const intentUrl = `intent:#Intent;action=android.intent.action.MAIN;category=android.intent.category.LAUNCHER;package=${rawApp};end`;
          launchAndroidIntent(intentUrl, "");
          return `Opening ${rawApp}.`;
        }

        const playFallback = `https://play.google.com/store/search?q=${encodeURIComponent(rawApp)}&c=apps`;
        launchAndroidIntent(playFallback, playFallback);
        return `Searching for ${rawApp} on your tablet.`;
      }

      case "play_media": {
        const q = String(args.query || "").trim();
        if (!q) return "Please tell me what song or video to play.";
        const media = buildMediaIntent(q, args.service);
        launchAndroidIntent(media.intent, media.web);
        return `Opening ${q} in ${media.label}.`;
      }

      case "open_url": {
        let url = String(args.url || "").trim();
        if (!url) return "Please provide a URL to open.";
        if (!/^https?:\/\//i.test(url)) url = `https://${url}`;
        window.open(url, "_blank", "noopener");
        return `Opened ${url}.`;
      }

      case "set_timer": {
        const secs = Math.max(1, Math.round(Number(args.seconds) || 0));
        const label = String(args.label || "Timer").trim();
        if (typeof hooks.startTimer === "function") {
          hooks.startTimer(secs, label);
        }
        return `Started a ${secs}-second timer for ${label}.`;
      }

      case "set_reminder": {
        const msg = String(args.message || "").trim();
        const mins = Math.max(1, Math.round(Number(args.minutes_from_now) || 1));
        if (!msg) return "Please tell me what to remind you about.";
        Store.addReminder(msg, Date.now() + mins * 60_000);
        return `Reminder set for ${mins} minute${mins === 1 ? "" : "s"} from now: ${msg}.`;
      }

      case "get_current_datetime":
        return new Date().toLocaleString([], {
          weekday: "long",
          year: "numeric",
          month: "long",
          day: "numeric",
          hour: "2-digit",
          minute: "2-digit",
        });

      case "get_weather": {
        const loc = String(args.location || "").trim();
        if (!loc) return "Please specify a location.";
        try {
          const res = await fetchWithTimeout(
            `https://wttr.in/${encodeURIComponent(loc)}?format=j1`,
            {},
            5000
          );
          if (!res.ok) throw new Error("Weather unavailable");
          const data = await res.json();
          const cur = data.current_condition[0];
          const desc = cur.weatherDesc?.[0]?.value || "Unknown";
          return `Weather in ${loc}: ${desc}, ${cur.temp_C}°C (feels like ${cur.FeelsLikeC}°C), humidity ${cur.humidity}%.`;
        } catch (_) {
          return `Could not fetch weather for ${loc} right now.`;
        }
      }

      case "remember_fact": {
        if (!args.key || !args.value) return "Both key and value are required.";
        Store.rememberFact(args.key, args.value, args.category || "general");
        return `Remembered ${args.key}: ${args.value}.`;
      }

      case "recall_memories": {
        const hits = Store.recallFacts(args.query || "", 10);
        if (!hits.length) return "No matching memories found.";
        return hits.map((f) => `${f.key}: ${f.value}`).join("; ");
      }

      case "queue_offline_task": {
        const dev = String(args.device || "").toLowerCase().trim();
        if (dev !== "phone" && dev !== "laptop") return "Device must be 'phone' or 'laptop'.";
        const id = Store.queueTask(dev, args.action || "task", args.details || "");
        return `Queued task #${id} for your ${dev}: ${args.details || args.action}.`;
      }

      case "list_pending_tasks": {
        const tasks = Store.listPendingTasks();
        if (!tasks.length) return "There are no pending tasks in the queue.";
        return tasks.map((t) => `#${t.id} [${t.device}] ${t.action}: ${t.details}`).join("; ");
      }

      case "make_phone_call": {
        const recipient = String(args.recipient || "").trim();
        if (!recipient) return "Please tell me who to call.";
        return dispatchPhone(cfg, { action: "call", recipient });
      }

      case "send_phone_message": {
        const recipient = String(args.recipient || "").trim();
        const message = String(args.message || "").trim();
        const platform = String(args.platform || "whatsapp").toLowerCase().trim();
        if (!["whatsapp", "sms", "instagram"].includes(platform)) {
          return `Unsupported platform '${platform}'. Use whatsapp, sms, or instagram.`;
        }
        if (!recipient || !message) return "Both recipient and message are required.";
        return dispatchPhone(cfg, { action: "message", platform, recipient, message });
      }

      case "run_laptop_task": {
        return dispatchLaptop(cfg, {
          task_type: String(args.task_type || "shell").toLowerCase().trim(),
          target: String(args.target || "").trim(),
          extra: String(args.extra || "").trim(),
        });
      }

      default:
        return `Unknown tool '${name}'.`;
    }
  }

  window.TStore = Store;
  window.TTools = { TOOL_SCHEMAS, executeTool, fetchWithTimeout };
})();
