import { createAvatar } from "./avatar.js";

const els = {
  connection: document.querySelector("#connection"),
  notice: document.querySelector("#notice"),
  sessionId: document.querySelector("#session-id"),
  status: document.querySelector("#status-value"),
  error: document.querySelector("#error-value"),
  state: document.querySelector("#state-value"),
  alert: document.querySelector("#alert-value"),
  reasons: document.querySelector("#reasons-list"),
  perclos: document.querySelector("#perclos-value"),
  perclosWindow: document.querySelector("#perclos-window"),
  ear: document.querySelector("#ear-value"),
  eye: document.querySelector("#eye-value"),
  blinks: document.querySelector("#blink-value"),
  closed: document.querySelector("#closed-value"),
  calibration: document.querySelector("#calibration-value"),
  calibrationDetail: document.querySelector("#calibration-detail"),
  liveEvents: document.querySelector("#live-events"),
  historyNotice: document.querySelector("#history-notice"),
  sessionList: document.querySelector("#session-list"),
  sessionDetail: document.querySelector("#session-detail"),
  refreshHistory: document.querySelector("#refresh-history"),
  start: document.querySelector("#start-button"),
  stop: document.querySelector("#stop-button"),
  recalibrate: document.querySelector("#recalibrate-button"),
  avatarContainer: document.querySelector(".avatar-container"),
};

const state = {
  lastSequence: -1,
  monitoringStatus: "STOPPED",
  sessionId: null,
  recentEvents: [],
  reconnectDelay: 500,
  socket: null,
  reconnectTimer: null,
  historySelectedId: null,
};

function setText(element, value) {
  if (element) {
    element.textContent = value ?? "—";
  }
}

function setNotice(message) {
  setText(els.notice, message || "");
}

function setConnection(message) {
  setText(els.connection, `WebSocket: ${message}`);
}

function formatNumber(value, digits = 3) {
  if (value === null || value === undefined || Number.isNaN(Number(value))) {
    return "—";
  }
  return new Intl.NumberFormat("es-ES", {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  }).format(Number(value));
}

function formatPercent(value) {
  if (value === null || value === undefined || Number.isNaN(Number(value))) {
    return "—";
  }
  return new Intl.NumberFormat("es-ES", {
    style: "percent",
    maximumFractionDigits: 1,
  }).format(Number(value));
}

function formatSeconds(value) {
  if (value === null || value === undefined || Number.isNaN(Number(value))) {
    return "—";
  }
  return `${new Intl.NumberFormat("es-ES", { maximumFractionDigits: 2 }).format(Number(value))} s`;
}

function formatDate(value) {
  if (!value) return "—";
  const date = new Date(value);
  return Number.isNaN(date.getTime())
    ? String(value)
    : new Intl.DateTimeFormat("es-ES", { dateStyle: "short", timeStyle: "medium" }).format(date);
}

function updateButtons() {
  const running = state.monitoringStatus === "RUNNING";
  const starting = state.monitoringStatus === "STARTING";
  const stopping = state.monitoringStatus === "STOPPING";

  els.start.disabled = running || starting || stopping;
  els.stop.disabled = !(running || starting || stopping);
  els.recalibrate.disabled = !running;
}

function renderReasons(reasons) {
  els.reasons.replaceChildren();

  for (const reason of reasons || []) {
    const item = document.createElement("li");
    item.textContent = reason;
    els.reasons.appendChild(item);
  }
}

