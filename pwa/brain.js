/* Client-side multi-provider LLM router (Gemini + Groq fallback + Groq Whisper STT) for T PWA */
(() => {
  const BASE_SYSTEM_PROMPT =
    "You are T, a sharp, concise personal AI running on a dedicated smart display. " +
    "You have a calm, helpful female persona. Answer general questions directly, and use your " +
    "tools whenever the user asks to act on the tablet, phone, or laptop. " +
    "Keep spoken responses concise (1 to 2 short sentences) unless detailed output is requested. " +
    "You can call or message ANYONE—never ask for contact numbers or file paths upfront; pass whatever " +
    "name, number, Instagram handle, app, or command the user mentions directly to the appropriate tool. " +
    "Use open_app whenever asked to open an app on the tablet (like Spotify, YouTube, Instagram, WhatsApp, or Settings), " +
    "and play_media when asked to play a song or music (passing service='spotify' if the user mentions Spotify). " +
    "Default messaging platform to 'whatsapp' unless 'sms' or 'instagram' is specified. " +
    "If the phone or laptop is asleep or offline, report it calmly without technical jargon and offer " +
    "to queue the task using queue_offline_task.";

  function buildSystemPrompt() {
    const facts = window.TStore.listFacts(12);
    if (!facts.length) return BASE_SYSTEM_PROMPT;
    const summary = facts.map((f) => `${f.key}=${f.value}`).join("; ");
    return `${BASE_SYSTEM_PROMPT}\nKnown user facts: ${summary}`;
  }

  function toGeminiDeclarations() {
    return window.TTools.TOOL_SCHEMAS.map((t) => ({
      name: t.name,
      description: t.description,
      parameters: {
        type: "OBJECT",
        properties: Object.fromEntries(
          Object.entries(t.parameters.properties || {}).map(([k, v]) => [
            k,
            { type: String(v.type || "string").toUpperCase(), description: v.description || "" },
          ])
        ),
        required: t.parameters.required || [],
      },
    }));
  }

  function toOpenAiTools() {
    return window.TTools.TOOL_SCHEMAS.map((t) => ({
      type: "function",
      function: {
        name: t.name,
        description: t.description,
        parameters: t.parameters,
      },
    }));
  }

  async function askGemini(userText, systemPrompt, cfg, hooks) {
    const model = cfg.geminiModel || "gemini-2.5-flash";
    const url = `https://generativelanguage.googleapis.com/v1beta/models/${encodeURIComponent(model)}:generateContent?key=${encodeURIComponent(cfg.geminiApiKey)}`;

    const contents = window.TStore.getHistory(14).map((m) => ({
      role: m.role === "assistant" ? "model" : "user",
      parts: [{ text: m.content }],
    }));
    contents.push({ role: "user", parts: [{ text: userText }] });

    const tools = [{ functionDeclarations: toGeminiDeclarations() }];

    for (let step = 0; step < 4; step++) {
      const res = await window.TTools.fetchWithTimeout(
        url,
        {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            systemInstruction: { parts: [{ text: systemPrompt }] },
            contents,
            tools,
            generationConfig: { temperature: 0.3 },
          }),
        },
        10000
      );

      if (!res.ok) {
        const errText = await res.text();
        throw new Error(`Gemini HTTP ${res.status}: ${errText.slice(0, 140)}`);
      }

      const data = await res.json();
      const cand = data.candidates?.[0]?.content;
      if (!cand || !Array.isArray(cand.parts)) {
        return "Done.";
      }

      const fnCalls = cand.parts.filter((p) => p.functionCall);
      if (!fnCalls.length) {
        return cand.parts.map((p) => p.text || "").join(" ").trim() || "Done.";
      }

      contents.push(cand);
      const responseParts = [];
      for (const part of fnCalls) {
        const { name, args } = part.functionCall;
        let result;
        try {
          result = await window.TTools.executeTool(name, args || {}, hooks);
        } catch (exc) {
          result = `Tool error: ${exc.message || exc}`;
        }
        responseParts.push({
          functionResponse: {
            name,
            response: { result: String(result) },
          },
        });
      }
      contents.push({ role: "user", parts: responseParts });
    }
    return "Done.";
  }

  async function askGroq(userText, systemPrompt, cfg, hooks) {
    const model = cfg.groqModel || "openai/gpt-oss-120b";
    const url = "https://api.groq.com/openai/v1/chat/completions";
    const messages = [{ role: "system", content: systemPrompt }];
    for (const m of window.TStore.getHistory(14)) {
      messages.push({ role: m.role, content: m.content });
    }
    messages.push({ role: "user", content: userText });

    const tools = toOpenAiTools();

    for (let step = 0; step < 4; step++) {
      const res = await window.TTools.fetchWithTimeout(
        url,
        {
          method: "POST",
          headers: {
            Authorization: `Bearer ${cfg.groqApiKey}`,
            "Content-Type": "application/json",
          },
          body: JSON.stringify({
            model,
            messages,
            tools,
            tool_choice: "auto",
            temperature: 0.3,
          }),
        },
        15000
      );

      if (!res.ok) {
        const errText = await res.text();
        throw new Error(`Groq HTTP ${res.status}: ${errText.slice(0, 140)}`);
      }

      const data = await res.json();
      const msg = data.choices?.[0]?.message;
      if (!msg) return "Done.";

      const calls = msg.tool_calls || [];
      if (!calls.length) {
        return String(msg.content || "Done.").trim();
      }

      messages.push(msg);
      for (const call of calls) {
        const fnName = call.function?.name || "";
        let parsedArgs = {};
        try {
          parsedArgs = JSON.parse(call.function?.arguments || "{}");
        } catch (_) {}
        let result;
        try {
          result = await window.TTools.executeTool(fnName, parsedArgs, hooks);
        } catch (exc) {
          result = `Tool error: ${exc.message || exc}`;
        }
        messages.push({
          role: "tool",
          tool_call_id: call.id || fnName,
          content: String(result),
        });
      }
    }
    return "Done.";
  }

  async function ask(userText, hooks = {}) {
    const prompt = String(userText || "").trim();
    if (!prompt) return "I didn't catch that. Could you repeat?";

    const cfg = window.TStore.loadSettings();
    const hasGemini = Boolean(String(cfg.geminiApiKey || "").trim());
    const hasGroq = Boolean(String(cfg.groqApiKey || "").trim());

    if (!hasGemini && !hasGroq) {
      return "Please tap the gear icon in the top-right corner and add your Gemini or Groq API key to wake me up.";
    }

    const systemPrompt = buildSystemPrompt();
    const order =
      cfg.provider === "groq"
        ? ["groq", "gemini"]
        : cfg.provider === "gemini"
        ? ["gemini", "groq"]
        : ["gemini", "groq"];

    let reply = "";
    let lastError = null;
    for (const engine of order) {
      try {
        if (engine === "gemini" && hasGemini) {
          reply = await askGemini(prompt, systemPrompt, cfg, hooks);
          break;
        }
        if (engine === "groq" && hasGroq) {
          reply = await askGroq(prompt, systemPrompt, cfg, hooks);
          break;
        }
      } catch (exc) {
        lastError = exc;
      }
    }

    if (!reply) {
      reply = lastError
        ? `I ran into a connection issue (${lastError.message || lastError}). Please try again.`
        : "Done.";
    }

    window.TStore.addMessage("user", prompt);
    window.TStore.addMessage("assistant", reply);
    return reply;
  }

  async function transcribeWithGroq(audioBlob, cfgOverride) {
    const cfg = cfgOverride || window.TStore.loadSettings();
    if (!String(cfg.groqApiKey || "").trim()) {
      throw new Error("Add your Groq API key in Settings for voice recording fallback.");
    }
    const fd = new FormData();
    fd.append("file", audioBlob, "voice.webm");
    fd.append("model", cfg.groqSttModel || "whisper-large-v3-turbo");
    fd.append("language", "en");

    const res = await window.TTools.fetchWithTimeout(
      "https://api.groq.com/openai/v1/audio/transcriptions",
      {
        method: "POST",
        headers: { Authorization: `Bearer ${cfg.groqApiKey}` },
        body: fd,
      },
      20000
    );
    if (!res.ok) {
      throw new Error(`Groq STT HTTP ${res.status}`);
    }
    const data = await res.json();
    return String(data.text || "").trim();
  }

  window.TBrain = { ask, transcribeWithGroq };
})();
