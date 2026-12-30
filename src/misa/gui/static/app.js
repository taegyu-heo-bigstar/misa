"use strict";

const $ = (id) => document.getElementById(id);
const all = (sel) => [...document.querySelectorAll(sel)];
const text = (id, value) => {
  $(id).textContent = value;
};
const show = (id, visible) => {
  $(id).hidden = !visible;
};
const values = (name) => all('input[name="' + name + '"]:checked:not(:disabled)').map((el) => el.value);
const names = {
  mp4: "processed.mp4",
  jsonl: "metadata.jsonl",
  sqlite: "results.sqlite",
  images: "images/",
  rtsp: "RTSP",
};
const states = {
  starting: "분석 준비 중",
  running: "분석 중",
  reconnecting: "재연결 중",
  paused: "일시정지됨",
  finishing: "마무리 중",
  done: "완료",
  stopped: "구간 저장",
  partial: "부분 성공",
  failed: "실패",
  missing: "파일 없음",
  waiting: "대기",
  writing: "기록 중",
};
const active = (j) => j && ["starting", "running", "reconnecting", "paused", "finishing"].includes(j.state);
const steps = ["inputStep", "analysisStep", "outputStep"];
const titles = ["입력 선택", "분석 설정", "출력 설정"];
const bytes = (n) =>
  n >= 1e9
    ? (n / 1e9).toFixed(1) + " GB"
    : n >= 1e6
      ? (n / 1e6).toFixed(1) + " MB"
      : Math.ceil(n / 1e3) + " KB";
const time = (n) =>
  [n / 3600, (n / 60) % 60, n % 60].map((v) => String(Math.floor(v)).padStart(2, "0")).join(":");
const stamp = (p) => "#" + p.sequence_number.toLocaleString() + "   /   " + time(p.pts_ns / 1e9);
const button = (title, click) => {
  const el = document.createElement("button");
  el.textContent = title;
  el.onclick = click;
  return el;
};
function add(parent, tag, value, cls = "") {
  const el = document.createElement(tag);
  el.textContent = value;
  el.className = cls;
  parent.append(el);
  return el;
}
let page,
  step = 0,
  local = true,
  draft,
  upload,
  generation = 0,
  starting = false;
let current,
  frame,
  frozen,
  focusFrame,
  selected,
  online = false,
  keys = {},
  free = 0;
let lastGood,
  lastId,
  pendingId,
  requestId = 0,
  copied = false;

