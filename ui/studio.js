"use strict";
const $ = (id) => document.getElementById(id);
const all = (q) => document.querySelectorAll(q);
const api = window.studio;
let state,
  files = {},
  editing = false,
  page = "home",
  lastPage = "home",
  timeout,
  countdown,
  toastTimer,
  timer,
  started,
  device = "",
  workers = 0,
  latest,
  raf;
const flags = ["auto", "wav", "report", "normalize", "retakes", "careful","review","repeats","denoise","cuda","captions"];
const time = (s) => {
  s = Math.round(s || 0);
  return (
    (s >= 3600 ? Math.floor(s / 3600) + ":" : "") +
    String(Math.floor(s / 60) % 60).padStart(2, "0") +
    ":" +
    String(s % 60).padStart(2, "0")
  );
};
const bytes = (n) =>
  n > 1073741824
    ? (n / 1073741824).toFixed(2) + " GB"
    : n > 1048576
      ? (n / 1048576).toFixed(1) + " MB"
      : Math.max(1, Math.round(n / 1024)) + " KB";
function toast(s) {
  if ($("prefs").open) {
    $("prefError").textContent = s;
    return;
  }
  $("toast").textContent = s;
  $("toast").hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => ($("toast").hidden = true), 5000);
}
async function request(p) {
  const reply = await p;
  if (reply.error) throw Error(reply.error);
  return reply.data;
}
window.addEventListener("unhandledrejection", (e) => {
  e.preventDefault();
  toast(e.reason.message || "Please try again.");
});
function on(id, fn) {
  $(id).onclick = fn;
}
function view(id) {
  if (id !== "done") $("preview").pause();
  page = id;
  if (id !== "recent") lastPage = id;
  for (const section of ["home", "recent", "busy", "done","takes"])
    $(section).hidden = section !== id;
  $("studio").classList.toggle("active", id !== "recent");
  $("history").classList.toggle("active", id === "recent");
  for (const button of ["settings", "online", "history"])
    $(button).disabled = editing;
  window.scrollTo(0, 0);
}
function showRecognizer() {
  const opt = state.options;
  for(const b of all("[data-speed]")){
    b.setAttribute("aria-pressed",String(b.dataset.speed===opt.speed));
    b.disabled=!opt.retakes;
  }
  const label = state.localWhisper;
  $("recognizer").querySelector('option[value="large"]').textContent = label ? label + " · Offline" : "Whisper Large v3 · Local model";
  $("recognizer").value=opt.recognizer;
  $("engineNote").textContent=({small:"Word timing and script alignment · ready offline",quick:"Single-pass decoding · faster, less context",large:label ? "Local files detected · word timing and script alignment" : "Check model files in Settings → Large v3 folder",tara:state.tara?"Tara checks uncertain takes against your script":"Install Tara in Model settings first"})[opt.recognizer];
}
window.addEventListener("focus", async () => {
  if (!state || editing) return;
  const latestInfo = await request(api.state());
  if (!editing && state.localWhisper !== latestInfo.localWhisper) {
    state.localWhisper = latestInfo.localWhisper;
    showRecognizer();
  }
});
function sync() {
  const opt = state.options;
  showRecognizer();
  $("recognizer").disabled=!opt.retakes;
  $("captions").disabled=!opt.retakes;
  $("review").disabled=!opt.retakes;
  for (const f of flags) $(f).checked = opt[f];
  if (Number($("gap").value) !== opt.gap) $("gap").value = opt.gap;
  $("ms").textContent = opt.gap + " ms";
  $("level").value = opt.gap - 80;
  all("[data-gap]").forEach((b) =>
    b.classList.toggle("on", Number(b.dataset.gap) === opt.gap),
  );
  all("[data-device]").forEach((b) => {
    b.classList.toggle("on", b.dataset.device === opt.device);
    b.setAttribute("aria-pressed", b.dataset.device === opt.device);
  });
  $("mode").textContent =
    opt.online && opt.retakes ? "Online review" : "Local mode";
  $("folder").textContent = opt.folder || "Same folder as project";
  $("folder").title = opt.folder || "";
  $("resetFolder").hidden = !opt.folder;
  $("deviceNote").textContent =
    opt.device === "gpu"
      ? "DirectML with automatic CPU fallback."
      : opt.device === "cpu"
        ? "Use CPU for all speech processing."
        : state.score
          ? "Auto selects " +
            (state.score.gpu < state.score.cpu * 0.98
              ? "DirectML GPU"
              : "CPU") +
            " on this PC."
          : "Tests GPU and CPU on first use.";
  redraw();
}
function redraw() {
  const { audio, script } = files;
  for (const kind of ["audio", "script"]) {
    const item = files[kind],
      isAudio = kind === "audio",
      slot = $(kind + "Slot");
    slot.classList.toggle("loaded", !!item);
    $(kind).title = item ? item.path : "";
    $("remove" + (isAudio ? "Audio" : "Script")).hidden = !item;
    slot.querySelector("b").textContent = item ? "✓" : "+";
    $(kind + "Name").textContent = item
      ? item.name
      : isAudio
        ? "Voice recording"
        : "Script ";
    if (!item && !isAudio) {
      const tag = document.createElement("small");
      tag.textContent = "Optional";
      $("scriptName").append(tag);
    }
    $(kind + "Sub").textContent = item
      ? bytes(item.size) + " · "
      : isAudio
        ? "AUP3, WAV, MP3 or "
        : "Drop .docx / .txt or ";
    const action = document.createElement("em");
    action.textContent = item ? "replace" : "browse";
    $(kind + "Sub").append(action);
  }
  const ret = state.options.retakes;
  $("help").textContent = !ret
    ? "Pause-only mode keeps detected speech and skips script review."
    : script
      ? "Script mode uses your text to check for restarts."
      : audio
        ? "No script selected. Repeats will be matched by sound and words."
        : "No script? Add just the project to detect repeats by sound.";
  $("startLabel").textContent = ret && state.options.recognizer==="tara"&&!state.tara?"Set up Accuracy+":ret && state.options.review ? "Analyze takes" : ret
    ? audio && !script
      ? "Clean without script"
      : "Clean voiceover"
    : "Trim pauses";
  $("retakeHint").textContent = ret
    ? "Prefer the last complete take"
    : "Keep all detected takes";
}
function pauseAuto() {
  clearInterval(timeout);
  countdown = 0;
  $("cancelAuto").hidden = true;
  if (state) redraw();
}
function schedule() {
  pauseAuto();
  if (
    !(
      state.options.auto &&
      files.audio &&
      files.script &&
      state.options.retakes
    )
  )
    return;
  countdown = 5;
  $("cancelAuto").hidden = false;
  const tick = () => {
    if (!countdown) {
      pauseAuto();
      start();
      return;
    }
    $("startLabel").textContent = "Start now (" + countdown-- + "s)";
  };
  tick();
  timeout = setInterval(tick, 1000);
}
async function change(data) {
  pauseAuto();
  Object.assign(state.options, data);
  sync();
  await request(api.save(data));
}
function attach(items) {
  if (!items.length) return;
  for (const item of items) files[item.kind] = item;
  view("home");
  schedule();
}
async function choose(kind) {
  pauseAuto();
  attach(await request(api.choose(kind)));
}
for (const kind of ["audio", "script"]) on(kind, () => choose(kind));
on("removeAudio", () => {
  delete files.audio;
  pauseAuto();
});
on("removeScript", () => {
  delete files.script;
  pauseAuto();
});
on("cancelAuto", pauseAuto);
let hover = 0;
window.ondragenter = (e) => {
  e.preventDefault();
  if (!editing && !document.querySelector("dialog[open]")) {
    hover++;
    $("overlay").hidden = false;
  }
};
window.ondragover = (e) => {
  e.preventDefault();
};
window.ondragleave = (e) => {
  if (--hover <= 0) {
    hover = 0;
    $("overlay").hidden = true;
  }
};
window.ondrop = async (e) => {
  e.preventDefault();
  hover = 0;
  $("overlay").hidden = true;
  if (editing || document.querySelector("dialog[open]")) return;
  pauseAuto();
  if (e.dataTransfer.files.length > 2)
    return toast("Drop one project and one optional script.");
  attach(await request(api.drop(e.dataTransfer.files)));
};
flags
  .filter((f) => !["careful","denoise","cuda","repeats"].includes(f))
  .forEach(
    (f) =>
      ($(f).onchange = async () => {
        const checked = $(f).checked;
        await change({ [f]: checked });
        if (f === "auto" && checked) schedule();
      }),
  );
