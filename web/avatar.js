// Acompañante virtual 2D pseudo-holográfico.
// SVG puro, sin build, sin dependencias externas, sin voz.
// Reacciona a estado, evaluación, calibración, eventos y alertas.

export function createAvatar(container) {
  if (!container) {
    return {
      mount: () => null,
      update() {},
      event() {},
      alert() {},
    };
  }

  const prefersReduced = window.matchMedia(
    "(prefers-reduced-motion: reduce)",
  ).matches;

  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  svg.setAttribute("viewBox", "0 0 200 220");
  svg.setAttribute("aria-label", "Acompañante virtual");
  svg.setAttribute("role", "img");
  svg.setAttribute("class", "avatar-svg avatar--stopped");

  const ns = "http://www.w3.org/2000/svg";

  const defs = document.createElementNS(ns, "defs");
  const gradient = document.createElementNS(ns, "radialGradient");
  gradient.setAttribute("id", "vc-aura");
  gradient.setAttribute("cx", "50%");
  gradient.setAttribute("cy", "50%");
  gradient.setAttribute("r", "50%");
  const stop0 = document.createElementNS(ns, "stop");
  stop0.setAttribute("offset", "0%");
  stop0.setAttribute("stop-color", "currentColor");
  stop0.setAttribute("stop-opacity", "0.4");
  const stop1 = document.createElementNS(ns, "stop");
  stop1.setAttribute("offset", "100%");
  stop1.setAttribute("stop-color", "currentColor");
  stop1.setAttribute("stop-opacity", "0");
  gradient.append(stop0, stop1);
  defs.appendChild(gradient);
  svg.appendChild(defs);

  const aura = document.createElementNS(ns, "circle");
  aura.setAttribute("class", "aura");
  aura.setAttribute("cx", "100");
  aura.setAttribute("cy", "100");
  aura.setAttribute("r", "78");
  svg.appendChild(aura);

  const head = document.createElementNS(ns, "circle");
  head.setAttribute("class", "head");
  head.setAttribute("cx", "100");
  head.setAttribute("cy", "100");
  head.setAttribute("r", "64");
  svg.appendChild(head);

  const eyesGroup = document.createElementNS(ns, "g");
  eyesGroup.setAttribute("class", "eyes");

  const makeEye = (cx) => {
    const g = document.createElementNS(ns, "g");
    const eye = document.createElementNS(ns, "ellipse");
    eye.setAttribute("class", "eye");
    eye.setAttribute("cx", cx);
    eye.setAttribute("cy", "88");
    eye.setAttribute("rx", "14");
    eye.setAttribute("ry", "10");
    const pupil = document.createElementNS(ns, "circle");
    pupil.setAttribute("class", "pupil");
    pupil.setAttribute("cx", cx);
    pupil.setAttribute("cy", "88");
    pupil.setAttribute("r", "5");
    g.append(eye, pupil);
    eyesGroup.appendChild(g);
    return { eye, pupil };
  };

  const leftEye = makeEye(78);
  const rightEye = makeEye(122);
  svg.appendChild(eyesGroup);

  const makeBrow = (d) => {
    const brow = document.createElementNS(ns, "path");
    brow.setAttribute("class", "brow");
    brow.setAttribute("d", d);
    brow.setAttribute("fill", "none");
    brow.setAttribute("stroke", "currentColor");
    brow.setAttribute("stroke-width", "2");
    brow.setAttribute("stroke-linecap", "round");
    svg.appendChild(brow);
    return brow;
  };

  makeBrow("M 68 72 Q 78 66 88 72");
  makeBrow("M 112 72 Q 122 66 132 72");

  const mouth = document.createElementNS(ns, "path");
  mouth.setAttribute("class", "mouth");
  mouth.setAttribute("d", "M 85 122 Q 100 130 115 122");
  mouth.setAttribute("fill", "none");
  mouth.setAttribute("stroke", "currentColor");
  mouth.setAttribute("stroke-width", "2.5");
  mouth.setAttribute("stroke-linecap", "round");
  svg.appendChild(mouth);

  container.appendChild(svg);

  const statusText = document.createElement("p");
  statusText.className = "avatar-status";
  statusText.textContent = "Detenido";
  container.appendChild(statusText);

  const labels = {
    STOPPED: "Detenido",
    STARTING: "Iniciando…",
    RUNNING: "Activo",
    STOPPING: "Deteniéndose…",
    ERROR: "Error",
    CALIBRATING: "Calibrando…",
    PAUSED: "Pausado",
    NORMAL: "Normal",
    WARNING: "Precaución",
    FATIGUE: "Fatiga",
  };

  const stateText = {
    NORMAL: "Indicadores dentro de lo esperado.",
    WARNING: "Indicadores de precaución.",
    FATIGUE: "Indicadores de fatiga detectados.",
  };

  let activeFlashTimer = null;
  let currentVisual = "stopped";

  function applyVisualClass(extraClass) {
    const classes = ["avatar-svg", `avatar--${currentVisual}`];
    if (extraClass) classes.push(extraClass);
    svg.setAttribute("class", classes.join(" "));
  }

  function setVisualClass(status) {
    currentVisual = status;
    applyVisualClass();
    statusText.textContent = labels[status] || labels.STOPPED;

    if (status === "stopped" || status === "fatigue") {
      eyesGroup.classList.add("eyes--closed");
    } else {
      eyesGroup.classList.remove("eyes--closed");
    }
  }

  function flash(kind) {
    if (activeFlashTimer) return;
    const previousText = statusText.textContent;
    applyVisualClass(`is-flashing-${kind}`);
    statusText.textContent = kind === "alert" ? "Alerta" : "Evento";
    activeFlashTimer = setTimeout(() => {
      activeFlashTimer = null;
      applyVisualClass();
      statusText.textContent = previousText;
    }, 900);
  }

  function update(status, assessment, calibration) {
    let visual = "stopped";

    if (status === "ERROR") {
      visual = "error";
    } else if (status === "STOPPED") {
      visual = "stopped";
    } else if (status === "STARTING" || status === "STOPPING") {
      visual = "calibrating";
    } else if (calibration && !calibration.completed) {
      visual = "calibrating";
    } else if (assessment) {
      if (assessment.state === "FATIGUE") visual = "fatigue";
      else if (assessment.state === "WARNING") visual = "warning";
      else if (assessment.state === "NORMAL") visual = "normal";
    }

    setVisualClass(visual);

    if (assessment && stateText[assessment.state]) {
      statusText.textContent = `${labels[visual] || labels.STOPPED} — ${stateText[assessment.state]}`;
    }

    return visual;
  }

  function onEvent(payload) {
    if (!payload) return;
    flash("event");
  }

  function onAlert(payload) {
    if (!payload) return;
    flash("alert");
  }

  if (prefersReduced) {
    svg.classList.add("reduced-motion");
  }

  return {
    mount: () => svg,
    update,
    event: onEvent,
    alert: onAlert,
  };
}