function error(message = "") {
  text("error", message);
  show("error", message);
  if (message) $("error").focus();
}
async function api(path, method = "GET", body) {
  const response = await fetch("/api/" + path, {
    method,
    headers: { "X-Misa": "1", "Content-Type": "application/json" },
    body: body && JSON.stringify(body),
    signal: AbortSignal.timeout(25000),
  });
  if (!response.ok) throw new Error((await response.json()).detail || "요청 실패");
  return response.json();
}
function ask(question, description, yes) {
  text("question", question);
  text("description", description);
  text("agree", yes);
  const dialog = $("confirm");
  dialog.returnValue = "no";
  dialog.showModal();
  return new Promise((resolve) => {
    dialog.onclose = () => resolve(dialog.returnValue === "yes");
  });
}
function go(next) {
  error();
  page = next;
  for (const id of ["setup", "monitor", "detail", "history"]) show(id, id === page);
  for (const b of all("[data-go]"))
    b.classList.toggle("active", b.dataset.go === (page === "detail" ? "monitor" : page));
  if (page === "setup") wizard();
  if (page === "monitor") renderMonitor();
  if (page === "history") historyList();
  window.scrollTo(0, 0);
}
for (const b of all("[data-go]")) b.onclick = () => go(b.dataset.go);
function clearDraft() {
  generation++;
  if (upload) upload.abort();
  upload = null;
  if (draft) api("input/" + draft.token, "DELETE").catch(() => {});
  draft = null;
  $("file").value = "";
  $("first").removeAttribute("src");
  show("first", false);
  show("empty", true);
  show("copy", false);
  show("cancelUpload", false);
  text("filename", "선택한 파일 없음");
  text("check", "입력 대기");
  text("format", "—");
  text("length", "—");
  text("inputStatus", "");
  $("external").checked = false;
  $("probe").disabled = false;
  $("next").disabled = true;
  error();
}
function choose(fileMode) {
  if (fileMode !== local) {
    clearDraft();
    $("password").value = "";
    $("user").value = "";
    $("auth").value = "none";
    show("credentials", false);
  }
  local = fileMode;
  if (!copied) document.querySelector('[value="mp4"]').checked = local;
  show("filePanel", local);
  show("livePanel", !local);
  $("fileTab").classList.toggle("active", local);
  $("liveTab").classList.toggle("active", !local);
  text("sourceTag", local ? "영상 파일" : "실시간 스트림");
  text("lengthLabel", local ? "전체 길이" : "전송 방식");
  wizard();
}
function reset() {
  clearDraft();
  $("wizard").reset();
  copied = false;
  step = 0;
  show("credentials", false);
  choose(true);
  go("setup");
}
$("fileTab").onclick = () => choose(true);
$("liveTab").onclick = () => choose(false);
$("cancelUpload").onclick = clearDraft;
$("drop").onclick = () => $("file").click();
$("drop").ondragover = (e) => {
  e.preventDefault();
  $("drop").classList.add("dragging");
};
$("drop").ondragleave = () => $("drop").classList.remove("dragging");
$("drop").ondrop = (e) => {
  e.preventDefault();
  $("drop").ondragleave();
  sendFile(e.dataTransfer.files);
};
$("file").onchange = (e) => sendFile(e.target.files);
function checked(data, name, id) {
  if (id !== generation) {
    api("input/" + data.token, "DELETE").catch(() => {});
    return;
  }
  draft = data;
  if (!copied) $("name").value = name.replace(/[^가-힣a-zA-Z0-9_-]/g, "_").slice(0, 56) || "misa";
  $("first").src = data.preview;
  show("first", true);
  show("empty", false);
  text(
    "format",
    data.width +
      " × " +
      data.height +
      "  ·  H.264  ·  " +
      (data.variable ? "가변 · 평균 " : "") +
      data.fps +
      " fps",
  );
  text("length", local ? time(data.duration) : "TCP");
  text("check", "검사 통과");
  text("inputStatus", local ? "로컬 복사 및 영상 검사 완료" : "첫 프레임 수신 성공");
  wizard();
}
function sendFile(files) {
  const file = files[0],
    count = files.length;
  clearDraft();
  if (!file || count !== 1 || !/\.mp4$/i.test(file.name)) return error("MP4 한 개를 선택하세요.");
  const id = generation;
  text("filename", file.name + " · " + bytes(file.size));
  text("check", "검사 중");
  const xhr = (upload = new XMLHttpRequest());
  xhr.open("POST", "/api/upload");
  xhr.setRequestHeader("X-Misa", "1");
  xhr.responseType = "json";
  show("copy", true);
  show("cancelUpload", true);
  xhr.upload.onprogress = (e) => {
    $("copy").value = (100 * e.loaded) / file.size;
    text("inputStatus", "로컬 복사 " + Math.round($("copy").value) + "%");
  };
  xhr.onloadend = () => {
    if (id !== generation) return;
    upload = null;
    show("cancelUpload", false);
    if (xhr.status === 200) checked(xhr.response, file.name.slice(0, -4), id);
    else {
      text("check", "검사 실패");
      text("inputStatus", "");
      error(xhr.response?.detail || "복사 실패 · 다시 선택하세요.");
    }
  };
  xhr.send(file);
}
$("findRingo").onclick = async () => {
  const list = $("ringoList");
  list.replaceChildren();
  $("findRingo").disabled = true;
  text("discoveryStatus", "탐색 중…");
  try {
    const {state, items} = await api("discovery", "POST");
    const hint = {disabled: "탐색 구성으로 실행하세요.", busy: "이미 탐색 중입니다.",
      unavailable: "전용 네트워크를 확인하세요."};
    text("discoveryStatus", hint[state] || ("발견 " + items.length + "개 · ID 확인 후 선택"));
    for (const row of items) {
      const line = document.createElement("div");
      line.className = "row";
      const label = document.createElement("span");
      label.textContent = row.name + " (" + row.id + ") · v" + row.version;
      const select = document.createElement("button");
      select.type = "button";
      select.disabled = !row.uri;
      select.textContent = row.conflict ? "ID 중복" : !row.compatible ? "규격 불일치" :
        row.uri ? "주소 선택" : "주소 확인 실패";
      select.onclick = () => {
        clearDraft();
        $("user").value = $("password").value = "";
        $("uri").value = row.uri;
        $("auth").value = "basic";
        show("credentials", true);
        text("discoveryStatus", "대상 확인 후 읽기 전용 계정으로 연결 검사");
        $("user").focus();
      };
      line.append(label, select);
      list.append(line);
    }
  } catch (e) {
    text("discoveryStatus", "탐색 실패");
    error(e.message);
  } finally {
    $("findRingo").disabled = false;
  }
};
function extractAuth() {
  try {
    const u = new URL($("uri").value.trim());
    if (u.username || u.password) {
      $("auth").value = "basic";
      $("user").value = decodeURIComponent(u.username);
      $("password").value = decodeURIComponent(u.password);
      u.username = u.password = "";
      $("uri").value = u.href;
      show("credentials", true);
    }
  } catch {}
}
for (const id of ["uri", "user", "password", "auth"])
  $(id).oninput = () => {
    clearDraft();
    if (id === "uri") extractAuth();
    show("credentials", $("auth").value === "basic");
  };