$("gap").oninput = () => {
  pauseAuto();
  state.options.gap = Number($("gap").value);
  sync();
};
$("gap").onchange = () => change({ gap: Number($("gap").value) });
all("[data-gap]").forEach(
  (b) => (b.onclick = () => change({ gap: Number(b.dataset.gap) })),
);
all("[data-device]").forEach(
  (b) => (b.onclick = () => change({ device: b.dataset.device })),
);
on("reset", () =>
  change({ gap: 80, normalize: false, retakes: true, device: "auto" }),
);
async function folder(reset) {
  pauseAuto();
  state = await request(api.folder(reset));
  sync();
}
on("change", () => folder(false));
on("resetFolder", () => folder(true));
function settings() {
  if (editing) return;
  pauseAuto();
  $("key").value = "";
  $("key").placeholder = state.hasKey
    ? "Saved key · leave blank to keep"
    : "Gemini API key";
  $("prefError").textContent = "";
  $("model").value = state.options.model;
  $("enabled").checked = state.options.online;
  $("careful").checked = state.options.careful;
  $("batchSize").value=String(state.options.batchSize);
  $("reuse").checked=state.options.reuse;
  $("clearSpeechCache").textContent="Clear saved transcripts";
  for(const k of ["denoise","cuda","repeats"])$(k).checked=state.options[k];
  $("taraState").textContent=state.tara?"Tara installed · select Accuracy+ in Studio":"Optional 3.09 GB model plus local runtime";
  $("cloudbox").hidden = !$("enabled").checked;
  $("forget").hidden = !state.hasKey;
  $("hardware").textContent = state.hardware + (state.options.cuda?" · CUDA requested":" · CPU recognition");
  const s = state.score;
  $("bench").textContent = s
    ? "Detection per test batch · CPU " + s.cpu + " ms · GPU " + s.gpu + " ms"
    : "Auto compares DirectML with CPU at the start of your next edit.";
  $("retest").hidden = !s;
  if (!$("prefs").open) $("prefs").showModal();
}
on("retest", async () => {
  state = await request(api.benchmark());
  sync();
  settings();
});
for (const id of ["deviceInfo", "settings", "online"]) on(id, settings);
$("enabled").onchange = () => {
  $("cloudbox").hidden = !$("enabled").checked;
};
on("save", async () => {
  const enabled = $("enabled").checked;
  const key = $("key").value.trim();
  if (enabled && !key && !state.hasKey)
    return toast("Enter a Gemini key to enable online review.");
  const careful = $("careful").checked;
  state = await request(
    api.cloud({
      key: enabled ? key : "",
      model: enabled ? $("model").value.trim() : state.options.model,
      enabled,
    }),
  );
  await change({ careful,batchSize:Number($("batchSize").value),reuse:$("reuse").checked,repeats:$("repeats").checked,denoise:$("denoise").checked,cuda:$("cuda").checked });
  $("prefs").close();
});
on("forget", async () => {
  state = await request(api.cloud({ remove: true }));
  sync();
  settings();
});
on("close", () => $("prefs").close());
$("prefs").onclose = () => {
  $("key").value = "";
};
function setRuntime() {
  $("runtime").textContent =
    (device ? "Detection · " + device : "Local audio engine") +
    (workers ? "    /    Recognition · " + workers + " CPU workers" : "");
}
async function start() {
  if (editing || !state) return;
  pauseAuto();
  if(state.options.retakes&&state.options.recognizer==="tara"&&!state.tara){settings();return;}
  if (!files.audio) {
    await choose("audio");
    return;
  }
  editing = true;
  $("toast").hidden = true;
  $("cancel").disabled = false;
  $("cancel").textContent = "Cancel edit";
  $("jobFile").textContent = files.audio.name;
  $("status").textContent = "Starting the audio engine";
  $("progress").value = 0;
  $("percent").textContent = "0%";
  started = Date.now();
  device = "";
  workers = 0;
  setRuntime();
  $("timer").textContent = "00:00";
  timer = setInterval(
    () => ($("timer").textContent = time((Date.now() - started) / 1000)),
    500,
  );
  view("busy");
  motion();
  try {
    await request(
      api.start({
        audio: files.audio.id,
        script: files.script?.id,
        options: state.options,
      }),
    );
  } catch (e) {
    stopBusy();
    view("home");
    toast(e.message);
  }
}
on("start", start);
function stopBusy() {
  editing = false;
  clearInterval(timer);
  cancelAnimationFrame(raf);
}
function stopping() {
  $("cancel").disabled = true;
  $("cancel").textContent = "Stopping after this step…";
}
on("cancel", async () => {
  await request(api.cancel());
  stopping();
});
api.listen(async (msg) => {
  if(msg.setup){$("taraState").textContent=msg.setup;return}
  if(msg.review){showTakes(msg.review);return}
  if (msg.stopping) stopping();
  if (msg.progress !== undefined) {
    $("progress").value = msg.progress;
    $("percent").textContent = Math.floor(msg.progress) + "%";
    $("status").textContent = msg.message;
  }
  if (msg.deviceName) {
    device = msg.deviceName;
    setRuntime();
  }
  if (msg.workers) {
    workers = msg.workers;
    setRuntime();
  }
  if (msg.score) state.score = msg.score;
  if (msg.error || msg.done) {
    stopBusy();
    if (msg.error) {
      view("home");
      sync();
      toast(
        msg.error === "Cancelled"
          ? "Edit cancelled. Your source is safe."
          : msg.error,
      );
      return;
    }
    latest = msg.done;
    state.history.unshift(latest);
    state.history = state.history.slice(0, 25);
    completed(latest, msg.preview, msg.removed);
  }
});
let reel = {};
function switchReel(removed) {
  $("listenClean").classList.toggle("on", !removed);
  $("listenRemoved").classList.toggle("on", removed);
  loadPreview(removed ? reel.removed : reel.clean);
}
on("listenClean", () => switchReel(false));
on("listenRemoved", () => switchReel(true));
on("retry", () => {
  clearPreview();
  reel = {};
  view("home");
  sync();
});
function completed(item, data, removed) {
  $("filename").textContent = item.file;
  $("before").textContent = time(item.original);
  $("after").textContent = time(item.duration);
  $("cutCount").textContent = item.cuts;
  $("elapsed").textContent = time(item.seconds);
  $("summary").textContent = [
    item.guided
      ? "With script"
      : state.options.retakes
        ? "Without script"
        : "Pauses only",
    item.device + " detection",
    item.sampleRate / 1000 + " kHz",
    item.channels === 1 ? "Mono" : "Stereo",
    "AUP3" + (item.wav ? " + WAV" : "") + (item.report ? " + CSV" : "")+(item.captions?" + SRT":""),
  ].join("  ·  ");
  $("notice").textContent = [
    item.engineNotice,
    item.note,
    item.mode === "Local"
      ? ""
      : item.mode === "Online"
        ? "Online review completed."
        : item.mode,
  ]
    .filter(Boolean)
    .join(" ");
  view("done");
  $("listen").hidden = !data;
  reel = { clean: data, removed };
  $("listenRemoved").hidden = !removed;
  if (data) switchReel(false);
}
function newEdit() {
  clearPreview();
  reel = {};
  files = {};
  pauseAuto();
  view("home");
  sync();
}
on("new", newEdit);
for (const action of ["show", "open"])
  on(action, () => request(api.result(latest.id, action)));
