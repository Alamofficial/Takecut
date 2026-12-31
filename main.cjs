"use strict";
const {
  app,
  BrowserWindow,
  ipcMain,
  dialog,
  shell,
  safeStorage,
  session,
} = require("electron");
const path = require("node:path");
const fs = require("node:fs");
const crypto = require("node:crypto");
const os = require("node:os");
const { spawn } = require("node:child_process");
const { createInterface } = require("node:readline");
const { pathToFileURL } = require("node:url");
const root = __dirname,
  backend = path.join(root, "backend");
const homepage = pathToFileURL(path.join(root, "ui", "index.html")).href;
const makeId = () => crypto.randomUUID();
const defaults = {
  gap: 150,
  speed:"balanced", batchSize:0, reuse:true,
  recognizer:"small", review:true, repeats:true, denoise:false, captions:true, cuda:false,
  device: "auto",
  wav: true,
  report: false,
  normalize: false,
  auto: false,
  retakes: true,
  careful: true,
  folder: "",
  online: false,
  model: "gemini-3.5-flash-lite",
};
const chosen = new Map();
let installing=false;
let win,
  cfg,
  dataPath,
  active,
  hardware = "Windows graphics",
  quitting = false;
const selected = new Set([
  "speed","batchSize","reuse",
  "review","repeats","denoise","cuda","captions","recognizer",
  "gap",
  "device",
  "wav",
  "report",
  "normalize",
  "auto",
  "retakes",
  "careful",
  "online",
]);
function update(input) {
  for (const [key, val] of Object.entries(input || {})) {
    if (!selected.has(key)) continue;
    if(key==="speed"){
      if(["fast","balanced","precise"].includes(val))cfg.options.speed=val;
    } else if(key==="batchSize"){
      if([0,1,2,4,8].includes(val))cfg.options.batchSize=val;
    } else if (key === "recognizer"){
      if(["small","large","tara","quick"].includes(val))cfg.options.recognizer=val;
    } else if (key === "gap")
      cfg.options.gap = Math.max(80, Math.min(400, Number(val) || 80));
    else if (key === "device") {
      if (["auto", "cpu", "gpu"].includes(val)) cfg.options.device = val;
    } else if (typeof val === "boolean") cfg.options[key] = val;
  }
  if (!cfg.secret) cfg.options.online = false;
}
function readSettings() {
  dataPath = path.join(app.getPath("userData"), "studio3.json");
  let saved = {};
  try {
    saved = JSON.parse(fs.readFileSync(dataPath, "utf8"));
  } catch {}
  cfg = {
    options: { ...defaults },
    secret: saved.secret || "",
    history: [],
    score: null,
  };
  if (Array.isArray(saved.history))
    cfg.history = saved.history
      .filter(
        (x) =>
          x &&
          typeof x.output === "string" &&
          path.extname(x.output).toLowerCase() === ".aup3",
      )
      .slice(0, 25);
  if (saved.hardware === hardware) cfg.score = saved.score || null;
  if (typeof saved.options?.folder === "string")
    cfg.options.folder = saved.options.folder;
  if (/^gemini-[a-z0-9.-]+$/.test(saved.options?.model))
    cfg.options.model = saved.options.model;
  update(saved.options);
}
function persist() {
  fs.writeFileSync(dataPath + ".tmp", JSON.stringify({ ...cfg, hardware }));
  fs.renameSync(dataPath + ".tmp", dataPath);
}
function localWhisperStatus() {
  const dir = path.join(process.env.LOCALAPPDATA, "TakeCut", "models", "large-v3");
  try {
    const bytes = fs.statSync(path.join(dir, "model.bin")).size;
    const config = JSON.parse(fs.readFileSync(path.join(dir, "preprocessor_config.json"), "utf8"));
    if (!bytes || config.feature_size !== 128) return null;
    for (const file of ["config.json", "tokenizer.json"]) {
      if (!fs.statSync(path.join(dir, file)).size) return null;
    }
    return bytes === 814054531 ? "Whisper Large v3 Turbo INT8" : "Whisper Large v3";
  } catch {
    return null;
  }
}
function info() {
  return {
    localWhisper: localWhisperStatus(),
    tara:fs.existsSync(path.join(process.env.LOCALAPPDATA,"TakeCut","tara","ready")),
    options: cfg.options,
    history: cfg.history,
    hardware,
    score: cfg.score,
    hasKey: !!cfg.secret,
    version: app.getVersion(),
  };
}
function register(files) {
  const added = [];
  for (const name of files) {
    if (!name || !path.isAbsolute(name) || !fs.statSync(name).isFile())
      throw Error("Drop a saved project or script file.");
    const ext = path.extname(name).toLowerCase();
    const kind =
      [".aup3",".wav",".mp3",".m4a",".flac",".aac",".ogg",".opus",".wma"].includes(ext)
        ? "audio"
        : [".docx", ".txt"].includes(ext)
          ? "script"
          : null;
    if (!kind)
      throw Error("Choose an AUP3 project or audio recording, plus an optional DOCX or TXT script.");
    if (added.some((x) => x.kind === kind))
      throw Error("Select just one file of each type.");
    added.push({
      id: makeId(),
      name: path.basename(name),
      size: fs.statSync(name).size,
      kind,
      path: name,
    });
  }
  for (const item of added) chosen.set(item.id, item);
  return added;
}
function send(msg) {
  if (win && !win.isDestroyed()) win.webContents.send("status", msg);
}
function worker(data) {
  if (active) throw Error("An edit is already running.");
  if (cfg.options.retakes && cfg.options.recognizer==="tara"&&!info().tara)throw Error("Install Tara in Settings first, or select Whisper Small.");
  const audio = chosen.get(data.audio),
    script = chosen.get(data.script);
  if (audio?.kind !== "audio" || (data.script && script?.kind !== "script"))
    throw Error("Choose the source files again.");
  let key = "";
  if (cfg.options.online && cfg.options.retakes && cfg.secret) {
    try {
      key = safeStorage.decryptString(Buffer.from(cfg.secret, "base64"));
    } catch {
      throw Error("Save your review key again or turn off online review.");
    }
  }
  const work = fs.mkdtempSync(path.join(os.tmpdir(), "TakeCut-"));
  const job = (active = {
    work,
    started: Date.now(),
    cancel: false,
    deviceName: "CPU",
    deviceNote: "",
  });
  const child = spawn(
    path.join(backend, "engine", "python.exe"),
    ["-B", path.join(backend, "main.py")],
    {
      windowsHide: true,
      cwd: work,
      stdio: ["pipe", "pipe", "ignore"],
    },
  );
  let result;
  child.stdin.on("error", () => {});
  child.on("error", () => {
    result = {
      error:
        "Cannot launch the editor. Extract the complete ZIP and try again.",
    };
  });
  createInterface({ input: child.stdout }).on("line", (line) => {
    let msg;
    try {
      msg = JSON.parse(line);
    } catch {
      return;
    }
    if(msg.review)job.rows=msg.review;
    if (msg.output || msg.error) result = msg;
    else {
      if (msg.score) cfg.score = msg.score;
      if (msg.deviceName) {
        job.deviceName = msg.deviceName;
        job.deviceNote = msg.deviceNote || "";
      }
      if (msg.workers) job.workers = msg.workers;
      send(msg);
    }
  });
  child.once("close", () => {
    try {
      if (result?.output) {
        const entry = {
          ...result,
          id: makeId(),
          date: Date.now(),
          device: job.deviceName,
          note: job.deviceNote,
          seconds: Math.round((Date.now() - job.started) / 1000),
          file: path.basename(result.output),
        };
        cfg.history.unshift(entry);
        cfg.history = cfg.history.slice(0, 25);
        let preview = "";
        try {
          preview = fs
            .readFileSync(path.join(work, "preview.wav"))
            .toString("base64");
        } catch {}
        let removed = "";
        try {
          removed = fs
            .readFileSync(path.join(work, "removed.wav"))
            .toString("base64");
        } catch {}
        try {
          persist();
        } catch {
          entry.note = "Export saved. History could not be updated.";
        }
        send({ done: entry, preview, removed });
      } else
        send({
          error: job.cancel
            ? "Cancelled"
            : result?.error ||
              "The audio engine stopped. Check available space and try CPU mode.",
        });
    } finally {
      active = null;
      fs.rm(
        work,
        { recursive: true, force: true, maxRetries: 6, retryDelay: 350 },
        () => {
          if (quitting) app.quit();
        },
      );
    }
  });
  child.stdin.end(
    JSON.stringify({
      ...cfg.options,
      audio: audio.path,
      script: script?.path || "",
      score: cfg.score,
      work,
      key,
    }) + "\n",
  );
}
function cancel() {
  if (active) {
    fs.writeFileSync(path.join(active.work, "cancel"), "");
    active.cancel = true;
  }
}
async function dispatch(action, data) {
  switch (action) {
    case "listenTake":{
      const row=active?.rows?.[data]
      if(!row||!Number.isInteger(data))throw Error("No active take.")
      const fd=fs.openSync(path.join(active.work,"analysis.raw"),"r")
      const start=Math.round(row.a*16000), n=Math.min(16000*120,Math.round(row.b*16000)-start)
      const buf=Buffer.alloc(n*4)
      try{fs.readSync(fd,buf,0,buf.length,start*4)}finally{fs.closeSync(fd)}
      return new Float32Array(buf.buffer,buf.byteOffset,n)
    }
    case "decide":{
      if(!active?.rows || !Array.isArray(data)||data.length!==active.rows.length||data.some(b=>typeof b!=="boolean")||!data.some(Boolean))throw Error("Keep at least one take.")
      const dest=path.join(active.work,"decisions.json")
      fs.writeFileSync(dest+".tmp",JSON.stringify(data));fs.renameSync(dest+".tmp",dest)
      active.rows=null
      return true
    }
    case "install":{
      if(active||installing)throw Error("Finish the current operation first.")
      const confirm=await dialog.showMessageBox(win,{type:"question",buttons:["Cancel","Download Tara"],defaultId:0,cancelId:0,message:"Install the optional Hinglish model?",detail:"Downloads Tara (3.09 GB) from Hugging Face and Python packages from PyPI. Keep 10 GB free. Audio stays local. Model inference may be slow on CPU."})
      if(confirm.response!==1)return info()
      installing=true
      try{
        await new Promise((resolve,reject)=>{
          const proc=spawn(path.join(backend,"voice","python.exe"),["-B","-X","utf8","-u",path.join(backend,"install_tara.py")],{windowsHide:true,stdio:["ignore","pipe","ignore"]})
          let last=""
          createInterface({input:proc.stdout}).on("line",line=>{last=line;send({setup:line})})
          proc.on("error",reject);proc.on("close",code=>code?reject(Error(last||"Install failed.")):resolve())
        })
      }finally{installing=false}
      return info()
    }
    case "models":{
      const dir=path.join(process.env.LOCALAPPDATA,"TakeCut","models","large-v3")
      fs.mkdirSync(dir,{recursive:true});await shell.openPath(dir);return true
    }
    case "clearSpeechCache": {
      if (active) throw Error("Finish your edit before clearing saved timings.");
      const dir = path.join(process.env.LOCALAPPDATA,"TakeCut","speech-cache-v1");
      if (!fs.existsSync(dir)) return 0;
      const files=fs.readdirSync(dir).filter(name=>/^[a-f0-9]{64}\.tcw$/.test(name));
      for (const file of files) fs.unlinkSync(path.join(dir,file));
      return files.length;
    }
    case "state":
      return info();
    case "choose": {
      const audio = data === "audio";
      const { filePaths } = await dialog.showOpenDialog(win, {
        properties: ["openFile"],
        filters: [
          {
            name: audio ? "Voice recording or Audacity project" : "Voiceover script",
            extensions: audio ? ["aup3","wav","mp3","m4a","flac","aac","ogg","opus","wma"] : ["docx", "txt"],
          },
        ],
      });
      return register(filePaths);
    }
    case "drop":
      return register(data);
    case "save":
      update(data);
      persist();
      return info();
    case "folder": {
      if (data === true) cfg.options.folder = "";
      else {
        const res = await dialog.showOpenDialog(win, {
          properties: ["openDirectory", "createDirectory"],
        });
        if (!res.canceled) cfg.options.folder = res.filePaths[0];
      }
      persist();
      return info();
    }
    case "cloud": {
      if (data.remove) {
        cfg.secret = "";
        cfg.options.online = false;
      } else {
        if (!/^gemini-[a-z0-9.-]{1,80}$/.test(data.model))
          throw Error("Enter a valid Gemini model name.");
        if (data.key) {
          if (!safeStorage.isEncryptionAvailable())
            throw Error("Windows encryption is unavailable.");
          if (data.key.length > 512 || data.key.length < 12)
            throw Error("Check the API key and try again.");
          cfg.secret = safeStorage.encryptString(data.key).toString("base64");
        }
        cfg.options.model = data.model;
        cfg.options.online = !!cfg.secret && !!data.enabled;
      }
      persist();
      return info();
    }
    case "start":
      update(data.options);
      persist();
      worker(data);
      return true;
    case "cancel":
      cancel();
      return true;
    case "clear":
      cfg.history = [];
      persist();
      return info();
    case "benchmark":
      cfg.score = null;
      persist();
      return info();
    case "result": {
      const item = cfg.history.find((x) => x.id === data.id);
      if (!item || !fs.existsSync(item.output))
        throw Error("The project was moved or deleted.");
      if (data.action === "show") shell.showItemInFolder(item.output);
      else if (data.action === "open") {
        const error = await shell.openPath(item.output);
        if (error)
          throw Error("Open the project from its folder using Audacity.");
      }
      return true;
    }
  }
  throw Error("Unknown command.");
}
async function start() {
  app.setAppUserModelId("studio.takecut.editor");
  session.defaultSession.setPermissionRequestHandler((_wc, _p, allow) =>
    allow(false),
  );
  session.defaultSession.setPermissionCheckHandler(() => false);
  session.defaultSession.on("will-download", (e) => e.preventDefault());
  try {
    const gpu = await Promise.race([
      app.getGPUInfo("complete"),
      new Promise((r) => setTimeout(() => r({}), 4000)),
    ]);
    const d = gpu.gpuDevice?.[0];
    hardware = d?.deviceString || gpu.auxAttributes?.glRenderer || hardware;
    hardware = hardware
      .replace(/^ANGLE \([^,]+, /, "")
      .split(/ Direct3D| vs_5_|, D3D/)[0]
      .slice(0, 70);
  } catch {}
  readSettings();
  win = new BrowserWindow({
    width: 1190,
    height: 808,
    minWidth: 900,
    minHeight: 650,
    show: false,
    backgroundColor: "#0d1016",
    icon: path.join(root, "assets", "TakeCut.ico"),
    title: "TakeCut",
    titleBarStyle: "hidden",
    titleBarOverlay: { color: "#10131a", symbolColor: "#a8b2c5", height: 44 },
    webPreferences: {
      preload: path.join(root, "preload.cjs"),
      sandbox: true,
      contextIsolation: true,
      nodeIntegration: false,
      webSecurity: true,
      webviewTag: false,
      devTools: !app.isPackaged,
    },
  });
  win.removeMenu();
  win.webContents.setWindowOpenHandler(() => ({ action: "deny" }));
  win.webContents.on("will-navigate", (event) => event.preventDefault());
  win.webContents.on("will-attach-webview", (e) => e.preventDefault());
  win.webContents.on("before-input-event", (e, input) => {
    if (
      input.key === "F5" ||
      (input.control && input.key.toLowerCase() === "r")
    )
      e.preventDefault();
  });
  win.on("close", (e) => {
    if (active) {
      e.preventDefault();
      if (
        !quitting &&
        dialog.showMessageBoxSync(win, {
          type: "question",
          buttons: ["Keep editing", "Cancel and quit"],
          cancelId: 0,
          message: "An edit is running. Stop after the current step?",
        }) === 1
      ) {
        quitting = true;
        cancel();
        send({ stopping: true });
      }
    }
  });
  ipcMain.handle("studio", async (event, action, data) => {
    if (event.sender !== win.webContents || event.senderFrame?.url !== homepage)
      throw Error("Unknown window");
    try {
      return { data: await dispatch(action, data) };
    } catch (e) {
      return { error: e.message };
    }
  });
  win.once("ready-to-show", () => win.show());
  await win.loadFile(path.join(root, "ui", "index.html"));
}
if (!app.requestSingleInstanceLock()) app.quit();
else {
  app.on("second-instance", () => {
    if (win) {
      if (win.isMinimized()) win.restore();
      win.focus();
    }
  });
  app.whenReady().then(start);
  app.on("window-all-closed", () => app.quit());
}
