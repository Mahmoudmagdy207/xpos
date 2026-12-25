"use strict";
const { contextBridge, ipcRenderer } = require("electron");

contextBridge.exposeInMainWorld("sync", {
	pair: (args) => ipcRenderer.invoke("pair", args),
	now: () => ipcRenderer.invoke("sync"),
	onStatus: (fn) => ipcRenderer.on("status", (_e, s) => fn(s)),
});