$("probe").onclick = async () => {
  clearDraft();
  const id = generation;
  extractAuth();
  $("probe").disabled = true;
  text("check", "연결 중");
  try {
    const u = new URL($("uri").value.trim());
    if ($("auth").value === "basic") {
      u.username = encodeURIComponent($("user").value);
      u.password = encodeURIComponent($("password").value);
    }
    checked(await api("stream", "POST", { uri: u.href }), "live", id);
  } catch (e) {
    if (generation !== id) return;
    text("check", "연결 실패");
    error(e instanceof TypeError ? "RTSP 주소와 경로를 확인하세요." : e.message);
  } finally {
    if (generation === id) $("probe").disabled = false;
  }
};
function group(id, enabled) {
  show(id, enabled);
  for (const el of $(id).querySelectorAll("input, select")) el.disabled = !enabled;
}
function wizard() {
  steps.forEach((id, i) => show(id, step === i));
  all("li").forEach((el, i) => el.classList.toggle("past", i <= step));
  text("title", titles[step]);
  text("back", step ? "이전" : "초기화");
  text("next", ["분석 설정으로 →", "출력 설정으로 →", "분석 시작"][step]);
  group("apiBox", $("external").checked);
  const isLocalVlm = $("provider").value === "local";
  group("localUrlBox", $("external").checked && isLocalVlm);
  group("bufferBox", $("tracking").checked);
  group("segBox", $("segment").checked);
  text(
    "keyState",
    isLocalVlm
      ? "로컬 루프백 VLM은 외부 전송 동의와 API 키가 필요하지 않습니다."
      : keys[$("provider").value]
        ? "API 키 설정됨"
        : "엔진에 API 키가 없습니다.",
  );
  const outputs = values("outputs");
  group("rtspOptions", outputs.includes("rtsp"));
  group("imageOptions", outputs.includes("images"));
  for (const input of all('[value="mask"]')) {
    input.disabled = !$("segment").checked || (input.name === "images" && !outputs.includes("images"));
  }
  document.querySelector('[value="track"]').disabled = !$("tracking").checked;
  text("free", bytes(free));
  show(
    "storage",
    outputs.some((x) => x !== "rtsp"),
  );
  text("folder", $("name").value + "_<고유 번호>/");
  text(
    "paths",
    outputs
      .filter((x) => x !== "rtsp")
      .map((x) => names[x])
      .join("\n"),
  );
  text(
    "summary",
    !step
      ? "미리보기 단계에서는 분석 결과를 저장하지 않습니다."
      : $("name").value +
          "   /   " +
          ($("external").checked
            ? isLocalVlm
              ? "로컬 VLM 분석"
              : "외부 전송 동의 필요"
            : "외부 전송 없음") +
          (step === 2 ? "   /   출력 " + outputs.length + "개" : ""),
  );
  const hint = !outputs.length
    ? "출력을 한 개 이상 선택하세요."
    : outputs.includes("images") && !values("images").length
      ? "이미지 종류를 선택하세요."
      : "";
  text(
    "outputHint",
    hint || (!local && outputs.includes("mp4") ? "장시간 녹화 시 남은 공간을 확인하세요." : ""),
  );
  $("next").disabled =
    !draft ||
    !online ||
    active(current) ||
    starting ||
    (step > 0 && $("external").checked && !isLocalVlm && !keys[$("provider").value]) ||
    (step === 2 && !!hint);
}
$("threshold").oninput = () => {
  $("confidence").value = $("threshold").value;
};
$("confidence").oninput = () => {
  $("threshold").value = $("confidence").value;
};
$("provider").onchange = () => {
  const v = $("provider").value;
  $("api_model").value = v === "openai" ? "gpt-4.1-mini" : v === "gemini" ? "gemini-2.5-flash" : "qwen2.5vl:7b";
  wizard();
};
$("wizard").oninput = wizard;
$("segment").onchange = () => {
  const mask = document.querySelector('[name="images"][value="mask"]');
  if (!$("segment").checked && mask.checked) {
    mask.checked = false;
    error("객체 분리를 꺼서 분리 PNG 선택을 해제했습니다. 출력 항목을 확인하세요.");
  }
};
$("back").onclick = async () => {
  error();
  if (step) {
    step--;
    wizard();
  } else if (!draft || (await ask("입력을 초기화할까요?", "임시 입력과 현재 설정을 지웁니다.", "초기화")))
    reset();
};
function settings() {
  const data = {
    token: draft.token,
    outputs: values("outputs"),
    images: values("images"),
    layers: values("layers"),
  };
  for (const id of ["name", "model", "device", "seg_model", "api_model", "semantic_base_url"])
    if (!$(id).disabled) data[id] = $(id).value.trim();
  for (const id of ["size", "confidence", "buffer", "interval", "fps", "seconds"])
    if (!$(id).disabled) data[id] = Number($(id).value);
  for (const id of ["tracking", "segment"]) data[id] = $(id).checked;
  if (data.outputs.includes("rtsp")) data.destination = $("destination").value.trim();
  if ($("external").checked) data.semantic = $("provider").value;
  return data;
}
function isLoopback(url) {
  try {
    return ["127.0.0.1", "localhost", "[::1]", "::1"].includes(new URL(url).hostname.toLowerCase());
  } catch {
    return false;
  }
}
$("wizard").onsubmit = async (e) => {
  e.preventDefault();
  error();
  if ($("next").disabled) return;
  for (const el of $(steps[step]).querySelectorAll("input,select")) {
    if (!el.reportValidity()) return;
  }
  if (step < 2) {
    step++;
    wizard();
    window.scrollTo(0, 0);
    return;
  }
  const data = settings();
  const needsConsent =
    data.semantic && (data.semantic !== "local" || !isLoopback(data.semantic_base_url));
  if (needsConsent) {
    data.consent = await ask(
      "외부 전송을 허용할까요?",
      data.semantic +
        " · " +
        data.api_model +
        "에 " +
        data.seconds +
        "초 간격으로 사람과 배경이 포함된 전체 프레임 JPEG를 전송합니다.",
      "이 작업에서만 허용",
    );
    if (!data.consent) {
      $("external").checked = false;
      wizard();
      return;
    }
  }
  starting = true;
  wizard();
  try {
    const r = await api("start", "POST", data);
    draft = null;
    reset();
    pendingId = lastId = r.id;
    current = frame = frozen = focusFrame = null;
    go("monitor");
  } catch (e) {
    error(e.message);
  } finally {
    starting = false;
    wizard();
  }
};

