/* Main controller for zero-Termux standalone T Smart Display PWA */
(() => {
  const statusEl = document.getElementById("statusText");
  const replyEl = document.getElementById("replyText");
  const connDot = document.getElementById("connDot");
  const orbBtn = document.getElementById("orbBtn");
  const orbCanvas = document.getElementById("orbCanvas");
  const timerStrip = document.getElementById("timerStrip");
  const cmdForm = document.getElementById("cmdForm");
  const cmdInput = document.getElementById("cmdInput");
  const muteBtn = document.getElementById("muteBtn");
  const fsBtn = document.getElementById("fsBtn");

  const pillTab = document.getElementById("pillTab");
  const pillPhone = document.getElementById("pillPhone");
  const pillLaptop = document.getElementById("pillLaptop");

  const settingsBtn = document.getElementById("settingsBtn");
  const settingsModal = document.getElementById("settingsModal");
  const closeSettingsBtn = document.getElementById("closeSettingsBtn");
  const saveSettingsBtn = document.getElementById("saveSettingsBtn");
  const testVoiceBtn = document.getElementById("testVoiceBtn");
  const clearHistoryBtn = document.getElementById("clearHistoryBtn");
  const exportJsonBtn = document.getElementById("exportJsonBtn");
  const importJsonBtn = document.getElementById("importJsonBtn");
  const voiceSelect = document.getElementById("cfgVoice");
  const jsonBox = document.getElementById("cfgJsonBox");

  const orb = window.createOrbRenderer(orbCanvas);

  let uiState = "idle";
  let isMuted = false;
  let isSpeaking = false;
  let recognition = null;
  let isRecActive = false;
  let micBlocked = false;
  let heardTimer = null;
  let mediaRecorder = null;
  let wakeLock = null;
  let activeTimers = [];
  let audioCtx = null;

  // Register Service Worker for offline shell & installability
  if ("serviceWorker" in navigator) {
    window.addEventListener("load", () => {
      navigator.serviceWorker.register("./sw.js").catch(() => {});
    });
  }

  // Screen Wake Lock keeps Galaxy Tab A awake like a Nest Hub
  async function acquireWakeLock() {
    if (!("wakeLock" in navigator)) return;
    try {
      wakeLock = await navigator.wakeLock.request("screen");
    } catch (_) {}
  }
  acquireWakeLock();
  document.addEventListener("visibilitychange", () => {
    if (document.visibilityState === "visible") acquireWakeLock();
  });

  function updateOnlineDot() {
    const cfg = window.TStore.loadSettings();
    const hasKey = Boolean(cfg.geminiApiKey || cfg.groqApiKey);
    if (!navigator.onLine) {
      connDot.className = "conn-dot offline";
    } else if (!hasKey) {
      connDot.className = "conn-dot warn";
    } else {
      connDot.className = "conn-dot";
    }
  }
  window.addEventListener("online", updateOnlineDot);
  window.addEventListener("offline", updateOnlineDot);
  updateOnlineDot();

  function setStatus(nextState, label) {
    uiState = nextState;
    orb.setState(nextState);
    if (label !== undefined) statusEl.textContent = label;
  }

  function updateClock() {
    const now = new Date();
    document.getElementById("clock").textContent = now.toLocaleTimeString([], {
      hour: "2-digit",
      minute: "2-digit",
    });
    document.getElementById("dateStr").textContent = now.toLocaleDateString([], {
      weekday: "short",
      month: "short",
      day: "numeric",
    });
  }
  updateClock();
  setInterval(updateClock, 1000);

  // Subtle Web Audio chime for timers/reminders
  function playChime() {
    try {
      const Ctx = window.AudioContext || window.webkitAudioContext;
      if (!Ctx) return;
      if (!audioCtx) audioCtx = new Ctx();
      if (audioCtx.state === "suspended") audioCtx.resume();
      const osc = audioCtx.createOscillator();
      const gain = audioCtx.createGain();
      osc.type = "sine";
      osc.frequency.setValueAtTime(660, audioCtx.currentTime);
      osc.frequency.exponentialRampToValueAtTime(990, audioCtx.currentTime + 0.18);
      gain.gain.setValueAtTime(0.08, audioCtx.currentTime);
      gain.gain.exponentialRampToValueAtTime(0.001, audioCtx.currentTime + 0.45);
      osc.connect(gain);
      gain.connect(audioCtx.destination);
      osc.start();
      osc.stop(audioCtx.currentTime + 0.46);
    } catch (_) {}
  }

  // Ultra-quiet 20Hz pulse every 4 minutes keeps Zebronics ZEB-COUNTY 6 awake
  // (completely inaudible on built-in Tab A speakers when disconnected)
  setInterval(() => {
    const cfg = window.TStore.loadSettings();
    if (!cfg.bluetoothKeepalive || isMuted) return;
    try {
      const Ctx = window.AudioContext || window.webkitAudioContext;
      if (!Ctx) return;
      if (!audioCtx) audioCtx = new Ctx();
      if (audioCtx.state !== "running") return;
      const osc = audioCtx.createOscillator();
      const gain = audioCtx.createGain();
      osc.frequency.value = 20;
      gain.gain.value = 0.0004;
      osc.connect(gain);
      gain.connect(audioCtx.destination);
      osc.start();
      osc.stop(audioCtx.currentTime + 0.15);
    } catch (_) {}
  }, 240_000);

  // Female voice selection
  function pickFemaleVoice(voices, preferredName) {
    if (!voices.length) return null;
    if (preferredName) {
      const exact = voices.find((v) => v.name === preferredName);
      if (exact) return exact;
    }
    return (
      voices.find((v) => /neerja/i.test(v.name)) ||
      voices.find((v) => /en[-_]IN/i.test(v.lang) && /female|heera|kalpana|rhea/i.test(v.name)) ||
      voices.find((v) => /google uk english female|aria|ava|sonia|samantha|zira|female/i.test(v.name)) ||
      voices.find((v) => /en[-_]IN/i.test(v.lang)) ||
      voices.find((v) => /^en/i.test(v.lang)) ||
      voices[0]
    );
  }

  function populateVoiceList() {
    if (!("speechSynthesis" in window)) return;
    const voices = window.speechSynthesis.getVoices() || [];
    const cfg = window.TStore.loadSettings();
    voiceSelect.innerHTML = "";
    const autoOpt = document.createElement("option");
    autoOpt.value = "";
    autoOpt.textContent = "Auto (Best Female English Voice)";
    voiceSelect.appendChild(autoOpt);

    voices
      .filter((v) => /^en/i.test(v.lang))
      .forEach((v) => {
        const opt = document.createElement("option");
        opt.value = v.name;
        opt.textContent = `${v.name} (${v.lang})`;
        voiceSelect.appendChild(opt);
      });
    voiceSelect.value = cfg.ttsVoiceName || "";
  }
  if ("speechSynthesis" in window) {
    populateVoiceList();
    window.speechSynthesis.onvoiceschanged = populateVoiceList;
  }

  function escapeRegex(s) {
    return String(s || "").replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  }

  function matchWakePhrase(transcript, configuredWake) {
    const raw = String(transcript || "").trim();
    const wake = String(configuredWake || "hey t").trim().toLowerCase();
    if (!raw || !wake) return { matched: false, command: "" };

    const words = wake.split(/\s+/).filter(Boolean);
    const patterns = [];

    const exactPattern = words.map(escapeRegex).join("[,\\s]+");
    patterns.push(exactPattern);

    if (words.length >= 2 && /^(hey|ok|okay|hi)$/i.test(words[0])) {
      const tailWords = words.slice(1);
      const tailPattern = tailWords.map(escapeRegex).join("[,\\s]+");
      patterns.push(`(?:hey|ok|okay|hi)[,\\s]+${tailPattern}`);
      if (tailWords.length === 1 && tailWords[0] === "t") {
        patterns.push(`(?:hey|ok|okay|hi)[,\\s]+(?:t|tea|tee|ti)`);
      }
    } else if (words.length === 1 && words[0] === "t") {
      patterns.push(`(?:hey|ok|okay|hi)[,\\s]+(?:t|tea|tee|ti)`);
      patterns.push(`(?:t|tea|tee|ti)`);
    }

    const combined = new RegExp(`\\b(?:${patterns.join("|")})\\b[,:\\s]*`, "i");
    const m = raw.match(combined);
    if (!m || m.index === undefined) return { matched: false, command: "" };
    return {
      matched: true,
      command: raw.slice(m.index + m[0].length).trim(),
    };
  }

  function pauseSpeechRec() {
    if (recognition && isRecActive) {
      try {
        recognition.abort();
      } catch (_) {}
    }
  }

  function resumeSpeechRec() {
    if (
      recognition &&
      !micBlocked &&
      !isRecActive &&
      !isMuted &&
      !isSpeaking &&
      settingsModal.classList.contains("hidden")
    ) {
      try {
        recognition.start();
      } catch (_) {}
    }
  }

  function idlePromptText() {
    const phrase = window.TStore.loadSettings().wakePhrase || "hey t";
    return `Listening for "${phrase}"...`;
  }

  function speakText(text) {
    const cleaned = String(text || "").trim();
    if (!cleaned || isMuted || !("speechSynthesis" in window)) {
      isSpeaking = false;
      setStatus("idle", idlePromptText());
      resumeSpeechRec();
      return;
    }

    const cfg = window.TStore.loadSettings();
    isSpeaking = true;
    pauseSpeechRec();
    setStatus("speaking", "T");

    try {
      window.speechSynthesis.cancel();
      const utter = new SpeechSynthesisUtterance(cleaned);
      const voice = pickFemaleVoice(window.speechSynthesis.getVoices() || [], cfg.ttsVoiceName);
      if (voice) utter.voice = voice;
      utter.rate = Math.max(0.75, Math.min(1.5, Number(cfg.ttsRate) || 1.05));
      utter.pitch = 1.02;
      utter.onend = () => {
        isSpeaking = false;
        setStatus("idle", idlePromptText());
        resumeSpeechRec();
      };
      utter.onerror = () => {
        isSpeaking = false;
        setStatus("idle", idlePromptText());
        resumeSpeechRec();
      };
      window.speechSynthesis.speak(utter);
    } catch (_) {
      isSpeaking = false;
      setStatus("idle", idlePromptText());
      resumeSpeechRec();
    }
  }

  // Active timers strip
  function formatRemaining(ms) {
    const total = Math.max(0, Math.ceil(ms / 1000));
    const m = Math.floor(total / 60);
    const s = total % 60;
    return `${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}`;
  }

  function renderTimers() {
    const now = Date.now();
    timerStrip.innerHTML = "";
    activeTimers.forEach((tm) => {
      const pill = document.createElement("span");
      pill.className = "timer-pill";
      pill.innerHTML = `<span>${tm.label} · ${formatRemaining(tm.endAt - now)}</span>`;
      const cancel = document.createElement("button");
      cancel.textContent = "×";
      cancel.onclick = () => {
        activeTimers = activeTimers.filter((x) => x.id !== tm.id);
        renderTimers();
      };
      pill.appendChild(cancel);
      timerStrip.appendChild(pill);
    });
  }

  function startTimer(seconds, label = "Timer") {
    const id = Date.now() + Math.random();
    activeTimers.push({ id, label, endAt: Date.now() + seconds * 1000 });
    renderTimers();
  }

  setInterval(() => {
    const now = Date.now();
    const expired = activeTimers.filter((t) => t.endAt <= now);
    if (expired.length) {
      activeTimers = activeTimers.filter((t) => t.endAt > now);
      expired.forEach((t) => {
        playChime();
        const msg = `Timer finished: ${t.label}.`;
        replyEl.textContent = msg;
        speakText(msg);
      });
    }
    if (activeTimers.length || timerStrip.children.length) renderTimers();
  }, 1000);

  // Reminder poller (every 10 seconds)
  setInterval(() => {
    const due = window.TStore.getDueReminders(Date.now());
    due.forEach((rem) => {
      window.TStore.markReminderFired(rem.id);
      playChime();
      const msg = `Reminder: ${rem.text}`;
      replyEl.textContent = msg;
      speakText(msg);
    });
  }, 10_000);

  // Device status pills
  async function refreshDevicePills() {
    const cfg = window.TStore.loadSettings();
    pillTab.dataset.state = navigator.onLine ? "online" : "offline";
    pillPhone.dataset.state = cfg.phoneUrl ? "offline" : "unconfigured";

    if (!cfg.laptopUrl) {
      pillLaptop.dataset.state = "unconfigured";
      return;
    }
    const base = cfg.laptopUrl.replace(/\/+$/, "").replace(/\/task$/, "");
    try {
      const res = await window.TTools.fetchWithTimeout(`${base}/health`, {}, 2200);
      pillLaptop.dataset.state = res.ok ? "online" : "offline";
    } catch (_) {
      pillLaptop.dataset.state = "offline";
    }
  }
  refreshDevicePills();
  setInterval(refreshDevicePills, 30_000);

  // Main prompt handler
  async function handlePrompt(text) {
    const cleaned = String(text || "").trim();
    if (!cleaned) return;
    setStatus("thinking", `You: "${cleaned}"`);
    replyEl.textContent = "";

    const reply = await window.TBrain.ask(cleaned, { startTimer });
    replyEl.textContent = reply;
    speakText(reply);
  }

  // Continuous dynamic wake-word listener
  const SpeechRec = window.SpeechRecognition || window.webkitSpeechRecognition;
  if (SpeechRec) {
    recognition = new SpeechRec();
    recognition.continuous = true;
    recognition.interimResults = false;
    recognition.lang = "en-IN";

    recognition.onstart = () => {
      isRecActive = true;
      micBlocked = false;
    };

    recognition.onerror = (event) => {
      const err = event?.error || "";
      if (err === "not-allowed" || err === "service-not-allowed") {
        micBlocked = true;
        isRecActive = false;
        setStatus("idle", "Mic permission blocked — allow microphone in Chrome");
      }
      // Transient errors (no-speech, aborted, network) restart cleanly in onend
    };

    recognition.onresult = (event) => {
      if (isSpeaking || isMuted || !settingsModal.classList.contains("hidden")) return;
      const transcript = event.results[event.results.length - 1][0].transcript.trim();
      if (!transcript) return;

      const wakeCfg = window.TStore.loadSettings().wakePhrase || "hey t";
      const { matched, command } = matchWakePhrase(transcript, wakeCfg);

      if (uiState === "listening") {
        handlePrompt(matched && command ? command : transcript);
        return;
      }

      if (matched) {
        if (heardTimer) {
          clearTimeout(heardTimer);
          heardTimer = null;
        }
        if (command) {
          handlePrompt(command);
        } else {
          setStatus("listening", "Listening...");
        }
      } else {
        statusEl.textContent = `Heard: "${transcript}"`;
        if (heardTimer) clearTimeout(heardTimer);
        heardTimer = setTimeout(() => {
          if (uiState === "idle") statusEl.textContent = idlePromptText();
        }, 2500);
      }
    };

    recognition.onend = () => {
      isRecActive = false;
      if (!micBlocked && !isSpeaking && !isMuted && settingsModal.classList.contains("hidden")) {
        setTimeout(resumeSpeechRec, 450);
      }
    };

    try {
      recognition.start();
    } catch (_) {}
  } else {
    statusEl.textContent = "Tap orb to speak or type below";
  }

  // Tap orb push-to-talk (Groq Whisper fallback when Web Speech API is absent)
  orbBtn.addEventListener("click", async () => {
    // Unlock audio context on first tap (required on Android Chrome)
    try {
      const Ctx = window.AudioContext || window.webkitAudioContext;
      if (Ctx) {
        if (!audioCtx) audioCtx = new Ctx();
        if (audioCtx.state === "suspended") audioCtx.resume();
      }
    } catch (_) {}

    if (recognition && !isMuted) {
      setStatus("listening", "Listening...");
      resumeSpeechRec();
      return;
    }

    if (mediaRecorder && mediaRecorder.state === "recording") {
      mediaRecorder.stop();
      return;
    }

    if (navigator.mediaDevices?.getUserMedia) {
      try {
        const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
        const chunks = [];
        mediaRecorder = new MediaRecorder(stream);
        mediaRecorder.ondataavailable = (e) => chunks.push(e.data);
        mediaRecorder.onstop = async () => {
          stream.getTracks().forEach((tr) => tr.stop());
          setStatus("thinking", "Transcribing...");
          try {
            const transcript = await window.TBrain.transcribeWithGroq(
              new Blob(chunks, { type: "audio/webm" })
            );
            if (transcript) {
              await handlePrompt(transcript);
            } else {
              setStatus("idle", "No speech detected");
            }
          } catch (exc) {
            replyEl.textContent = exc.message || "Transcription unavailable.";
            setStatus("idle", idlePromptText());
          }
        };
        mediaRecorder.start();
        setStatus("listening", "Recording... tap orb to send");
      } catch (_) {
        cmdInput.focus();
      }
    } else {
      cmdInput.focus();
    }
  });

  cmdForm.addEventListener("submit", (e) => {
    e.preventDefault();
    const val = cmdInput.value.trim();
    if (!val) return;
    cmdInput.value = "";
    handlePrompt(val);
  });

  muteBtn.addEventListener("click", () => {
    isMuted = !isMuted;
    muteBtn.textContent = isMuted ? "Voice Off" : "Voice On";
    muteBtn.classList.toggle("active", isMuted);
    if (isMuted) {
      pauseSpeechRec();
      window.speechSynthesis?.cancel();
    } else {
      resumeSpeechRec();
    }
  });

  fsBtn.addEventListener("click", () => {
    if (!document.fullscreenElement) {
      document.documentElement.requestFullscreen?.().catch(() => {});
    } else {
      document.exitFullscreen?.().catch(() => {});
    }
  });

  // Settings modal wiring
  function fillSettingsForm() {
    const cfg = window.TStore.loadSettings();
    document.getElementById("cfgProvider").value = cfg.provider || "auto";
    document.getElementById("cfgGeminiKey").value = cfg.geminiApiKey || "";
    document.getElementById("cfgGroqKey").value = cfg.groqApiKey || "";
    document.getElementById("cfgGroqModel").value = cfg.groqModel || "openai/gpt-oss-120b";
    document.getElementById("cfgWake").value = cfg.wakePhrase || "hey t";
    document.getElementById("cfgRate").value = cfg.ttsRate || 1.05;
    document.getElementById("cfgKeepalive").checked = Boolean(cfg.bluetoothKeepalive);
    document.getElementById("cfgPhoneUrl").value = cfg.phoneUrl || "";
    document.getElementById("cfgPhoneToken").value = cfg.phoneAuthToken || "";
    document.getElementById("cfgLaptopUrl").value = cfg.laptopUrl || "";
    document.getElementById("cfgLaptopToken").value = cfg.laptopAuthToken || "";
    populateVoiceList();
  }

  function openSettings() {
    pauseSpeechRec();
    fillSettingsForm();
    settingsModal.classList.remove("hidden");
  }

  function closeSettings() {
    settingsModal.classList.add("hidden");
    resumeSpeechRec();
  }

  settingsBtn.addEventListener("click", openSettings);
  closeSettingsBtn.addEventListener("click", closeSettings);
  settingsModal.addEventListener("click", (e) => {
    if (e.target === settingsModal) closeSettings();
  });

  saveSettingsBtn.addEventListener("click", () => {
    window.TStore.saveSettings({
      provider: document.getElementById("cfgProvider").value,
      geminiApiKey: document.getElementById("cfgGeminiKey").value.trim(),
      groqApiKey: document.getElementById("cfgGroqKey").value.trim(),
      groqModel: document.getElementById("cfgGroqModel").value.trim() || "openai/gpt-oss-120b",
      wakePhrase: document.getElementById("cfgWake").value.trim() || "hey t",
      ttsVoiceName: voiceSelect.value,
      ttsRate: Number(document.getElementById("cfgRate").value) || 1.05,
      bluetoothKeepalive: document.getElementById("cfgKeepalive").checked,
      phoneUrl: document.getElementById("cfgPhoneUrl").value.trim(),
      phoneAuthToken: document.getElementById("cfgPhoneToken").value.trim(),
      laptopUrl: document.getElementById("cfgLaptopUrl").value.trim(),
      laptopAuthToken: document.getElementById("cfgLaptopToken").value.trim(),
    });
    updateOnlineDot();
    refreshDevicePills();
    if (uiState === "idle") statusEl.textContent = idlePromptText();
    replyEl.textContent = "Settings saved locally on this device.";
    closeSettings();
  });

  testVoiceBtn.addEventListener("click", () => {
    window.TStore.saveSettings({
      ttsVoiceName: voiceSelect.value,
      ttsRate: Number(document.getElementById("cfgRate").value) || 1.05,
    });
    speakText("Hi, I am T, your personal AI assistant.");
  });

  clearHistoryBtn.addEventListener("click", () => {
    window.TStore.clearHistory();
    replyEl.textContent = "Conversation history cleared.";
  });

  exportJsonBtn.addEventListener("click", () => {
    jsonBox.value = JSON.stringify(window.TStore.loadSettings(), null, 2);
  });

  importJsonBtn.addEventListener("click", () => {
    try {
      const parsed = JSON.parse(jsonBox.value.trim());
      if (!parsed || typeof parsed !== "object") throw new Error("Invalid JSON");
      window.TStore.saveSettings(parsed);
      fillSettingsForm();
      updateOnlineDot();
      refreshDevicePills();
      replyEl.textContent = "Imported settings JSON.";
    } catch (_) {
      alert("Please paste valid settings JSON into the box first.");
    }
  });

  // Gentle onboarding prompt if no keys are saved yet
  const initialCfg = window.TStore.loadSettings();
  if (!initialCfg.geminiApiKey && !initialCfg.groqApiKey) {
    replyEl.textContent = "Tap the gear icon (top right) to add your Gemini or Groq API key.";
  } else {
    statusEl.textContent = idlePromptText();
  }
})();