function renderState(payload) {
  if (!payload) return;

  state.monitoringStatus = payload.status || "STOPPED";
  state.sessionId = payload.session_id ?? null;

  setText(els.status, state.monitoringStatus);
  setText(els.sessionId, state.sessionId === null ? "sin sesión" : `#${state.sessionId}`);
  setText(els.error, payload.error || "");

  const snapshot = payload.snapshot || null;
  const assessment = payload.assessment || null;
  const calibration = payload.calibration || null;

  if (snapshot) {
    setText(els.perclos, formatPercent(snapshot.perclos));
    setText(els.perclosWindow, `ventana: ${formatSeconds(snapshot.perclos_window_seconds)}`);
    setText(els.ear, formatNumber(snapshot.average_ear));
    setText(els.eye, `ojos: ${snapshot.eye_state || "—"}${snapshot.face_present ? "" : " · sin rostro"}`);
    setText(els.blinks, String(snapshot.blink_count ?? 0));
    setText(els.closed, `cierre actual: ${formatSeconds(snapshot.current_closed_duration)}`);
  } else {
    setText(els.perclos, "—");
    setText(els.perclosWindow, "ventana: —");
    setText(els.ear, "—");
    setText(els.eye, "ojos: —");
    setText(els.blinks, "—");
    setText(els.closed, "cierre actual: —");
  }

  if (assessment) {
    const paused = assessment.paused ? " · pausa" : "";
    setText(els.state, `${assessment.state || "—"}${paused}`);
    setText(els.alert, `Nivel: ${assessment.alert_level || "—"}`);
    renderReasons(assessment.reasons || []);
  } else {
    setText(els.state, "—");
    setText(els.alert, "Nivel: —");
    renderReasons([]);
  }

  if (calibration) {
    setText(els.calibration, calibration.completed ? "completa" : `${new Intl.NumberFormat("es-ES", { maximumFractionDigits: 0 }).format((Number(calibration.progress) || 0) * 100)} %`);
    setText(els.calibrationDetail, `muestras: ${calibration.sample_count ?? 0}${calibration.paused ? " · pausa" : ""}`);
  } else {
    setText(els.calibration, "—");
    setText(els.calibrationDetail, "muestras: —");
  }

  updateButtons();

  avatar.update(
    state.monitoringStatus,
    payload.assessment,
    payload.calibration,
  );
}

function renderLiveEvents() {
  els.liveEvents.replaceChildren();

  for (const event of state.recentEvents.slice(0, 12)) {
    const item = document.createElement("li");

    const type = document.createElement("span");
    type.className = "event-type";
    type.textContent = event.type || event.kind || "evento";

    const level = document.createElement("span");
    level.textContent = event.level ? ` · ${event.level}` : "";

    const message = document.createElement("span");
    message.textContent = ` · ${event.message || ""}`;

    const when = document.createElement("span");
    when.textContent = ` · ${formatDate(event.occurred_at)}`;

    const id = document.createElement("span");
    id.textContent = event.id !== undefined ? ` · id ${event.id}` : "";

    item.append(type, level, message, when, id);
    els.liveEvents.appendChild(item);
  }
}

function pushLiveEvent(payload, kind) {
  if (!payload) return;

  state.recentEvents.unshift({
    id: payload.id,
    type: payload.type,
    kind,
    level: payload.level,
    message: payload.message,
    occurred_at: payload.occurred_at,
  });
  state.recentEvents = state.recentEvents.slice(0, 30);
  renderLiveEvents();
}

async function api(path, options = {}) {
  const response = await fetch(path, {
    ...options,
    headers: { Accept: "application/json", ...(options.headers || {}) },
  });

  if (!response.ok) {
    let detail = `${response.status} ${response.statusText}`;
    try {
      const body = await response.json();
      detail = body.detail ? `${detail}: ${body.detail}` : `${detail}: ${JSON.stringify(body)}`;
    } catch {
      // Mantener el detalle HTTP si no hay JSON.
    }
    throw new Error(detail);
  }

  if (response.status === 204) return null;
  return response.json();
}

async function startMonitoring() {
  setNotice("Iniciando monitoreo…");
  try {
    const payload = await api("/api/monitoring/start", { method: "POST" });
    renderState(payload);
    setNotice("");
  } catch (error) {
    setNotice(`No se pudo iniciar: ${error.message}`);
  }
}

async function stopMonitoring() {
  setNotice("Deteniendo monitoreo…");
  try {
    const payload = await api("/api/monitoring/stop", { method: "POST" });
    renderState(payload);
    setNotice("");
    await refreshHistory();
  } catch (error) {
    setNotice(`No se pudo detener: ${error.message}`);
  }
}