function compare(raw) {
  $("pair").classList.toggle("raw", raw);
  $("showRaw").classList.toggle("active", raw);
  $("showProcessed").classList.toggle("active", !raw);
}
$("showRaw").onclick = () => compare(true);
$("showProcessed").onclick = () => compare(false);
function renderMonitor() {
  const j = current;
  if (!j) {
    text("state", "준비 중");
    for (const id of ["jobName", "message", "eta", "progressLabel", "speed", "latency", "count", "writing"])
      text(id, "");
    for (const id of ["pair", "objects", "pause", "stop", "viewResult", "timeline", "original", "processed"])
      show(id, false);
    return;
  }
  const p = frozen || frame;
  const running = active(j);
  const canControl = online && running && j.state !== "finishing";
  show("pair", true);
  text("state", (j.local ? "파일 · " : "라이브 · ") + states[j.state]);
  text("jobName", j.name + "  /  " + j.id.slice(0, 8));
  text(
    "pause",
    j.local
      ? j.state === "paused"
        ? "분석 재개"
        : "분석 일시정지"
      : frozen
        ? "실시간으로 복귀"
        : "미리보기 정지",
  );
  text(
    "stop",
    j.settings.outputs.every((k) => k === "rtsp") ? "송출 종료" : j.local ? "중단 및 저장" : "종료 및 저장",
  );
  show("pause", running);
  show("stop", running);
  show("viewResult", !running);
  $("pause").disabled = !canControl || j.state === "starting";
  $("stop").disabled = !canControl;
  const messages = [j.error];
  if (j.state === "starting")
    messages.push("모델과 입력을 준비하고 있습니다. 첫 모델 다운로드에 시간이 걸릴 수 있습니다.");
  if (j.state === "reconnecting")
    messages.push("스트림 재연결 중 (" + (j.reconnects || 0) + "회 시도)");
  else if (j.reconnects) messages.push("재연결 " + j.reconnects + "회");
  if (frozen && running) messages.push("미리보기 정지 · 분석과 출력은 계속됩니다.");
  if (j.storage_warning || free < 64 * 1024 * 1024) messages.push("저장 공간과 쓰기 권한을 확인하세요.");
  if (j.segmentation_errors) messages.push("분리 오류 " + j.segmentation_errors + "건");
  if (j.semantic_errors) messages.push("의미 분석 오류 " + j.semantic_errors + "건");
  for (const out of Object.values(j.outputs)) if (out.error) messages.push(out.error);
  text("message", messages.filter(Boolean).join(" · "));
  $("message").className = "warn";
  show("objects", p);
  show("original", p);
  show("processed", p);
  if (p) {
    if ($("original").dataset.frame !== p.frame_id) {
      $("original").src = p.original;
      $("processed").src = p.processed;
      $("original").dataset.frame = p.frame_id;
    }
    text("objects", "객체 " + p.detections.length + "개 보기  →");
  }
  text("stamp", p ? stamp(p) : "수신 대기");
  text("match", p ? stamp(p) : "분석 대기");
  show("timeline", j.local);
  const ratio = j.local ? Math.min(1, j.position / j.info.duration) : 0;
  $("timeline").value = ratio;
  text(
    "progressLabel",
    j.local ? time(j.position) + "  /  " + time(j.info.duration) : "수신 시간  " + time(j.position),
  );
  const remaining =
    j.frames && ratio > 0 && running
      ? "  ·  남은 시간 약 " + time(((1 - ratio) * j.frames) / ratio / j.fps)
      : "";
  text("eta", j.local ? Math.floor(100 * ratio) + "%" + remaining : "남은 공간 " + bytes(free));
  text("speed", j.frames ? j.fps + " fps" : "측정 중");
  text("latency", j.p95 === null ? "측정 중" : j.p95 + " ms");
  text("countTitle", j.local ? "처리 프레임" : "입력 폐기");
  text("count", (j.local ? j.frames : j.dropped).toLocaleString());
  text(
    "writing",
    Object.entries(j.outputs)
      .map(
        ([k, v]) =>
          k.toUpperCase() +
          " " +
          (k === "rtsp" && v.status === "writing" ? "송출 중" : states[v.status]) +
          (v.dropped ? " (폐기 " + v.dropped + ")" : ""),
      )
      .join(" · "),
  );
}
async function control(action, job = current) {
  try {
    await api("jobs/" + job.id + "/" + action, "POST");
  } catch (e) {
    error(e.message);
  }
}
$("pause").onclick = () => {
  if (!current.local) {
    frozen = frozen ? null : frame;
    renderMonitor();
  } else control(current.state === "paused" ? "resume" : "pause");
};
$("stop").onclick = async () => {
  const job = current;
  const output = job.settings.outputs.map((x) => names[x]).join(", ");
  if (
    await ask(
      "분석을 종료할까요?",
      time(job.position) + "까지 처리했습니다. " + output + " 출력을 마무리합니다.",
      $("stop").textContent,
    )
  )
    control("stop", job);
};
$("viewResult").onclick = () => {
  selected = current.id;
  go("history");
};