on("studio", () => view(lastPage));
function recent() {
  pauseAuto();
  view("recent");
  $("list").replaceChildren();
  $("clear").hidden = !state.history.length;
  if (!state.history.length) {
    const el = document.createElement("p");
    el.className = "panel empty";
    el.textContent = "Your finished edits will appear here.";
    $("list").append(el);
  }
  for (const item of state.history) {
    const el = document.createElement("div");
    el.className = "panel entry";
    const image = document.createElement("i");
    image.append(icon("wave"));
    const text = document.createElement("div");
    text.className = "recentText";
    const name = document.createElement("strong");
    name.textContent = item.file;
    name.title = item.output;
    const sub = document.createElement("p");
    sub.textContent =
      new Date(item.date).toLocaleString() +
      "   ·   " +
      time(item.original) +
      " → " +
      time(item.duration);
    text.append(name, sub);
    el.append(image, text);
    for (const action of ["show", "open"]) {
      const btn = document.createElement("button");
      btn.className = action === "open" ? "secondary" : "text";
      btn.textContent = action === "open" ? "Open project" : "Show in folder";
      btn.onclick = () => request(api.result(item.id, action));
      el.append(btn);
    }
    $("list").append(el);
  }
}
on("history", recent);
on("clear", () => $("confirm").showModal());
on("back", () => $("confirm").close());
on("yes", async () => {
  state = await request(api.clear());
  $("confirm").close();
  if (lastPage === "done") {
    files = {};
    clearPreview();
    reel = {};
    sync();
    lastPage = "home";
  }
  recent();
});
window.onkeydown = (e) => {
  if (editing || document.querySelector("dialog[open]")) return;
  if (e.ctrlKey && e.key.toLowerCase() === "o") {
    e.preventDefault();
    choose("audio");
  }
  if (e.ctrlKey && e.key === "Enter" && page === "home") start();
  if (e.key === "Escape") {
    pauseAuto();
    view(lastPage);
  }
};