async function recalibrate() {
  setNotice("Solicitando recalibración…");
  try {
    const payload = await api("/api/monitoring/recalibrate", { method: "POST" });
    renderState(payload);
    setNotice("Recalibración solicitada.");
  } catch (error) {
    setNotice(`No se pudo recalibrar: ${error.message}`);
  }
}

function handleMessage(message) {
  if (!message || typeof message !== "object") return;

  if (typeof message.sequence === "number") {
    if (message.sequence <= state.lastSequence) return;
    state.lastSequence = message.sequence;
  }

  if (message.type === "state") {
    renderState(message.payload);

    if (message.payload && message.payload.status === "STOPPED") {
      refreshHistory();
    }
  } else if (message.type === "event") {
    pushLiveEvent(message.payload, "event");
    avatar.event(message.payload);
  } else if (message.type === "alert") {
    pushLiveEvent(message.payload, "alert");
    avatar.alert(message.payload);
  }
}

function connectWebSocket() {
  if (state.socket && state.socket.readyState <= WebSocket.OPEN) {
    return;
  }

  const scheme = window.location.protocol === "https:" ? "wss" : "ws";
  const socket = new WebSocket(`${scheme}://${window.location.host}/ws/monitoring`);
  state.socket = socket;

  socket.addEventListener("open", () => {
    state.lastSequence = -1;
    state.reconnectDelay = 500;
    setConnection("conectado");
  });

  socket.addEventListener("message", (event) => {
    try {
      handleMessage(JSON.parse(event.data));
    } catch {
      setNotice("Mensaje WebSocket no válido.");
    }
  });

  socket.addEventListener("close", () => {
    setConnection("reconectando");
    scheduleReconnect();
  });

  socket.addEventListener("error", () => {
    setConnection("error");
  });
}

function scheduleReconnect() {
  if (state.reconnectTimer) return;

  state.reconnectTimer = window.setTimeout(() => {
    state.reconnectTimer = null;
    state.reconnectDelay = Math.min(state.reconnectDelay * 2, 5000);
    connectWebSocket();
  }, state.reconnectDelay);
}

async function refreshState() {
  try {
    renderState(await api("/api/monitoring"));
  } catch (error) {
    setNotice(`No se pudo cargar el estado: ${error.message}`);
  }
}

function renderSimpleMessage(element, message) {
  element.replaceChildren();
  const p = document.createElement("p");
  p.className = "empty";
  p.textContent = message;
  element.appendChild(p);
}

function renderSessions(sessions) {
  els.sessionList.replaceChildren();

  if (!sessions.length) {
    const item = document.createElement("li");
    item.className = "empty";
    item.textContent = "Todavía no hay sesiones persistidas.";
    els.sessionList.appendChild(item);
    renderSimpleMessage(els.sessionDetail, "Inicia y detén una sesión para crear historial.");
    return;
  }

  for (const session of sessions.slice(0, 50)) {
    const item = document.createElement("li");
    const button = document.createElement("button");
    button.type = "button";
    button.setAttribute("aria-pressed", String(state.historySelectedId === session.id));

    const status = document.createElement("span");
    status.className = "session-status";
    status.textContent = session.status;

    const line = document.createElement("span");
    line.textContent = `Sesión #${session.id} · ${formatDate(session.started_at)}`;

    const detail = document.createElement("span");
    detail.textContent = `fin: ${formatDate(session.ended_at)}${session.notes ? ` · ${session.notes}` : ""}`;

    button.append(status, document.createElement("br"), line, document.createElement("br"), detail);
    button.addEventListener("click", () => {
      state.historySelectedId = session.id;
      renderSessions(sessions);
      loadSession(session.id);
    });

    item.appendChild(button);
    els.sessionList.appendChild(item);
  }
}

