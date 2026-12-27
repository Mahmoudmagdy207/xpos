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
	deviceChoices: () => ipcRenderer.invoke("device-choices"),
	pullRange: (args) => ipcRenderer.invoke("pull-range", args),
	setClock: (args) => ipcRenderer.invoke("set-clock", args),
	autoClock: (on) => ipcRenderer.invoke("auto-clock", on),
	installService: () => ipcRenderer.invoke("install-service"),
	onStatus: (fn) => ipcRenderer.on("status", (_e, s) => fn(s)),
});