function ribbon(canvas, phase) {
  const c = canvas.getContext("2d"),
    w = canvas.width,
    h = canvas.height;
  c.clearRect(0, 0, w, h);
  const stroke = c.createLinearGradient(0, 0, w, 0);
  for (const [stop, color] of [
    [0, "#5ce9c900"],
    [0.21, "#4eecca"],
    [0.46, "#6dc6ea"],
    [0.73, "#b096ff"],
    [1, "#9381ff00"],
  ])
    stroke.addColorStop(stop, color);
  c.strokeStyle = stroke;
  c.lineWidth = 1.4;
  for (let i = 0; i < 45; i++) {
    c.beginPath();
    const k = i / 44;
    for (let x = 0; x <= w; x += 3) {
      const p = x / w;
      const amp = Math.sin(p * Math.PI) ** 1.5;
      const a =
        Math.sin(p * 17 + k * 2.5 + phase) * 0.47 +
        Math.sin(p * 10 - k * 1.3 + phase * 0.45) * 0.27;
      const b = Math.cos(p * 23 - k * 3.2 + phase) * 0.18;
      const y = h * (0.51 + amp * (a + b + 0.33 * (k - 0.5)) * 0.55);
      if (!x) c.moveTo(x, y);
      else c.lineTo(x, y);
    }
    c.globalAlpha = 0.2 + 0.39 * Math.pow(k, 4);
    c.stroke();
  }
  c.globalAlpha = 1;
}
function motion() {
  ribbon($("motion"), (Date.now() - started) / 720);
  if (editing) raf = requestAnimationFrame(motion);
}
const audio = $("preview");
let values = [],
  previewURL;
