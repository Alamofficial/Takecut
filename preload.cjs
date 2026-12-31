const { contextBridge, ipcRenderer, webUtils } = require("electron");
const call = (action, payload) => ipcRenderer.invoke("studio", action, payload);
contextBridge.exposeInMainWorld("studio", {
  listenTake: i=>call("listenTake",i),
  decide: values=>call("decide",values),
  install: ()=>call("install"),
  models: ()=>call("models"),
  state: () => call("state"),
  clearSpeechCache: () => call("clearSpeechCache"),
  choose: (kind) => call("choose", kind),
  drop: (files) =>
    call(
      "drop",
      Array.from(files)
        .slice(0, 2)
        .map((f) => webUtils.getPathForFile(f)),
    ),
  save: (options) => call("save", options),
  cloud: (input) => call("cloud", input),
  folder: (reset) => call("folder", reset),
  start: (options) => call("start", options),
  cancel: () => call("cancel"),
  result: (id, action) => call("result", { id, action }),
  clear: () => call("clear"),
  benchmark: () => call("benchmark"),
  listen: (fn) => ipcRenderer.on("status", (_e, msg) => fn(msg)),
});
