/* ============================================================================
   PorsukRobot (ROB-24) — Web Arayuzu Istemci Kontrolcusu
   ============================================================================ */

(() => {
  "use strict";

  const ICON_LAN = `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M5 12.55a11 11 0 0 1 14.08 0"/><path d="M1.42 9a16 16 0 0 1 21.16 0"/><path d="M8.53 16.11a6 6 0 0 1 6.95 0"/><line x1="12" y1="20" x2="12.01" y2="20"/></svg>`;
  const ICON_CLOUD = `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M18 10h-1.26A8 8 0 1 0 9 20h9a5 5 0 0 0 0-10z"/></svg>`;

  const state = {
    authenticated: false,
    username: null,
    ws: null,
    wsConnected: false,
    reconnectTimer: null,
    reconnectDelayMs: 1000,
    robotConnected: false,
    simulatorActive: false,
    hadRobotConnection: false,
    seq: 1,
    speed: 200,
    pan: 90,
    tilt: 90,
    dockingActive: false,
    brakeOverride: false,
    streamEnabled: true,
    brakeActive: false,
    failsafeActive: false,
    activeDir: null,
    driveInterval: null,
    servoTimer: null,
    pendingServo: null,
    statsInterval: null,
    config: {
      drive: { slow: 115, normal: 200, min: 80, max: 230, pulse_ms: 450, repeat_ms: 220 },
      servo: { pan_min: 45, pan_center: 90, pan_max: 135, tilt_min: 55, tilt_center: 90, tilt_max: 120 },
      sensors: { warn_cm: 32, brake_cm: 22, max_display_cm: 100 },
      battery: { min_v: 6.6, warn_v: 7.1, max_v: 8.4 },
    },
  };

  const $ = (id) => document.getElementById(id);

  // --- Tema ---

  function initTheme() {
    const saved = localStorage.getItem("porsuk_theme") || "dark";
    applyTheme(saved);
  }

  function applyTheme(theme) {
    const t = theme === "light" ? "light" : "dark";
    document.documentElement.setAttribute("data-theme", t);
    localStorage.setItem("porsuk_theme", t);
    const meta = document.querySelector('meta[name="theme-color"]');
    if (meta) meta.setAttribute("content", t === "light" ? "#f1f5f9" : "#0b1120");
    $("icon-sun").classList.toggle("hidden", t !== "dark");
    $("icon-moon").classList.toggle("hidden", t !== "light");
  }

  // --- Otomatik Baglanti Modu Tespiti (Mod 1 LAN vs Mod 2 Bulut TLS) ---

  function updateConnectionModeBadge() {
    const isCloud = location.protocol === "https:";
    const label = isCloud ? "Mod 2 · Bulut (TLS)" : "Mod 1 · Yerel Ağ";
    const icon = isCloud ? ICON_CLOUD : ICON_LAN;

    $("login-mode-text").textContent = label;
    $("login-mode-icon").innerHTML = icon;
    $("conn-mode-label").textContent = label;
    $("conn-mode-icon").innerHTML = icon;
  }

  // --- Bildirimler & Gunluk ---

  function toast(message, kind = "info") {
    const region = $("toast-region");
    const el = document.createElement("div");
    el.className = `toast is-${kind}`;
    el.textContent = message;
    region.appendChild(el);
    setTimeout(() => {
      el.remove();
    }, 3200);
  }

  function addLog(line) {
    const el = $("event-log");
    const now = new Date().toLocaleTimeString("tr-TR", { hour12: false });
    const entry = `[${now}] ${line}`;
    const lines = el.textContent ? el.textContent.split("\n") : [];
    lines.unshift(entry);
    el.textContent = lines.slice(0, 60).join("\n");
  }

  // --- Gorunum Gecisi & Konfigurasyon ---

  function applyServerConfig(cfg) {
    if (!cfg) return;
    state.config = cfg;

    const d = cfg.drive;
    const speedSlider = $("speed-slider");
    speedSlider.min = d.min;
    speedSlider.max = d.max;
    setSpeed(d.normal);

    const s = cfg.servo;
    const panSlider = $("pan-slider");
    panSlider.min = s.pan_min;
    panSlider.max = s.pan_max;
    panSlider.value = s.pan_center;
    const tiltSlider = $("tilt-slider");
    tiltSlider.min = s.tilt_min;
    tiltSlider.max = s.tilt_max;
    tiltSlider.value = s.tilt_center;

    state.pan = s.pan_center;
    state.tilt = s.tilt_center;
    renderServoReadout();
  }

  function showLoginView() {
    state.authenticated = false;
    stopDrive(false);
    stopStatsPolling();
    closeWebSocket();
    stopVideoStream();
    $("app-view").classList.add("hidden");
    $("login-view").classList.remove("hidden");
    $("login-password").value = "";
    $("login-username").focus();
  }

  function showAppView(username, cfg) {
    state.authenticated = true;
    state.username = username;
    applyServerConfig(cfg);
    $("login-view").classList.add("hidden");
    $("app-view").classList.remove("hidden");
    addLog(`Oturum açıldı (${username})`);
    connectWebSocket();
  }

  async function checkSession() {
    try {
      const res = await fetch("/api/me", { credentials: "same-origin" });
      if (!res.ok) {
        showLoginView();
        return;
      }
      const data = await res.json();
      if (data.mode) applyModeState(data.mode);
      if (typeof data.simulator_active === "boolean") {
        applySimulatorState(data.simulator_active);
      }
      showAppView(data.username, data.config);
    } catch {
      showLoginView();
    }
  }

  // --- Giris / Cikis ---

  async function handleLoginSubmit(ev) {
    ev.preventDefault();
    const errEl = $("login-error");
    errEl.classList.add("hidden");

    const username = $("login-username").value.trim();
    const password = $("login-password").value;
    const submitBtn = $("login-submit");
    submitBtn.disabled = true;

    try {
      const res = await fetch("/api/login", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        credentials: "same-origin",
        body: JSON.stringify({ username, password }),
      });

      if (!res.ok) {
        const err = await res.json().catch(() => ({}));
        errEl.textContent = err.detail || "Giriş başarısız. Bilgileri kontrol edin.";
        errEl.classList.remove("hidden");
        return;
      }

      const data = await res.json();
      showAppView(data.username, data.config);
    } catch {
      errEl.textContent = "Sunucuya ulaşılamadı. Bağlantıyı kontrol edin.";
      errEl.classList.remove("hidden");
    } finally {
      submitBtn.disabled = false;
    }
  }

  async function handleLogout() {
    try {
      await fetch("/api/logout", { method: "POST", credentials: "same-origin" });
    } catch {
      // ignore
    }
    toast("Oturum kapatıldı", "info");
    showLoginView();
  }

  // --- Video Akisi Yonetimi ---

  function startVideoStream() {
    const img = $("video-feed");
    const placeholder = $("video-placeholder");
    if (!state.streamEnabled) {
      stopVideoStream("Yayın Duraklatıldı", "Devam etmek için 'Yayını Başlat' düğmesine basın.");
      return;
    }
    if (!state.robotConnected) {
      stopVideoStream("Canlı Görüntü Bekleniyor", "Robot bağlandığında 320×240 akış otomatik başlar.");
      return;
    }
    img.src = `/stream?t=${Date.now()}`;
    img.classList.remove("hidden");
    placeholder.classList.add("hidden");
  }

  function clearArucoOverlay() {
    if (state.arucoOverlayTimer) {
      clearTimeout(state.arucoOverlayTimer);
      state.arucoOverlayTimer = null;
    }
    const canvas = $("aruco-overlay");
    if (!canvas) return;
    const ctx = canvas.getContext("2d");
    if (ctx) ctx.clearRect(0, 0, canvas.width, canvas.height);
  }

  function drawArucoOverlay(pose) {
    const canvas = $("aruco-overlay");
    if (!canvas) return;
    const ctx = canvas.getContext("2d");
    if (!ctx) return;
    ctx.clearRect(0, 0, canvas.width, canvas.height);

    if (state.arucoOverlayTimer) {
      clearTimeout(state.arucoOverlayTimer);
      state.arucoOverlayTimer = null;
    }

    if (!pose || !Array.isArray(pose.corners) || pose.corners.length < 4 || !state.robotConnected || !state.streamEnabled) {
      return;
    }

    const sx = canvas.width / 320;
    const sy = canvas.height / 240;
    const pts = pose.corners.map(([x, y]) => [x * sx, y * sy]);

    ctx.save();
    // Yesil dolgu + parlak yesil cerceve
    ctx.beginPath();
    ctx.moveTo(pts[0][0], pts[0][1]);
    for (let i = 1; i < pts.length; i++) {
      ctx.lineTo(pts[i][0], pts[i][1]);
    }
    ctx.closePath();
    ctx.fillStyle = "rgba(34, 197, 94, 0.16)";
    ctx.fill();
    ctx.lineWidth = 4;
    ctx.strokeStyle = "#22c55e";
    ctx.shadowColor = "rgba(34, 197, 94, 0.65)";
    ctx.shadowBlur = 8;
    ctx.stroke();
    ctx.shadowBlur = 0;

    // 4 kose noktasi
    ctx.fillStyle = "#4ade80";
    for (const [px, py] of pts) {
      ctx.beginPath();
      ctx.arc(px, py, 4.5, 0, Math.PI * 2);
      ctx.fill();
    }

    // Ustte yesil "ArUco · XX cm" etiketi
    const minX = Math.min(...pts.map((p) => p[0]));
    const minY = Math.min(...pts.map((p) => p[1]));
    const distTxt = typeof pose.distance_cm === "number" ? ` · ${pose.distance_cm.toFixed(1)} cm` : "";
    const label = `ArUco${distTxt}`;

    ctx.font = "700 20px system-ui, -apple-system, sans-serif";
    const textW = ctx.measureText(label).width;
    const padX = 10;
    const boxW = textW + padX * 2;
    const boxH = 30;
    const boxX = Math.max(8, Math.min(canvas.width - boxW - 8, minX));
    const boxY = Math.max(8, minY - boxH - 8);

    ctx.fillStyle = "rgba(15, 23, 42, 0.84)";
    ctx.strokeStyle = "#22c55e";
    ctx.lineWidth = 2;
    ctx.beginPath();
    if (ctx.roundRect) {
      ctx.roundRect(boxX, boxY, boxW, boxH, 7);
    } else {
      ctx.rect(boxX, boxY, boxW, boxH);
    }
    ctx.fill();
    ctx.stroke();

    ctx.fillStyle = "#4ade80";
    ctx.textBaseline = "middle";
    ctx.fillText(label, boxX + padX, boxY + boxH / 2 + 1);
    ctx.restore();

    state.arucoOverlayTimer = setTimeout(clearArucoOverlay, 1200);
  }

  function stopVideoStream(title, sub) {
    clearArucoOverlay();
    const img = $("video-feed");
    const placeholder = $("video-placeholder");
    img.removeAttribute("src");
    img.classList.add("hidden");
    placeholder.classList.remove("hidden");
    if (title) $("placeholder-title").textContent = title;
    if (sub) $("placeholder-sub").textContent = sub;
  }

  // --- WebSocket Baglantisi ---

  function closeWebSocket() {
    if (state.reconnectTimer) {
      clearTimeout(state.reconnectTimer);
      state.reconnectTimer = null;
    }
    if (state.ws) {
      state.ws.onclose = null;
      state.ws.onerror = null;
      state.ws.onmessage = null;
      try {
        state.ws.close();
      } catch {
        // ignore
      }
      state.ws = null;
    }
    state.wsConnected = false;
  }

  function connectWebSocket() {
    if (!state.authenticated) return;
    closeWebSocket();

    const proto = location.protocol === "https:" ? "wss" : "ws";
    const url = `${proto}://${location.host}/ws/client`;
    $("diag-ws").textContent = "Bağlanıyor";

    const ws = new WebSocket(url);
    state.ws = ws;

    ws.onopen = () => {
      state.wsConnected = true;
      state.reconnectDelayMs = 1000;
      $("diag-ws").textContent = "Aktif";
      addLog("Sunucu WebSocket bağlantısı kuruldu");
    };

    ws.onmessage = (ev) => {
      let msg;
      try {
        msg = JSON.parse(ev.data);
      } catch {
        return;
      }
      handleServerMessage(msg);
    };

    ws.onclose = (ev) => {
      state.wsConnected = false;
      $("diag-ws").textContent = "Kesildi";
      stopDrive(false);

      if (ev.code === 4401) {
        toast("Oturum süresi doldu, tekrar giriş yapın", "warn");
        showLoginView();
        return;
      }

      updateRobotStatus(false, true);
      if (state.authenticated) {
        addLog(`Sunucu bağlantısı koptu (${state.reconnectDelayMs / 1000} sn sonra tekrar deneniyor)`);
        state.reconnectTimer = setTimeout(connectWebSocket, state.reconnectDelayMs);
        state.reconnectDelayMs = Math.min(5000, Math.round(state.reconnectDelayMs * 1.5));
      }
    };

    ws.onerror = () => {
      // onclose yeniden baglanmayi yonetir
    };
  }

  function sendJson(payload) {
    if (!state.ws || state.ws.readyState !== WebSocket.OPEN) {
      return false;
    }
    state.ws.send(JSON.stringify(payload));
    return true;
  }

  // --- Sunucudan Gelen Mesajlari Isleme ---

  function handleServerMessage(msg) {
    if (msg.type === "status") {
      if (msg.mode) applyModeState(msg.mode);
      if (typeof msg.simulator_active === "boolean") {
        applySimulatorState(msg.simulator_active);
      }
      updateRobotStatus(Boolean(msg.robot_connected), false);
      if (msg.last_telemetry) applyTelemetry(msg.last_telemetry);
      if (typeof msg.fps === "number") {
        $("stat-fps").textContent = `${msg.fps.toFixed(1)} FPS`;
      }
      if (typeof msg.last_ack_rtt_ms === "number") {
        $("stat-rtt").textContent = `${Math.round(msg.last_ack_rtt_ms)} ms`;
      }
      return;
    }

    if (msg.type === "simulator_state") {
      applySimulatorState(Boolean(msg.simulator_active));
      return;
    }

    if (msg.type === "mode_state" && msg.mode) {
      applyModeState(msg.mode);
      if (typeof msg.simulator_active === "boolean") {
        applySimulatorState(msg.simulator_active);
      }
      return;
    }

    if (msg.type === "telemetry") {
      applyTelemetry(msg);
      return;
    }

    if (msg.type === "ack") {
      const rtt = msg.rtt_ms != null ? `${Math.round(msg.rtt_ms)} ms` : "—";
      if (msg.rtt_ms != null) {
        $("stat-rtt").textContent = rtt;
      }
      $("diag-ack").textContent = `#${msg.seq} (${rtt})`;
      addLog(`ACK #${msg.seq} ok=${msg.ok} rtt=${rtt}${msg.note ? " · " + msg.note : ""}`);
      return;
    }

    if (msg.type === "aruco_overlay") {
      drawArucoOverlay(msg.detected ? msg.pose : null);
      return;
    }

    if (msg.type === "docking_status") {
      const dec = msg.decision || {};
      const pose = msg.pose;
      drawArucoOverlay(pose || null);
      const poseTxt = pose
        ? `ArUco #${pose.marker_id} · ${pose.distance_cm} cm · ${pose.yaw_deg}°`
        : `ArUco aranıyor (${msg.consecutive_lost || 0}/5)`;
      const bannerSpan = $("banner-docking")?.querySelector("span");
      if (bannerSpan) {
        bannerSpan.textContent = `${poseTxt} — ${dec.reason || "Park aktif"}`;
      }
      addLog(`[PARK] ${poseTxt} -> ${dec.action || "stop"}`);
      return;
    }

    if (msg.type === "error") {
      addLog(`UYARI: ${msg.detail}`);
      toast(msg.detail || "Komut işlenemedi", "warn");
    }
  }

  function updateRobotStatus(connected, serverDropped) {
    const prev = state.robotConnected;
    state.robotConnected = connected;
    if (connected) state.hadRobotConnection = true;

    const pill = $("robot-status-pill");
    const text = $("robot-status-text");
    pill.classList.remove("is-connected", "is-waiting", "is-disconnected");

    if (connected) {
      pill.classList.add("is-connected");
      text.textContent = state.simulatorActive ? "Simülatör Bağlı" : "Robot Bağlı";
      state.failsafeActive = false;
      if (!prev) {
        addLog(state.simulatorActive ? "Sanal test robotu (simülatör) bağlandı" : "Robot çevrimiçi oldu");
        startVideoStream();
      }
    } else if (serverDropped || state.hadRobotConnection) {
      pill.classList.add("is-disconnected");
      text.textContent = serverDropped ? "Sunucu Koptu" : "Bağlantı Koptu";
      stopDrive(false);
      stopVideoStream("Robot Bağlantısı Kesildi", "Fail-safe devrede; robot tekrar bağlandığında akış açılır.");
      if (prev) addLog("Robot bağlantısı kesildi (Fail-Safe)");
    } else {
      pill.classList.add("is-waiting");
      text.textContent = "Robot Bekleniyor";
      stopVideoStream("Canlı Görüntü Bekleniyor", "Sağ üstteki 'Simülatör' düğmesiyle hemen deneyebilir veya gerçek robotu açabilirsiniz.");
    }

    applySimulatorState(state.simulatorActive);
    renderBanners(serverDropped);
  }

  function applySimulatorState(active) {
    state.simulatorActive = Boolean(active);
    const btn = $("btn-simulator");
    const lbl = $("btn-sim-label");
    if (!btn || !lbl) return;

    const realRobotConnected = state.robotConnected && !state.simulatorActive;
    btn.classList.toggle("is-active", state.simulatorActive);
    btn.disabled = realRobotConnected;
    btn.title = realRobotConnected
      ? "Gerçek robot bağlı olduğu için simülatör devre dışı"
      : (state.simulatorActive ? "Simülatörü kapat (Fail-Safe testi)" : "Donanım yokken sanal test robotunu başlat");
    lbl.textContent = state.simulatorActive ? "Simülatör · AÇIK" : "Simülatör";

    if (state.robotConnected) {
      $("robot-status-text").textContent = state.simulatorActive ? "Simülatör Bağlı" : "Robot Bağlı";
    }
  }

  async function toggleSimulator() {
    const btn = $("btn-simulator");
    btn.disabled = true;
    try {
      const res = await fetch("/api/simulator/toggle", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        credentials: "same-origin",
        body: JSON.stringify({}),
      });
      if (res.status === 401) {
        showLoginView();
        return;
      }
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        toast(data.detail || "Simülatör durumu değiştirilemedi", "warn");
        return;
      }
      if (data.mode) applyModeState(data.mode);
      applySimulatorState(Boolean(data.simulator_active));
      toast(
        data.simulator_active ? "Simülatör başlatıldı — tüm kontroller aktif" : "Simülatör kapatıldı (Fail-Safe aktif)",
        data.simulator_active ? "ok" : "warn"
      );
    } catch {
      toast("Sunucuya ulaşılamadı", "danger");
    } finally {
      applySimulatorState(state.simulatorActive);
    }
  }

  function renderBanners(serverDropped = false) {
    const showFailsafe = state.failsafeActive || serverDropped || (!state.robotConnected && state.hadRobotConnection);
    $("banner-failsafe").classList.toggle("hidden", !showFailsafe);
    if (showFailsafe) {
      $("banner-failsafe-text").textContent = serverDropped
        ? "Sunucu Bağlantısı Koptu — Güvenli Durma (Fail-Safe) Aktif"
        : "Robot Bağlantısı Kesildi — Güvenli Durma (Fail-Safe) Aktif · Motorlar Durduruldu";
    }
    $("banner-brake").classList.toggle("hidden", showFailsafe || !state.brakeActive);
    $("banner-docking").classList.toggle("hidden", showFailsafe || state.brakeActive || !state.dockingActive);
  }

  function applyModeState(mode) {
    state.dockingActive = Boolean(mode.docking_active);
    state.brakeOverride = Boolean(mode.brake_override);
    if (typeof mode.stream_enabled === "boolean") {
      const changed = state.streamEnabled !== mode.stream_enabled;
      state.streamEnabled = mode.stream_enabled;
      if (changed) startVideoStream();
    }

    const parkBtn = $("btn-park");
    parkBtn.classList.toggle("is-danger", state.dockingActive);
    parkBtn.classList.toggle("btn-accent", !state.dockingActive);
    $("btn-park-label").textContent = state.dockingActive ? "Park İptal" : "Park Et";

    const overrideBtn = $("btn-brake-override");
    overrideBtn.classList.toggle("is-warn", state.brakeOverride);
    $("btn-override-label").textContent = state.brakeOverride ? "Fren Baypas: AÇIK" : "Freni Yok Say";

    $("icon-stream-on").classList.toggle("hidden", !state.streamEnabled);
    $("icon-stream-off").classList.toggle("hidden", state.streamEnabled);
    $("btn-stream-label").textContent = state.streamEnabled ? "Yayını Duraklat" : "Yayını Başlat";

    // Park modunda Pan-Tilt 90 derece kilitli
    const lockServo = state.dockingActive;
    $("pan-slider").disabled = lockServo;
    $("tilt-slider").disabled = lockServo;
    document.querySelectorAll(".nudge-btn").forEach((b) => { b.disabled = lockServo; });
    if (lockServo) {
      state.pan = state.config.servo.pan_center;
      state.tilt = state.config.servo.tilt_center;
      $("pan-slider").value = state.pan;
      $("tilt-slider").value = state.tilt;
      renderServoReadout();
    }

    renderBanners();
  }

  function applyTelemetry(t) {
    const fps = typeof t.server_fps === "number" ? t.server_fps : (typeof t.fps === "number" ? t.fps : 0);
    $("stat-fps").textContent = `${fps.toFixed(1)} FPS`;

    // Pil & Sarj
    const vBat = typeof t.v_bat === "number" ? t.v_bat : 0;
    const charging = Boolean(t.charging);
    const bCfg = state.config.battery;
    const batPill = $("stat-battery-pill");
    batPill.classList.remove("is-ok", "is-warn", "is-danger");

    if (vBat > 0.5) {
      const pct = Math.max(0, Math.min(100, Math.round(((vBat - bCfg.min_v) / (bCfg.max_v - bCfg.min_v)) * 100)));
      $("stat-battery").textContent = `${vBat.toFixed(2)} V`;
      $("battery-detail").textContent = `${vBat.toFixed(2)} V (${pct}%)`;
      const batBar = $("battery-bar");
      batBar.style.width = `${pct}%`;
      batBar.classList.remove("is-warn", "is-danger");

      if (charging) {
        batPill.classList.add("is-ok");
      } else if (vBat <= bCfg.min_v + 0.2) {
        batPill.classList.add("is-danger");
        batBar.classList.add("is-danger");
      } else if (vBat <= bCfg.warn_v) {
        batPill.classList.add("is-warn");
        batBar.classList.add("is-warn");
      }
    } else {
      $("stat-battery").textContent = "— V";
      $("battery-detail").textContent = "Sensör Bekleniyor";
      $("battery-bar").style.width = "0%";
    }

    $("icon-battery").classList.toggle("hidden", charging);
    $("icon-charging").classList.toggle("hidden", !charging);
    const chargeChip = $("charge-chip");
    chargeChip.textContent = charging ? "Şarj Oluyor" : "Batarya";
    chargeChip.className = `chip ${charging ? "chip-charging" : "chip-muted"}`;

    // Ultrasonik Mesafeler
    renderSensor("dist-fl", t.dist_fl);
    renderSensor("dist-fr", t.dist_fr);
    renderSensor("dist-rear", t.dist_rear);

    // Pan-Tilt HUD
    if (typeof t.pan_angle === "number" && typeof t.tilt_angle === "number") {
      $("hud-angles").textContent = `Pan ${t.pan_angle}° · Tilt ${t.tilt_angle}°`;
    }

    // Guvenlik bayraklari
    state.brakeActive = Boolean(t.brake_active);
    state.failsafeActive = Boolean(t.failsafe_active);
    renderBanners();

    // Tanilama
    const rssiTxt = t.rssi != null ? `${t.rssi} dBm` : "— dBm";
    const psramTxt = t.free_psram_kb != null ? `${t.free_psram_kb} KB` : "— KB";
    $("diag-rssi").textContent = rssiTxt;
    $("diag-psram").textContent = psramTxt;
    $("diag-quick").textContent = `RSSI ${rssiTxt} · PSRAM ${psramTxt}`;
  }

  function renderSensor(prefix, value) {
    const valEl = $(`${prefix}-val`);
    const barEl = $(`${prefix}-bar`);
    const sCfg = state.config.sensors;

    barEl.classList.remove("is-warn", "is-danger");
    if (typeof value !== "number" || value < 0) {
      valEl.textContent = "— cm";
      barEl.style.width = "0%";
      return;
    }

    valEl.textContent = `${value.toFixed(1)} cm`;
    const pct = Math.max(4, Math.min(100, Math.round((value / sCfg.max_display_cm) * 100)));
    barEl.style.width = `${pct}%`;

    if (value <= sCfg.brake_cm) {
      barEl.classList.add("is-danger");
    } else if (value <= sCfg.warn_cm) {
      barEl.classList.add("is-warn");
    }
  }

  // --- Surus Kontrolu (Basili Tut -> Surekli Gonder, Birak -> Aninda Dur) ---

  function setSpeed(val) {
    const d = state.config.drive;
    state.speed = Math.max(d.min, Math.min(d.max, Math.round(val)));
    $("speed-slider").value = state.speed;
    $("speed-val").textContent = state.speed;

    $("preset-slow").classList.toggle("active", state.speed <= d.slow + 10);
    $("preset-normal").classList.toggle("active", state.speed > d.slow + 10);
  }

  function dirToMotors(dir) {
    const spd = state.speed;
    switch (dir) {
      case "forward":  return [spd, spd];
      case "backward": return [-spd, -spd];
      case "left":     return [-spd, spd];
      case "right":    return [spd, -spd];
      default:         return [0, 0];
    }
  }

  function sendDrive(left, right, durationMs) {
    const seq = state.seq++;
    sendJson({
      type: "drive",
      seq,
      left,
      right,
      duration_ms: durationMs,
    });
  }

  function startDrive(dir) {
    if (!state.wsConnected) return;
    if (state.dockingActive) {
      toast("Otomatik park aktif — manuel sürmek için önce Park İptal'e basın", "warn");
      return;
    }
    if (state.activeDir === dir) return;

    stopDrive(false);
    state.activeDir = dir;
    highlightDpad(dir);

    const [left, right] = dirToMotors(dir);
    sendDrive(left, right, state.config.drive.pulse_ms);
    state.driveInterval = setInterval(() => {
      if (!state.activeDir) return;
      const [l, r] = dirToMotors(state.activeDir);
      sendDrive(l, r, state.config.drive.pulse_ms);
    }, state.config.drive.repeat_ms);
  }

  function stopDrive(sendCommand = true) {
    if (state.driveInterval) {
      clearInterval(state.driveInterval);
      state.driveInterval = null;
    }
    const wasMoving = state.activeDir !== null;
    state.activeDir = null;
    highlightDpad(null);
    if (sendCommand && (wasMoving || state.wsConnected)) {
      sendDrive(0, 0, 0);
    }
  }

  function highlightDpad(dir) {
    document.querySelectorAll(".dpad-btn[data-dir]").forEach((btn) => {
      btn.classList.toggle("is-pressed", btn.dataset.dir === dir);
    });
  }

  // --- Pan-Tilt Kontrolu (Hiz Sinirlamali Gonderim) ---

  function renderServoReadout() {
    $("pan-val").textContent = `${state.pan}°`;
    $("tilt-val").textContent = `${state.tilt}°`;
  }

  function scheduleServoSend(immediate = false) {
    state.pendingServo = { pan: state.pan, tilt: state.tilt };
    const dispatch = () => {
      state.servoTimer = null;
      if (!state.pendingServo) return;
      const { pan, tilt } = state.pendingServo;
      state.pendingServo = null;
      sendJson({ type: "servo", seq: state.seq++, pan, tilt });
    };

    if (immediate) {
      if (state.servoTimer) clearTimeout(state.servoTimer);
      dispatch();
      return;
    }
    if (!state.servoTimer) {
      state.servoTimer = setTimeout(dispatch, 90);
    }
  }

  function updateServo(pan, tilt, immediate = false) {
    const s = state.config.servo;
    state.pan = Math.max(s.pan_min, Math.min(s.pan_max, Math.round(pan)));
    state.tilt = Math.max(s.tilt_min, Math.min(s.tilt_max, Math.round(tilt)));
    $("pan-slider").value = state.pan;
    $("tilt-slider").value = state.tilt;
    renderServoReadout();
    scheduleServoSend(immediate);
  }

  // --- Mod Komutlari ve Fotograf ---

  function sendModeUpdate(patch) {
    const nextDocking = patch.docking_active ?? state.dockingActive;
    const nextOverride = patch.brake_override ?? state.brakeOverride;
    const nextStream = patch.stream_enabled ?? state.streamEnabled;

    const ok = sendJson({
      type: "mode",
      seq: state.seq++,
      brake_override: nextOverride,
      docking_active: nextDocking,
      stream_enabled: nextStream,
    });
    if (!ok) {
      toast("Sunucu bağlantısı hazır değil", "warn");
    }
  }

  async function captureSnapshot() {
    const btn = $("btn-snapshot");
    btn.disabled = true;
    try {
      const res = await fetch("/api/snapshot?download=1", { credentials: "same-origin" });
      if (res.status === 401) {
        showLoginView();
        return;
      }
      if (!res.ok) {
        const err = await res.json().catch(() => ({}));
        toast(err.detail || "Fotoğraf alınamadı (kamera karesi yok)", "warn");
        return;
      }
      const blob = await res.blob();
      const savedOnServer = res.headers.get("X-Photo-Saved") === "true";
      const fname = res.headers.get("X-Photo-Filename") || `porsuk_${new Date().toISOString().replace(/[-:T]/g, "").slice(0, 15)}.jpg`;
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = fname;
      document.body.appendChild(a);
      a.click();
      a.remove();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
      addLog(`Anlık fotoğraf: ${fname} (${Math.round(blob.size / 1024)} KB${savedOnServer ? ", yerel arşive kaydedildi" : ""})`);
      toast(
        savedOnServer ? "Fotoğraf indirildi ve yerel arşive kaydedildi" : "Fotoğraf indirildi (bulut: diske yazılmadı)",
        "ok"
      );
      refreshStats();
    } catch {
      toast("Fotoğraf alınırken bağlantı hatası oluştu", "danger");
    } finally {
      btn.disabled = false;
    }
  }

  async function refreshStats() {
    if (!state.authenticated) return;
    try {
      const res = await fetch("/api/stats", { credentials: "same-origin" });
      if (!res.ok) return;
      const s = await res.json();
      const lat = s.latency || {};
      $("db-latency").textContent = lat.count
        ? `${lat.median_ms} / ${lat.p95_ms} ms (${lat.count})`
        : "Henüz yok";
      $("db-events").textContent = String(s.events_count ?? 0);
      const dock = s.docking || {};
      $("db-docking").textContent = `${dock.success ?? 0} / ${dock.total ?? 0}`;
      $("db-photos").textContent = String(s.photos_count ?? 0);
    } catch {
      // ignore
    }
  }

  function startStatsPolling() {
    stopStatsPolling();
    refreshStats();
    state.statsInterval = setInterval(refreshStats, 3000);
  }

  function stopStatsPolling() {
    if (state.statsInterval) {
      clearInterval(state.statsInterval);
      state.statsInterval = null;
    }
  }

  async function cleanupPhotos() {
    if (!window.confirm("Yerel captures/photos/ klasöründeki tüm fotoğraflar ve veritabanı kayıtları kalıcı olarak silinsin mi?")) {
      return;
    }
    try {
      const res = await fetch("/api/archive/cleanup", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        credentials: "same-origin",
        body: JSON.stringify({ target: "photos", confirm: true }),
      });
      if (!res.ok) {
        toast("Fotoğraf temizliği başarısız", "warn");
        return;
      }
      const data = await res.json();
      const n = data.result?.deleted_files_count ?? 0;
      addLog(`Yerel fotoğraf arşivi temizlendi (${n} dosya silindi)`);
      toast(`Yerel arşiv temizlendi (${n} dosya)`, "ok");
      refreshStats();
    } catch {
      toast("Temizlik sırasında bağlantı hatası oluştu", "danger");
    }
  }

  // --- Olay Dinleyicileri ---

  function bindEvents() {
    $("login-form").addEventListener("submit", handleLoginSubmit);
    $("logout-btn").addEventListener("click", handleLogout);

    $("toggle-pass-btn").addEventListener("click", () => {
      const input = $("login-password");
      input.type = input.type === "password" ? "text" : "password";
    });

    $("theme-toggle-btn").addEventListener("click", () => {
      const curr = document.documentElement.getAttribute("data-theme") || "dark";
      applyTheme(curr === "dark" ? "light" : "dark");
    });

    // D-Pad Pointer Events (mobil dokunmatik + masaustu fare tek sistem)
    document.querySelectorAll(".dpad-btn[data-dir]").forEach((btn) => {
      const dir = btn.dataset.dir;
      btn.addEventListener("pointerdown", (ev) => {
        ev.preventDefault();
        btn.setPointerCapture?.(ev.pointerId);
        startDrive(dir);
      });
      const release = () => {
        if (state.activeDir === dir) stopDrive(true);
      };
      btn.addEventListener("pointerup", release);
      btn.addEventListener("pointercancel", release);
      btn.addEventListener("lostpointercapture", release);
      btn.addEventListener("contextmenu", (ev) => ev.preventDefault());
    });

    $("btn-stop").addEventListener("click", () => {
      stopDrive(true);
      if (state.dockingActive) {
        sendModeUpdate({ docking_active: false, brake_override: false });
      }
      addLog("Manuel DUR komutu gönderildi");
    });

    // Hiz secimi
    $("preset-slow").addEventListener("click", () => setSpeed(state.config.drive.slow));
    $("preset-normal").addEventListener("click", () => setSpeed(state.config.drive.normal));
    $("speed-slider").addEventListener("input", (ev) => setSpeed(Number(ev.target.value)));

    // Pan-Tilt kontrolleri
    $("pan-slider").addEventListener("input", (ev) => updateServo(Number(ev.target.value), state.tilt, false));
    $("tilt-slider").addEventListener("input", (ev) => updateServo(state.pan, Number(ev.target.value), false));
    $("btn-servo-center").addEventListener("click", () => {
      updateServo(state.config.servo.pan_center, state.config.servo.tilt_center, true);
      toast("Kamera 90° / 90° ortalandı", "info");
    });

    document.querySelectorAll(".nudge-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        const delta = Number(btn.dataset.delta);
        if (btn.dataset.servo === "pan") {
          updateServo(state.pan + delta, state.tilt, true);
        } else {
          updateServo(state.pan, state.tilt + delta, true);
        }
      });
    });

    // Aksiyon butonlari
    $("btn-simulator").addEventListener("click", toggleSimulator);
    $("btn-snapshot").addEventListener("click", captureSnapshot);

    $("btn-park").addEventListener("click", () => {
      if (!state.dockingActive) {
        stopDrive(true);
        const bannerSpan = $("banner-docking")?.querySelector("span");
        if (bannerSpan) {
          bannerSpan.textContent = "Otomatik Park Modu Aktif — Kamera 90° Kilitli";
        }
        sendModeUpdate({ docking_active: true, brake_override: true, stream_enabled: true });
        toast("Otomatik park modu başlatıldı", "info");
      } else {
        sendModeUpdate({ docking_active: false, brake_override: false });
        stopDrive(true);
        toast("Park modu iptal edildi", "warn");
      }
    });

    $("btn-brake-override").addEventListener("click", () => {
      const next = !state.brakeOverride;
      sendModeUpdate({ brake_override: next });
      toast(next ? "Engel freni geçici olarak devre dışı" : "Acil engel freni tekrar aktif", next ? "warn" : "ok");
    });

    $("btn-stream-toggle").addEventListener("click", () => {
      const next = !state.streamEnabled;
      state.streamEnabled = next;
      applyModeState({
        docking_active: state.dockingActive,
        brake_override: state.brakeOverride,
        stream_enabled: next,
      });
      startVideoStream();
      sendModeUpdate({ stream_enabled: next });
      toast(next ? "Canlı yayın başlatıldı" : "Canlı yayın duraklatıldı", "info");
    });

    $("btn-clear-log").addEventListener("click", () => {
      $("event-log").textContent = "";
    });

    $("btn-refresh-stats").addEventListener("click", refreshStats);
    $("btn-cleanup-photos").addEventListener("click", cleanupPhotos);
    $("diag-drawer").addEventListener("toggle", (ev) => {
      if (ev.target.open) {
        startStatsPolling();
      } else {
        stopStatsPolling();
      }
    });

    // Klavye kontrolu (WASD: Surus | Ok Tuslari: Pan-Tilt | Space: Dur)
    const driveKeyMap = {
      w: "forward",
      s: "backward",
      a: "left",
      d: "right",
    };
    const SERVO_KEY_STEP = 5;
    const servoKeyMap = {
      ArrowLeft:  { dPan:  SERVO_KEY_STEP, dTilt: 0 },
      ArrowRight: { dPan: -SERVO_KEY_STEP, dTilt: 0 },
      ArrowUp:    { dPan: 0, dTilt: -SERVO_KEY_STEP },
      ArrowDown:  { dPan: 0, dTilt:  SERVO_KEY_STEP },
    };

    window.addEventListener("keydown", (ev) => {
      if (!state.authenticated) return;
      if (["INPUT", "TEXTAREA"].includes(document.activeElement?.tagName)) return;
      if (ev.code === "Space") {
        ev.preventDefault();
        stopDrive(true);
        if (state.dockingActive) {
          sendModeUpdate({ docking_active: false, brake_override: false });
        }
        return;
      }
      const servoDelta = servoKeyMap[ev.key];
      if (servoDelta) {
        ev.preventDefault();
        if (!state.dockingActive) {
          updateServo(state.pan + servoDelta.dPan, state.tilt + servoDelta.dTilt, !ev.repeat);
        }
        return;
      }
      const dir = driveKeyMap[ev.key.toLowerCase()];
      if (dir && !ev.repeat) {
        ev.preventDefault();
        startDrive(dir);
      }
    });

    window.addEventListener("keyup", (ev) => {
      if (!state.authenticated) return;
      const dir = driveKeyMap[ev.key.toLowerCase()];
      if (dir && state.activeDir === dir) {
        stopDrive(true);
      }
    });

    // Sekme arka plana alindiginda robotu guvenli durdur
    window.addEventListener("blur", () => stopDrive(true));
    document.addEventListener("visibilitychange", () => {
      if (document.hidden) stopDrive(true);
    });
  }

  // --- Baslat ---

  initTheme();
  updateConnectionModeBadge();
  bindEvents();
  checkSession();
})();
