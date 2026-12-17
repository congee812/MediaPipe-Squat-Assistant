"use strict";

const $ = selector => document.querySelector(selector);
const $$ = selector => Array.from(document.querySelectorAll(selector));

const phaseText = { idle: "待开始", running: "训练中", paused: "已暂停", finished: "已完成" };
const cameraText = { off: "摄像头未开启", starting: "正在启动", ready: "实时画面", error: "摄像头不可用" };
const stageText = { waiting: "等待站姿", standing: "站立确认", bottom: "下蹲确认" };
const commands = {
  idle: ["start", "开始训练"],
  running: ["pause", "暂停训练"],
  paused: ["resume", "继续训练"],
  finished: ["start", "再次训练"]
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
let lastCount = 0;
let toastTimer;

function timeoutSignal(ms) {
  if (typeof AbortSignal.timeout === "function") return AbortSignal.timeout(ms);
  const controller = new AbortController();
  setTimeout(() => controller.abort(), ms);
  return controller.signal;
}

async function request(path, method = "GET") {
  const response = await fetch("/api/" + path, {
    method,
    cache: "no-store",
    signal: timeoutSignal(method === "GET" ? 6000 : 15000)
  });
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(data.error || "操作失败，请稍后重试");
  return data;
}

function duration(seconds) {
  const value = Number.isFinite(seconds) ? Math.max(0, Math.floor(seconds)) : 0;
  const parts = [Math.floor(value / 60) % 60, value % 60];
  if (value >= 3600) parts.unshift(Math.floor(value / 3600));
  return parts.map(n => String(n).padStart(2, "0")).join(":");
}

function warn(text) {
  $("#error").textContent = text;
  $("#error").hidden = !text;
}

function toast(text, type = "info") {
  const node = $("#toast");
  clearTimeout(toastTimer);
  node.textContent = text;
  node.dataset.type = type;
  node.hidden = false;
  toastTimer = setTimeout(() => { node.hidden = true; }, 2800);
}

function setTheme(theme) {
  document.documentElement.dataset.theme = theme;
  try { localStorage.setItem("squatlab-theme", theme); } catch { /* 本地存储不可用时忽略 */ }
  const use = $("#theme-toggle use");
  use.setAttribute("href", theme === "dark" ? "#i-sun" : "#i-moon");
  document.querySelector('meta[name="theme-color"]')
    ?.setAttribute("content", theme === "dark" ? "#070d18" : "#f3f6fb");
}

function renderCount(count) {
  const node = $("#count");
  node.textContent = count;
  if (count !== lastCount) {
    node.classList.remove("pop");
    void node.offsetWidth;
    node.classList.add("pop");
    lastCount = count;
  }
}

function renderAngle(value) {
  const valid = Number.isFinite(value);
  const rounded = valid ? Math.round(value) : null;
  const text = rounded === null ? "--" : rounded + "°";
  $("#angle-value").textContent = text;
  $("#preview-angle").textContent = text;
  const clamped = valid ? Math.min(180, Math.max(0, value)) : 0;
  $("#angle-ring").style.setProperty("--angle", clamped + "deg");
}

function renderStage(stage) {
  const key = String(stage || "waiting").toLowerCase();
  $("#stage-name").textContent = stageText[key] || "等待识别";
  $$(".step").forEach(step => step.classList.toggle("active", step.dataset.stage === key));
}

function render() {
  const data = statusData;
  if (!data) {
    $("#mode-chip").textContent = "未连接";
    $("#message").textContent = "请检查本地训练服务";
    return;
  }

  const mode = data.training_status;
  const active = mode === "running" || mode === "paused";
  const ready = data.camera_status === "ready";
  const starting = data.camera_status === "starting";
  const blocked = busy || !connected;
  const displayVideo = ready && connected && !streamFailed;

  if (displayVideo && !stream.hasAttribute("src")) stream.src = "/api/video";
  else if (!displayVideo && stream.hasAttribute("src")) stream.removeAttribute("src");
  stream.hidden = !displayVideo;
  $("#setup").hidden = displayVideo;

  $(".live-badge").classList.toggle("live", displayVideo);
  $("#camera-chip").textContent = !connected ? "服务离线" :
    streamFailed ? "画面中断" : (data.camera_status === "ready" ? "LIVE" : cameraText[data.camera_status]);
  $("#camera-state").textContent = !connected ? "服务已断开" :
    streamFailed ? "画面已断开" : cameraText[data.camera_status];

  $("#open-camera").disabled = blocked || starting;
  $("#open-camera span").textContent = starting ? "正在启动…" : streamFailed ? "重新加载画面" :
    data.camera_status === "error" ? "重试摄像头" : "开启摄像头";
  $("#camera-tip").textContent = data.camera_error || "请侧身站立，确保髋、膝、踝同时入镜";
  $("#close-camera").hidden = active || !(ready || starting);
  $("#close-camera").disabled = blocked;

  $("#mode-chip").dataset.mode = mode;
  $("#mode-chip").textContent = connected ? (phaseText[mode] || mode) : "未连接";
  renderCount(data.count);
  $("#time").textContent = duration(data.duration);
  $("#time").classList.toggle("long", data.duration >= 3600);
  renderAngle(data.knee_angle);
  renderStage(data.pose_status);

  let hint = data.message;
  if (data.camera_status === "off" && mode === "idle") hint = "开启摄像头后，即可开始训练";
  if (data.camera_status === "off" && mode === "finished") hint = "本次训练已保存，可在训练记录中查看";
  if (streamFailed) hint = "视频流中断，请重新加载画面";
  if (!connected) hint = "数据尚未同步，请等待服务恢复";
  if ($("#message").textContent !== hint) $("#message").textContent = hint;

  $("#action-label").textContent = commands[mode][1];
  $("#action-icon use").setAttribute("href", mode === "running" ? "#i-pause" : "#i-play");
  $("#action").disabled = blocked || (!displayVideo && mode !== "running");
  $("#stop").hidden = !active;
  $("#stop").disabled = blocked;
}

function accept(data) {
  const previous = statusData?.training_status;
  if (!connected || (data.training_status === "finished" && previous !== "finished")) loadHistory();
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
    const data = await request(path, "POST");
    accept(data);
    if (path === "stop") toast("本次训练已保存", "success");
  } catch (error) {
    const text = error instanceof TypeError || error.name === "TimeoutError"
      ? "服务未响应，请检查连接后重试" : error.message;
    warn(text);
    toast(text, "error");
  } finally {
    busy = false;
    render();
    poll();
  }
}

