(() => {
  const canvas = document.getElementById("orbCanvas");
  const ctx = canvas.getContext("2d");
  const statusEl = document.getElementById("statusText");
  const replyEl = document.getElementById("replyText");
  const connDot = document.getElementById("connDot");
  const orbBtn = document.getElementById("orbBtn");
  const cmdForm = document.getElementById("cmdForm");
  const cmdInput = document.getElementById("cmdInput");
  const muteBtn = document.getElementById("muteBtn");
  const fsBtn = document.getElementById("fsBtn");

  const pillTab = document.getElementById("pillTab");
  const pillPhone = document.getElementById("pillPhone");
  const pillLaptop = document.getElementById("pillLaptop");

  let orbState = "idle"; // idle | listening | thinking | speaking
  let isMuted = false;
  let audioLevel = 0;
  let ws = null;
  let reconnectDelay = 1000;
  let recognition = null;
  let isSpeakingAudio = false;
  let currentAudio = null;

  // Web Audio analyser for live orb pulse when T speaks
  let audioCtx = null;
  let analyser = null;
  let freqData = null;

  const STATE_COLORS = {
    idle: [56, 189, 248],      // Cyan
    listening: [34, 197, 94],  // Emerald
    thinking: [168, 85, 247],  // Violet
    speaking: [14, 165, 233],  // Electric Sky
  };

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

  async function refreshStatus() {
    try {
      const res = await fetch("/api/status");
      if (!res.ok) return;
      const data = await res.json();
      const d = data.devices || {};
      pillTab.dataset.state = d.tab || "online";
      pillPhone.dataset.state = d.phone || "offline";
      pillLaptop.dataset.state = d.laptop || "offline";
    } catch (_) {
      // keep previous status cleanly
    }
  }
  refreshStatus();
  setInterval(refreshStatus, 30000);

  function setStatus(nextState, label) {
    orbState = nextState;
    if (label !== undefined) statusEl.textContent = label;
  }

  function pauseSpeechRec() {
    if (recognition) {
      try {
        recognition.abort();
      } catch (_) {}
    }
  }

  function resumeSpeechRec() {
    if (recognition && !isMuted && !isSpeakingAudio) {
      try {
        recognition.start();
      } catch (_) {}
    }
  }

  function speakBrowserFallback(text) {
    if (!text || isMuted || !("speechSynthesis" in window)) {
      isSpeakingAudio = false;
      setStatus("idle", 'Listening for "Hey T"...');
      resumeSpeechRec();
      return;
    }

    isSpeakingAudio = true;
    pauseSpeechRec();
    try {
      window.speechSynthesis.cancel();
      const utter = new SpeechSynthesisUtterance(text);
      const voices = window.speechSynthesis.getVoices() || [];
      const femaleVoice =
        voices.find((v) =>
          /neerja|female|aria|ava|sonia|samantha|zira|google uk english female/i.test(v.name)
        ) || voices.find((v) => /^en/i.test(v.lang));
      if (femaleVoice) utter.voice = femaleVoice;
      utter.rate = 1.05;
      utter.onend = () => {
        isSpeakingAudio = false;
        setStatus("idle", 'Listening for "Hey T"...');
        resumeSpeechRec();
      };
      utter.onerror = () => {
        isSpeakingAudio = false;
        setStatus("idle", 'Listening for "Hey T"...');
        resumeSpeechRec();
      };
      window.speechSynthesis.speak(utter);
    } catch (_) {
      isSpeakingAudio = false;
      setStatus("idle", 'Listening for "Hey T"...');
      resumeSpeechRec();
    }
  }

  function playReplyAudio(b64, fallbackText = "") {
    if (isMuted) {
      isSpeakingAudio = false;
      setStatus("idle", 'Listening for "Hey T"...');
      resumeSpeechRec();
      return;
    }
    if (!b64) {
      speakBrowserFallback(fallbackText);
      return;
    }

    if (currentAudio) {
      currentAudio.pause();
      currentAudio = null;
    }

    isSpeakingAudio = true;
    pauseSpeechRec();

    const audio = new Audio("data:audio/mp3;base64," + b64);
    currentAudio = audio;

    try {
      const Ctx = window.AudioContext || window.webkitAudioContext;
      if (Ctx) {
        if (!audioCtx) audioCtx = new Ctx();
        if (audioCtx.state === "suspended") audioCtx.resume();
        const src = audioCtx.createMediaElementSource(audio);
        analyser = audioCtx.createAnalyser();
        analyser.fftSize = 64;
        freqData = new Uint8Array(analyser.frequencyBinCount);
        src.connect(analyser);
        analyser.connect(audioCtx.destination);
      }
    } catch (_) {
      analyser = null;
    }

    audio.onended = () => {
      isSpeakingAudio = false;
      audioLevel = 0;
      setStatus("idle", 'Listening for "Hey T"...');
      resumeSpeechRec();
    };
    audio.onerror = () => {
      isSpeakingAudio = false;
      audioLevel = 0;
      setStatus("idle", 'Listening for "Hey T"...');
      resumeSpeechRec();
    };

    audio.play().catch(() => {
      isSpeakingAudio = false;
      setStatus("idle", "Tap orb or type a command");
    });
  }

  function sendCommand(text) {
    const cleaned = (text || "").trim();
    if (!cleaned) return;
    if (ws && ws.readyState === WebSocket.OPEN) {
      ws.send(JSON.stringify({ text: cleaned }));
    } else {
      fetch("/api/chat", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ text: cleaned }),
      })
        .then((r) => r.json())
        .then((msg) => {
          replyEl.textContent = msg.reply || "Done.";
          setStatus("speaking", "T");
          playReplyAudio(msg.audio || "", msg.reply || "");
        })
        .catch(() => setStatus("idle", "Connection offline"));
    }
  }

  function connectWebSocket() {
    const proto = location.protocol === "https:" ? "wss" : "ws";
    ws = new WebSocket(`${proto}://${location.host}/ws`);

    ws.onopen = () => {
      connDot.className = "conn-dot online";
      reconnectDelay = 1000;
    };

    ws.onmessage = (event) => {
      const msg = JSON.parse(event.data);
      if (msg.state === "thinking") {
        setStatus("thinking", `You: "${msg.transcript}"`);
      } else if (msg.state === "speaking" || msg.state === "reminder") {
        replyEl.textContent = msg.reply || "";
        setStatus("speaking", msg.state === "reminder" ? "Reminder" : "T");
        playReplyAudio(msg.audio || "", msg.reply || "");
      }
    };

    ws.onclose = () => {
      connDot.className = "conn-dot offline";
      setTimeout(connectWebSocket, reconnectDelay);
      reconnectDelay = Math.min(reconnectDelay * 1.5, 10000);
    };

    ws.onerror = () => {
      connDot.className = "conn-dot offline";
    };
  }
  connectWebSocket();

  // Continuous wake-word listener ("Hey T") via Web Speech API
  const SpeechRec = window.SpeechRecognition || window.webkitSpeechRecognition;
  if (SpeechRec) {
    recognition = new SpeechRec();
    recognition.continuous = true;
    recognition.interimResults = false;
    recognition.lang = "en-IN";

    recognition.onresult = (event) => {
      if (isSpeakingAudio || isMuted) return;
      const transcript = event.results[event.results.length - 1][0].transcript.trim();
      const lower = transcript.toLowerCase();
      const wakeHit = /^(hey\s+(t|tea|tee)|ok\s+(t|tea|tee)|t[,:\s])/i.test(lower);
      if (wakeHit || orbState === "listening") {
        const cleaned = transcript
          .replace(/^(hey\s+(t|tea|tee)|ok\s+(t|tea|tee)|t)[,:\s]*/i, "")
          .trim();
        if (cleaned) {
          setStatus("thinking", `You: "${cleaned}"`);
          sendCommand(cleaned);
        } else {
          setStatus("listening", "Listening...");
        }
      }
    };

    recognition.onend = () => {
      if (!isSpeakingAudio && !isMuted) {
        setTimeout(resumeSpeechRec, 250);
      }
    };

    try {
      recognition.start();
    } catch (_) {}
  } else {
    statusEl.textContent = "Tap orb to speak or type below";
  }

  // Tap-to-talk (Groq Whisper fallback or immediate listening mode)
  let mediaRecorder = null;
  orbBtn.addEventListener("click", async () => {
    if (recognition && !isMuted) {
      setStatus("listening", "Listening...");
      resumeSpeechRec();
      return;
    }
    if (mediaRecorder && mediaRecorder.state === "recording") {
      mediaRecorder.stop();
      return;
    }
    if (navigator.mediaDevices && navigator.mediaDevices.getUserMedia) {
      try {
        const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
        const chunks = [];
        mediaRecorder = new MediaRecorder(stream);
        mediaRecorder.ondataavailable = (e) => chunks.push(e.data);
        mediaRecorder.onstop = async () => {
          stream.getTracks().forEach((t) => t.stop());
          setStatus("thinking", "Transcribing...");
          const blob = new Blob(chunks, { type: "audio/webm" });
          const fd = new FormData();
          fd.append("file", blob, "voice.webm");
          try {
            const res = await fetch("/api/stt", { method: "POST", body: fd });
            const data = await res.json();
            if (data.transcript) {
              sendCommand(data.transcript);
            } else {
              setStatus("idle", "No speech detected");
            }
          } catch (_) {
            setStatus("idle", "STT unavailable");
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
    setStatus("thinking", `You: "${val}"`);
    sendCommand(val);
  });

  muteBtn.addEventListener("click", () => {
    isMuted = !isMuted;
    muteBtn.textContent = isMuted ? "Voice Off" : "Voice On";
    muteBtn.classList.toggle("active", isMuted);
    if (isMuted) {
      pauseSpeechRec();
      if (currentAudio) currentAudio.pause();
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

  // Lightweight 60fps Holographic Orb Renderer (Canvas 2D)
  const particles = Array.from({ length: 28 }, (_, i) => ({
    angle: (Math.PI * 2 * i) / 28,
    radiusOffset: (i % 3) * 14 - 14,
    speed: (i % 2 === 0 ? 1 : -1) * (0.004 + (i % 5) * 0.0015),
    size: 1.5 + (i % 3) * 0.8,
  }));

  let t = 0;
  function drawOrb() {
    if (analyser && freqData && isSpeakingAudio) {
      analyser.getByteFrequencyData(freqData);
      let sum = 0;
      for (let i = 0; i < freqData.length; i++) sum += freqData[i];
      audioLevel = sum / (freqData.length * 255);
    } else {
      audioLevel *= 0.9;
    }

    const w = canvas.width;
    const h = canvas.height;
    const cx = w / 2;
    const cy = h / 2;
    ctx.clearRect(0, 0, w, h);

    const speedMul = orbState === "thinking" ? 2.4 : orbState === "speaking" ? 1.8 : 1.0;
    t += 0.018 * speedMul;

    const [r, g, b] = STATE_COLORS[orbState] || STATE_COLORS.idle;
    const baseR = 122 + Math.sin(t * 2) * 5 + audioLevel * 34;

    // Soft bloom layers
    const grad = ctx.createRadialGradient(cx, cy, baseR * 0.15, cx, cy, baseR + 95);
    grad.addColorStop(0, `rgba(${r}, ${g}, ${b}, 0.28)`);
    grad.addColorStop(0.55, `rgba(${r}, ${g}, ${b}, 0.10)`);
    grad.addColorStop(1, `rgba(${r}, ${g}, ${b}, 0)`);
    ctx.fillStyle = grad;
    ctx.beginPath();
    ctx.arc(cx, cy, baseR + 95, 0, Math.PI * 2);
    ctx.fill();

    // Outer segmented HUD ring
    ctx.save();
    ctx.translate(cx, cy);
    ctx.rotate(t * 0.45);
    ctx.strokeStyle = `rgba(${r}, ${g}, ${b}, 0.42)`;
    ctx.lineWidth = 2.2;
    for (let i = 0; i < 6; i++) {
      const start = (i * Math.PI) / 3 + 0.12;
      const end = ((i + 1) * Math.PI) / 3 - 0.18;
      ctx.beginPath();
      ctx.arc(0, 0, baseR + 34, start, end);
      ctx.stroke();
    }
    ctx.restore();

    // Counter-rotating inner energy arc ring
    ctx.save();
    ctx.translate(cx, cy);
    ctx.rotate(-t * 0.7);
    ctx.strokeStyle = `rgba(${r}, ${g}, ${b}, 0.72)`;
    ctx.lineWidth = 3.2;
    for (let i = 0; i < 4; i++) {
      const start = (i * Math.PI) / 2 + 0.2;
      const end = ((i + 1) * Math.PI) / 2 - 0.35;
      ctx.beginPath();
      ctx.arc(0, 0, baseR + 12, start, end);
      ctx.stroke();
    }
    ctx.restore();

    // Core harmonic circle
    ctx.beginPath();
    ctx.arc(cx, cy, baseR - 6, 0, Math.PI * 2);
    ctx.strokeStyle = `rgba(224, 242, 254, 0.85)`;
    ctx.lineWidth = 2.5;
    ctx.stroke();

    // Orbiting micro-particles
    for (const p of particles) {
      p.angle += p.speed * speedMul;
      const rad = baseR + 52 + p.radiusOffset + audioLevel * 18;
      const px = cx + Math.cos(p.angle) * rad;
      const py = cy + Math.sin(p.angle) * rad;
      ctx.beginPath();
      ctx.arc(px, py, p.size, 0, Math.PI * 2);
      ctx.fillStyle = `rgba(${r}, ${g}, ${b}, 0.65)`;
      ctx.fill();
    }

    requestAnimationFrame(drawOrb);
  }
  requestAnimationFrame(drawOrb);
})();