let focusImage;
function pick(n) {
  const p = focusFrame;
  const c = $("focus"),
    ctx = c.getContext("2d");
  c.width = focusImage.naturalWidth;
  c.height = focusImage.naturalHeight;
  ctx.drawImage(focusImage, 0, 0);
  ctx.scale(c.width / p.width, c.height / p.height);
  ctx.strokeStyle = "#52ffcf";
  ctx.lineWidth = (3 * p.width) / c.width;
  all("#objectList button").forEach((b, i) => b.classList.toggle("selected", i === n));
  const det = p.detections[n];
  if (det) {
    const [x, y, r, b] = det.box;
    ctx.strokeRect(x, y, r - x, b - y);
    text(
      "coords",
      "원본 " +
        p.width +
        " × " +
        p.height +
        " px · (" +
        Math.round(x) +
        ", " +
        Math.round(y) +
        ") → (" +
        Math.round(r) +
        ", " +
        Math.round(b) +
        ")",
    );
  } else text("coords", "이 프레임에서 탐지된 객체가 없습니다.");
}
function hit(e, p) {
  const r = e.target.getBoundingClientRect();
  const scale = Math.min(r.width / p.width, r.height / p.height);
  const x = (e.clientX - r.left - r.width / 2) / scale + p.width / 2;
  const y = (e.clientY - r.top - r.height / 2) / scale + p.height / 2;
  return p.detections.findIndex((d) => x >= d.box[0] && x <= d.box[2] && y >= d.box[1] && y <= d.box[3]);
}
$("focus").onclick = (e) => {
  const i = hit(e, focusFrame);
  if (i >= 0) pick(i);
};
$("objects").onclick = $("processed").onclick = (e) => {
  const p = (focusFrame = frozen || frame);
  if (!p) return;
  go("detail");
  text("detailStamp", stamp(p));
  text("objectTitle", "탐지 객체  " + p.detections.length);
  const list = $("objectList");
  list.replaceChildren();
  p.detections.forEach((det, i) => {
    const track = p.tracks.find((t) => t.detection_id === det.detection_id);
    const row = button(
      (track ? "#" + track.local_track_id : "항목 " + (i + 1)) + "   " + det.class_name,
      () => pick(i),
    );
    add(row, "span", det.confidence.toFixed(2));
    list.append(row);
  });
  const info = $("analysisInfo");
  info.replaceChildren();
  const linked = p.segmentations.filter((s) => s.detection_id).length;
  add(
    info,
    "p",
    (linked ? "객체 연결 분리 윤곽 " + linked + "개" : "분리 윤곽 " + p.segmentations.length + "개") +
      " · 추적 ID는 이 작업에서만 유효합니다.",
  );
  for (const a of p.analyses) add(info, "p", "전체 화면 분석 #" + a.sequence_number + " · " + a.text);
  const index = e.target.id === "processed" ? hit(e, p) : 0;
  const loaded = $("processed");
  if ($("original").dataset.frame === p.frame_id && loaded.complete && loaded.naturalWidth > 0) {
    focusImage = loaded;
    pick(Math.max(0, index));
  } else {
    focusImage = new Image();
    focusImage.onload = () => pick(Math.max(0, index));
    focusImage.onerror = () => text("detailStatus", "미리보기 캐시가 만료되었습니다. 모니터로 돌아가세요.");
    focusImage.src = p.processed;
  }
  detailStatus();
};
function detailStatus() {
  const done = !active(current);
  text(
    "detailStatus",
    done
      ? "분석 종료 · " + states[current.state]
      : current.state === "paused"
        ? "분석이 일시정지됐습니다."
        : "상세 화면을 보는 동안에도 분석과 출력이 계속됩니다.",
  );
  text("return", done ? "결과 보기" : "모니터로 돌아가기");
}
$("return").onclick = () => (active(current) ? go("monitor") : $("viewResult").click());
$("new").onclick = () => go("setup");
$("refresh").onclick = () => historyList();
function copySettings(j) {
  reset();
  choose(j.local);
  copied = true;
  for (const [key, value] of Object.entries(j.settings)) {
    if (key === "device" && ![...$("device").options].some((o) => o.value === value)) continue;
    if (Array.isArray(value)) {
      for (const el of all("input[name=" + key + "]")) el.checked = value.includes(el.value);
    } else if ($(key)) {
      if ($(key).type === "checkbox") $(key).checked = value;
      else $(key).value = value;
    }
  }
  $("threshold").value = $("confidence").value;
  text("inputStatus", "설정을 복사했습니다. 입력을 다시 선택하세요.");
  wizard();
}
async function historyList() {
  const id = ++requestId;
  try {
    const list = await api("history");
    if (id !== requestId) return;
    if (!list.some((j) => j.id === selected)) selected = list[0]?.id;
    $("sessions").replaceChildren();
    $("result").replaceChildren();
    if (!list.length) return text("result", "아직 저장된 결과가 없습니다.");
    for (const j of list) {
      const b = button("", () => {
        selected = j.id;
        historyList();
      });
      const title = add(b, "div", j.name);
      add(title, "small", new Date(j.created).toLocaleString("ko-KR"));
      add(b, "span", states[j.state], "tag" + (j.state !== "done" ? " violet" : ""));
      b.classList.toggle("selected", j.id === selected);
      $("sessions").append(b);
    }
    if (active(list.find((j) => j.id === selected))) {
      $("result").append(button("진행 중인 분석 보기", () => go("monitor")));
      return;
    }
    const j = await api("results/" + selected);
    if (id !== requestId) return;
    const box = $("result");
    add(box, "h2", j.name + "  ·  " + states[j.state]);
    add(box, "p", "output/gui/" + j.folder + "/");
    add(
      box,
      "p",
      (j.local ? "파일" : "라이브") +
        "   ·   처리 " +
        time(j.position) +
        (j.local ? " / " + time(j.info.duration) : "") +
        "   ·   " +
        j.frames +
        "프레임   ·   폐기 " +
        j.dropped,
    );
    if (j.error) add(box, "p", j.error, "warn");
    if (j.interrupted) add(box, "p", "작업이 중단되어 처리된 구간만 남았습니다.", "warn");
    if (j.semantic_errors) add(box, "p", "의미 분석 실패 " + j.semantic_errors + "건", "warn");
    if (j.segmentation_errors) add(box, "p", "분리 실패 " + j.segmentation_errors + "건", "warn");
    const url = (f) => "/api/files/" + j.id + "/" + f.path.split("/").map(encodeURIComponent).join("/");
    for (const [key, out] of Object.entries(j.outputs)) {
      if (out.status !== "done" || key === "rtsp")
        add(box, "p", names[key] + " · " + states[out.status] + "   " + (out.error || ""), "warn");
    }
    if (!j.files.length) add(box, "p", "저장된 파일이 없습니다.");
    const imageList = document.createElement("details");
    const pictures = j.files.filter((f) => f.kind === "images");
    add(imageList, "summary", "이미지 " + pictures.length + "개");
    const picture = add(imageList, "img", "");
    picture.hidden = true;
    for (const f of j.files) {
      const parent = f.kind === "images" ? imageList : box;
      if (f.kind === "mp4") {
        const video = add(parent, "video", "");
        video.controls = true;
        video.preload = "metadata";
        video.src = url(f) + "?view=true";
        video.onerror = () =>
          add(parent, "p", "브라우저 재생이 어렵다면 파일을 내려받아 확인하세요.", "warn");
      }
      const row = add(parent, "div", "", "row");
      const name = add(row, "div", f.name);
      add(name, "small", bytes(f.size));
      if (f.kind === "images")
        row.append(
          button("미리보기", () => {
            picture.src = url(f) + "?view=true";
            picture.hidden = false;
            picture.scrollIntoView({ block: "nearest" });
          }),
        );
      const link = add(row, "a", "내려받기", "link");
      link.href = url(f);
      link.download = f.name;
    }
    if (pictures.length) box.append(imageList);
    add(box, "hr", "");
    const actions = add(box, "div", "", "row");
    const b = button("설정 복사 후 새 분석", () => copySettings(j));
    b.disabled = !!active(current);
    const del = button("결과 삭제", async () => {
      if (await ask("이 결과를 삭제할까요?", j.name + " 폴더와 저장된 파일이 영구 삭제됩니다.", "삭제")) {
        try {
          await api("results/" + j.id, "DELETE");
          selected = null;
          historyList();
        } catch (e) {
          error(e.message);
        }
      }
    });
    del.className = "danger";
    actions.append(b, del);
  } catch (e) {
    error(e.message);
  }
}
async function poll() {
  try {
    const previous = lastId;
    const data = await api("state?after=" + (frame?.frame_id || ""));
    if (previous !== lastId) return;
    online = true;
    lastGood = new Date().toLocaleTimeString("ko-KR");
    document.body.classList.remove("offline");
    text("online", "로컬 엔진 연결됨");
    free = data.free;
    keys = data.keys;
    const j = data.job;
    if (lastId !== j?.id) frame = frozen = null;
    lastId = j?.id;
    if (j?.preview) frame = j.preview;
    const finished = (active(current) || (pendingId && pendingId === j?.id)) && !active(j);
    if (j?.id === pendingId) pendingId = null;
    current = j;
    const busy = !!active(j);
    document.querySelector('[data-go="monitor"]').disabled = !current;
    document.querySelector('[data-go="setup"]').disabled = busy;
    $("new").disabled = busy;
    if (!page) {
      api("devices")
        .then((list) => {
          for (const device of list)
            if (device !== "cpu") $("device").add(new Option(device.toUpperCase(), device));
        })
        .catch(() => {});
    }
    if (!page || (busy && page === "setup")) go(busy ? "monitor" : "setup");
    if (page === "monitor") {
      renderMonitor();
      if (finished && !frozen) $("viewResult").click();
    }
    if (page === "detail") detailStatus();
    if (page === "history" && finished) historyList();
    if (page === "setup") wizard();
  } catch (e) {
    online = false;
    document.body.classList.add("offline");
    text("online", "상태 확인 중" + (lastGood ? " · " + lastGood : ""));
    $("pause").disabled = $("stop").disabled = $("next").disabled = true;
    if (!page) error("로컬 엔진에 연결하는 중입니다.");
  } finally {
    setTimeout(poll, active(current) || starting ? 350 : 1200);
  }
}
choose(true);
poll();
