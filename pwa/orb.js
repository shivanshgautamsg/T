/* Lightweight 60fps HTML5 2D Canvas holographic orb renderer for T PWA */
(() => {
  const STATE_COLORS = {
    idle: [56, 189, 248],      // Cyan
    listening: [34, 197, 94],  // Emerald
    thinking: [168, 85, 247],  // Violet
    speaking: [14, 165, 233],  // Electric Sky
  };

  function createOrbRenderer(canvas) {
    const ctx = canvas.getContext("2d");
    let state = "idle";
    let audioLevel = 0;
    let t = 0;
    let rafId = null;

    const particles = Array.from({ length: 28 }, (_, i) => ({
      angle: (Math.PI * 2 * i) / 28,
      radiusOffset: (i % 3) * 14 - 14,
      speed: (i % 2 === 0 ? 1 : -1) * (0.004 + (i % 5) * 0.0015),
      size: 1.5 + (i % 3) * 0.8,
    }));

    function draw() {
      const w = canvas.width;
      const h = canvas.height;
      const cx = w / 2;
      const cy = h / 2;
      ctx.clearRect(0, 0, w, h);

      const speedMul = state === "thinking" ? 2.4 : state === "speaking" ? 1.9 : 1.0;
      t += 0.018 * speedMul;

      if (state === "speaking") {
        // Gentle harmonic pulse even when using native SpeechSynthesis without Web Audio analyser
        const synthWave = (Math.sin(t * 7.2) * 0.5 + 0.5) * 0.45 + (Math.sin(t * 13.1) * 0.5 + 0.5) * 0.25;
        audioLevel = Math.max(audioLevel * 0.85, synthWave);
      } else {
        audioLevel *= 0.88;
      }

      const [r, g, b] = STATE_COLORS[state] || STATE_COLORS.idle;
      const baseR = 122 + Math.sin(t * 2) * 5 + audioLevel * 32;

      const grad = ctx.createRadialGradient(cx, cy, baseR * 0.15, cx, cy, baseR + 95);
      grad.addColorStop(0, `rgba(${r}, ${g}, ${b}, 0.28)`);
      grad.addColorStop(0.55, `rgba(${r}, ${g}, ${b}, 0.10)`);
      grad.addColorStop(1, `rgba(${r}, ${g}, ${b}, 0)`);
      ctx.fillStyle = grad;
      ctx.beginPath();
      ctx.arc(cx, cy, baseR + 95, 0, Math.PI * 2);
      ctx.fill();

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

      ctx.save();
      ctx.translate(cx, cy);
      ctx.rotate(-t * 0.7);
      ctx.strokeStyle = `rgba(${r}, ${g}, ${b}, 0.75)`;
      ctx.lineWidth = 3.2;
      for (let i = 0; i < 4; i++) {
        const start = (i * Math.PI) / 2 + 0.2;
        const end = ((i + 1) * Math.PI) / 2 - 0.35;
        ctx.beginPath();
        ctx.arc(0, 0, baseR + 12, start, end);
        ctx.stroke();
      }
      ctx.restore();

      ctx.beginPath();
      ctx.arc(cx, cy, baseR - 6, 0, Math.PI * 2);
      ctx.strokeStyle = "rgba(224, 242, 254, 0.85)";
      ctx.lineWidth = 2.5;
      ctx.stroke();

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

      rafId = requestAnimationFrame(draw);
    }

    rafId = requestAnimationFrame(draw);

    return {
      setState(next) {
        state = STATE_COLORS[next] ? next : "idle";
      },
      setAudioLevel(lvl) {
        audioLevel = Math.max(0, Math.min(1, Number(lvl) || 0));
      },
      stop() {
        if (rafId !== null) cancelAnimationFrame(rafId);
      },
    };
  }

  window.createOrbRenderer = createOrbRenderer;
})();