function clearPreview() {
  audio.pause();
  audio.removeAttribute("src");
  audio.load();
  if (previewURL) URL.revokeObjectURL(previewURL);
  previewURL = null;
  values = [];
}
function loadPreview(data) {
  clearPreview();
  const bytes = Uint8Array.fromBase64(data);
  previewURL = URL.createObjectURL(new Blob([bytes], { type: "audio/wav" }));
  audio.src = previewURL;
  const raw = new Int16Array(bytes.buffer, 44),
    n = 200;
  for (let i = 0; i < n; i++) {
    let peak = 0;
    for (
      let j = Math.floor((i * raw.length) / n);
      j < ((i + 1) * raw.length) / n;
      j++
    )
      peak = Math.max(peak, Math.abs(raw[j]));
    values.push(peak);
  }
  const max = Math.max(1, ...values);
  values = values.map((x) => Math.max(0.07, Math.sqrt(x / max) * 0.95));
  const meta = new DataView(bytes.buffer);
  const duration = (bytes.length - 44) / meta.getUint32(28, true);
  $("length").textContent =
    duration >= 29.99 ? "First 00:30" : time(duration) + " preview";
  draw();
}
function draw() {
  const cv = $("peaks"),
    c = cv.getContext("2d");
  c.clearRect(0, 0, cv.width, cv.height);
  $("position").textContent = time(audio.currentTime);
  values.forEach((val, i) => {
    c.fillStyle =
      i / values.length <= audio.currentTime / (audio.duration || 1)
        ? "#65e7c2"
        : "#637285";
    const h = val * cv.height;
    c.fillRect((i * cv.width) / values.length, (cv.height - h) / 2, 4, h);
  });
}
on("play", () => (audio.paused ? audio.play() : audio.pause()));
audio.onplay = () => $("play").replaceChildren(icon("pause"));
audio.onpause = () => $("play").replaceChildren(icon("play"));
audio.ontimeupdate = draw;
$("peaks").onclick = (e) => {
  if (audio.duration)
    audio.currentTime = (e.offsetX / $("peaks").clientWidth) * audio.duration;
};
ribbon($("art"), 0);
request(api.state()).then((x) => {
  state = x;
  $("appVersion").textContent = x.version;
  document.title = "TakeCut " + x.version;
  sync();
  document.body.dataset.ready = "yes";
});
