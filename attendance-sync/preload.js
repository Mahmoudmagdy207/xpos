"use strict";
const { contextBridge, ipcRenderer } = require("electron");

contextBridge.exposeInMainWorld("sync", {
	pair: (args) => ipcRenderer.invoke("pair", args),
	now: () => ipcRenderer.invoke("sync"),
	branches: () => ipcRenderer.invoke("branches"),
	devices: () => ipcRenderer.invoke("devices"),
	testDevice: (d) => ipcRenderer.invoke("test-device", d),
	saveDevice: (d) => ipcRenderer.invoke("save-device", d),
	removeDevice: (key) => ipcRenderer.invoke("remove-device", key),
	onStatus: (fn) => ipcRenderer.on("status", (_e, s) => fn(s)),
});