function renderSummary() {
  const sessions = records.length;
  const totalCount = records.reduce((sum, item) => sum + (item.squat_count || 0), 0);
  const totalTime = records.reduce((sum, item) => sum + (item.duration_seconds || 0), 0);
  $("#summary-sessions").textContent = sessions;
  $("#summary-count").textContent = totalCount;
  $("#summary-time").textContent = duration(totalTime);
  $("#summary-avg").textContent = sessions ? Math.round(totalCount / sessions) : 0;

  const spark = $("#spark");
  spark.replaceChildren();
  const recent = records.slice(0, 8).reverse();
  const max = Math.max(1, ...recent.map(item => item.squat_count || 0));
  if (!recent.length) {
    const bar = document.createElement("i");
    bar.style.height = "4px";
    bar.style.opacity = ".3";
    spark.append(bar);
    return;
  }
  for (const item of recent) {
    const bar = document.createElement("i");
    const ratio = (item.squat_count || 0) / max;
    bar.style.height = Math.max(8, Math.round(ratio * 100)) + "%";
    bar.title = item.squat_count + " 次";
    spark.append(bar);
  }
}

function renderHistory() {
  const body = $("#record-body");
  body.replaceChildren();
  for (const record of expanded ? records : records.slice(0, 4)) {
    const start = new Date(record.start_time);
    const row = body.insertRow();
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
  renderSummary();
}

async function loadHistory() {
  const id = ++historyRequest;
  try {
    const result = await request("history");
    if (id !== historyRequest) return;
    records = result.records || [];
    renderHistory();
  } catch {
    if (id !== historyRequest) return;
    $("#empty").hidden = false;
    $("#empty span").textContent = "暂时无法读取训练记录，请点击「刷新」重试";
  }
}

function syncNav() {
  const hash = location.hash || "#training";
  $$("nav a").forEach(link => link.classList.toggle("active", link.getAttribute("href") === hash));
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
$("#show-guide").onclick = () => $("#guide-dialog").showModal();
$("#dismiss").onclick = () => $("#guide-dialog").close();
$("#refresh-records").onclick = loadHistory;
$("#expand").onclick = () => { expanded = !expanded; renderHistory(); };
$('a[href="#records"]').onclick = loadHistory;
$("#theme-toggle").onclick = () => {
  setTheme(document.documentElement.dataset.theme === "dark" ? "light" : "dark");
};

$("#fullscreen").onclick = async () => {
  try {
    if (document.fullscreenElement) await document.exitFullscreen();
    else await $("#preview").requestFullscreen();
  } catch {
    toast("当前浏览器不支持全屏显示", "error");
  }
};

document.addEventListener("keydown", event => {
  if ($("#guide-dialog").open || event.repeat) return;
  if (event.target.closest("input, textarea, select, [contenteditable]")) return;
  if (!statusData) return;
  const mode = statusData.training_status;
  const active = ["running", "paused"].includes(mode);
  const key = event.key.toLowerCase();
  if (key === "s" && !$("#action").disabled) {
    event.preventDefault();
    control(commands[mode][0]);
  } else if (event.code === "Space" && active) {
    event.preventDefault();
    control(mode === "running" ? "pause" : "resume");
  } else if (key === "e" && active) {
    event.preventDefault();
    control("stop");
  }
});

window.addEventListener("hashchange", syncNav);

let savedTheme = "dark";
try { savedTheme = localStorage.getItem("squatlab-theme") || "dark"; } catch { /* 忽略存储限制 */ }
const queryTheme = new URLSearchParams(location.search).get("theme");
setTheme(["light", "dark"].includes(queryTheme) ? queryTheme : savedTheme);
syncNav();
renderSummary();
poll();
