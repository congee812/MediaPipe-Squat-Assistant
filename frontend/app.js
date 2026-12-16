"use strict";

const $ = selector => document.querySelector(selector);
const phase = { idle: "待开始", running: "训练中", paused: "已暂停", finished: "已完成" };
const camera = { off: "摄像头未开启", starting: "摄像头启动中", ready: "实时画面", error: "摄像头不可用" };
const commands = {
  idle: ["start", "开始训练"], running: ["pause", "暂停训练"],
  paused: ["resume", "继续训练"], finished: ["start", "再次训练"]
};
const stream = $("#stream");
let statusData = null;
let busy = false;
let connected = false;
let streamFailed = false;
let pollTimer;
let revision = 0;
let records = [];
let expanded = false;
let historyRequest = 0;

function duration(seconds) {
  const parts = [Math.floor(seconds / 60) % 60, Math.floor(seconds) % 60];
  if (seconds >= 3600) parts.unshift(Math.floor(seconds / 3600));
  return parts.map(n => String(n).padStart(2, "0")).join(":");
}

async function request(path, method = "GET") {
  const response = await fetch("/api/" + path, {
    method, cache: "no-store", signal: AbortSignal.timeout(method === "GET" ? 6000 : 15000)
  });
  const data = await response.json();
  if (!response.ok) throw new Error(data.error || "操作失败，请稍后重试");
  return data;
}

function warn(text) {
  $("#error").textContent = text;
  $("#error").hidden = !text;
}

function render() {
  const data = statusData;
  if (!data) {
    $("#phase").textContent = "未连接";
    $("#message").textContent = "请检查本地训练服务";
    return;
  }
  const mode = data.training_status;
  const active = mode === "running" || mode === "paused";
  const ready = data.camera_status === "ready";
  const starting = data.camera_status === "starting";
  const blocked = busy || !connected;
  const displayVideo = ready && connected && !streamFailed;
  if (displayVideo && !stream.hasAttribute("src")) {
    stream.src = "/api/video";
  } else if (!displayVideo && stream.hasAttribute("src")) {
    stream.removeAttribute("src");
  }
  stream.hidden = !displayVideo;
  $("#setup").hidden = displayVideo;
  $("#camera-state").textContent = !connected ? "服务已断开" :
    streamFailed ? "画面已断开" : camera[data.camera_status];
  $("#camera-state").classList.toggle("live", displayVideo);
  $("#open-camera").disabled = blocked || starting;
  $("#open-camera span").textContent = starting ? "正在启动…" : streamFailed ? "重新加载画面" :
    data.camera_status === "error" ? "重试摄像头" : "开启摄像头";
  $("#camera-tip").textContent = data.camera_error || "请侧身站立，确保髋、膝、踝同时入镜";
  $("#close-camera").hidden = active || !(ready || starting);
  $("#close-camera").disabled = blocked;
  $("#phase").dataset.mode = mode;
  $("#phase").textContent = connected ? phase[mode] : "未连接";
  $("#count").textContent = data.count;
  $("#time").textContent = duration(data.duration);
  $("#time").classList.toggle("long", data.duration >= 3600);
  $("#angle-value").textContent = Number.isFinite(data.knee_angle) ?
    Math.round(data.knee_angle) + "°" : "--";
  let hint = data.message;
  if (data.camera_status === "off" && mode === "idle") hint = "开启摄像头后，即可开始训练";
  if (data.camera_status === "off" && mode === "finished") hint = "本次训练已保存，可在训练记录中查看";
  if (streamFailed) hint = "视频流中断，请重新加载画面";
  if (!connected) hint = "数据尚未同步，请等待服务恢复";
  if ($("#message").textContent !== hint) $("#message").textContent = hint;
  $("#action span").textContent = commands[mode][1];
  $("#action use").setAttribute("href", mode === "running" ? "#pause" : "#play");
  $("#action").disabled = blocked || (!displayVideo && mode !== "running");
  $("#stop").hidden = !active;
  $("#stop").disabled = blocked;
}

function accept(data) {
  const previous = statusData?.training_status;
  if (!connected || (data.training_status === "finished" && previous !== "finished")) {
    loadHistory();
  }
  if (!connected) warn("");
  connected = true;
  statusData = data;
  if (data.camera_status !== "ready") streamFailed = false;
  render();
}

// 使按钮触发前发出的旧轮询失效，避免暂停或结束后回跳到训练中。
async function poll() {
  const version = revision;
  try {
    const data = await request("status");
    if (version === revision) accept(data);
  } catch {
    if (version === revision) {
      connected = false;
      warn("无法连接本地服务，正在尝试恢复…");
      render();
    }
  } finally {
    if (version === revision) pollTimer = setTimeout(poll, connected ? 400 : 2500);
  }
}

async function control(path) {
  if (busy || !connected) return;
  busy = true;
  revision++;
  clearTimeout(pollTimer);
  warn("");
  render();
  try {
    accept(await request(path, "POST"));
  } catch (error) {
    warn(error instanceof TypeError || error.name === "TimeoutError"
      ? "服务未响应，请检查连接后重试" : error.message);
  } finally {
    busy = false;
    render();
    poll();
  }
}

stream.onerror = () => {
  if (stream.hasAttribute("src")) {
    streamFailed = true;
    render();
  }
};
$("#open-camera").onclick = () => {
  if (streamFailed && statusData.camera_status === "ready") {
    streamFailed = false;
    render();
  } else {
    control("camera/open");
  }
};
$("#close-camera").onclick = () => control("camera/close");
$("#action").onclick = () => control(commands[statusData.training_status][0]);
$("#stop").onclick = () => control("stop");
$("#show-guide").onclick = () => $("dialog").showModal();
$("#dismiss").onclick = () => $("dialog").close();

function renderHistory() {
  $("tbody").replaceChildren();
  for (const record of expanded ? records : records.slice(0, 4)) {
    const start = new Date(record.start_time);
    const row = $("tbody").insertRow();
    const date = start.toLocaleDateString("zh-CN", { year: "numeric", month: "2-digit", day: "2-digit" });
    const time = start.toLocaleTimeString("zh-CN", { hour12: false });
    for (const text of [date, time, duration(record.duration_seconds), record.squat_count + " 次"]) {
      row.insertCell().textContent = text;
    }
  }
  $("#empty").hidden = records.length !== 0;
  $("#empty span").textContent = "暂无记录，结束训练后将自动保存在本机";
  $("table").hidden = !records.length;
  $("#expand").hidden = records.length <= 4;
  $("#expand").textContent = expanded ? "收起" : "查看全部（" + records.length + "）";
}

async function loadHistory() {
  const id = ++historyRequest;
  try {
    const result = await request("history");
    if (id !== historyRequest) return;
    records = result.records;
    renderHistory();
  } catch {
    if (id !== historyRequest) return;
    $("#empty").hidden = false;
    $("#empty span").textContent = "暂时无法读取训练记录，请点击「训练记录」重试";
  }
}
$("#expand").onclick = () => {
  expanded = !expanded;
  renderHistory();
};
$('a[href="#records"]').onclick = loadHistory;
poll();