function makeTable(headers, rows) {
  const scroll = document.createElement("div");
  scroll.className = "table-scroll";

  const table = document.createElement("table");
  const thead = document.createElement("thead");
  const headRow = document.createElement("tr");

  for (const header of headers) {
    const th = document.createElement("th");
    th.textContent = header;
    headRow.appendChild(th);
  }

  thead.appendChild(headRow);

  const tbody = document.createElement("tbody");
  for (const row of rows) {
    const tr = document.createElement("tr");
    for (const cell of row) {
      const td = document.createElement("td");
      td.textContent = cell;
      tr.appendChild(td);
    }
    tbody.appendChild(tr);
  }

  table.append(thead, tbody);
  scroll.appendChild(table);
  return scroll;
}

function renderSessionDetail(session, assessments, events) {
  els.sessionDetail.replaceChildren();

  const title = document.createElement("h3");
  title.textContent = `Sesión #${session.id}`;
  els.sessionDetail.appendChild(title);

  const summary = document.createElement("p");
  summary.textContent = `${session.status} · inicio ${formatDate(session.started_at)} · fin ${formatDate(session.ended_at)}`;
  els.sessionDetail.appendChild(summary);

  if (session.notes) {
    const notes = document.createElement("p");
    notes.textContent = `notas: ${session.notes}`;
    els.sessionDetail.appendChild(notes);
  }

  const assessmentHeading = document.createElement("h4");
  assessmentHeading.textContent = `Evaluaciones (${assessments.length})`;
  els.sessionDetail.appendChild(assessmentHeading);

  if (!assessments.length) {
    const empty = document.createElement("p");
    empty.className = "empty";
    empty.textContent = "Sin evaluaciones.";
    els.sessionDetail.appendChild(empty);
  } else {
    els.sessionDetail.appendChild(makeTable(
      ["hora", "estado", "nivel", "EAR", "PERCLOS", "parp/min", "motivos"],
      assessments.map((a) => [
        formatDate(a.captured_at),
        a.state,
        a.alert_level,
        formatNumber(a.ear),
        formatPercent(a.perclos),
        formatNumber(a.blink_rate, 1),
        (a.reasons || []).join("; "),
      ]),
    ));
  }

  const eventHeading = document.createElement("h4");
  eventHeading.textContent = `Eventos (${events.length})`;
  els.sessionDetail.appendChild(eventHeading);

  if (!events.length) {
    const empty = document.createElement("p");
    empty.className = "empty";
    empty.textContent = "Sin eventos.";
    els.sessionDetail.appendChild(empty);
  } else {
    els.sessionDetail.appendChild(makeTable(
      ["hora", "tipo", "nivel", "mensaje", "métricas", "id"],
      events.map((e) => [
        formatDate(e.occurred_at),
        e.type,
        e.level,
        e.message,
        JSON.stringify(e.metrics || {}),
        String(e.id),
      ]),
    ));
  }
}

async function loadSession(sessionId) {
  renderSimpleMessage(els.sessionDetail, "Cargando sesión…");

  try {
    const [session, assessments, events] = await Promise.all([
      api(`/api/sessions/${sessionId}`),
      api(`/api/sessions/${sessionId}/assessments`),
      api(`/api/sessions/${sessionId}/events`),
    ]);

    renderSessionDetail(session, assessments, events);
  } catch (error) {
    renderSimpleMessage(els.sessionDetail, `No se pudo cargar la sesión: ${error.message}`);
  }
}

async function refreshHistory() {
  setText(els.historyNotice, "Cargando historial…");

  try {
    const sessions = await api("/api/sessions?limit=50");
    renderSessions(sessions);
    setText(els.historyNotice, `${sessions.length} sesión(es). Máximo 50 por consulta.`);
  } catch (error) {
    renderSessions([]);
    setText(els.historyNotice, `No se pudo cargar el historial: ${error.message}`);
  }
}

els.refreshHistory.addEventListener("click", refreshHistory);
els.start.addEventListener("click", startMonitoring);
els.stop.addEventListener("click", stopMonitoring);
els.recalibrate.addEventListener("click", recalibrate);

const avatar = createAvatar(els.avatarContainer);

window.addEventListener("beforeunload", () => {
  if (state.socket) state.socket.close();
});

await refreshState();
connectWebSocket();
await refreshHistory();
