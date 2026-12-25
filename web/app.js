/* IndexTTS-2 Emotion Studio — Frontend Controller */

const EMO_COLORS = [
  "#f4b958", // 高兴
  "#ef6c6c", // 愤怒
  "#6c94f0", // 悲伤
  "#a77cf2", // 恐惧
  "#96b86a", // 厌恶
  "#7b96b8", // 低落
  "#4fd1e0", // 惊讶
  "#5cd4a2", // 平静
];

const AVATAR_PALETTE = [
  "linear-gradient(135deg,#f4b958,#e07d3c)",
  "linear-gradient(135deg,#66d1b0,#3b9987)",
  "linear-gradient(135deg,#7aa5f8,#5474d6)",
  "linear-gradient(135deg,#f08aa8,#c95a7e)",
  "linear-gradient(135deg,#b491f7,#7d5cd4)",
  "linear-gradient(135deg,#5ad0e6,#3b93b5)",
];

const state = {
  emoNames: ["高兴", "愤怒", "悲伤", "恐惧", "厌恶", "低落", "惊讶", "平静"],
  presets: [],
  config: {},
  refs: [],
  history: [],
  storageBytes: 0,
  selectedRefId: "",
  speed: 1.0,
  emoMode: "vector",
  emoVector: [0.20, 0, 0, 0, 0, 0.28, 0.05, 0.45],
  emoAlpha: 0.80,
  emoAudioPath: "",
  activePresetId: "nostalgia",
  filterTab: "all",
  playingKey: null,
  busy: false,
  uploadedRefPath: "",
  dlTimer: null,
};

const $ = (id) => document.getElementById(id);

async function api(url, opts = {}) {
  const res = await fetch(url, opts);
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.error || `请求失败 (${res.status})`);
  return data;
}

function toast(msg, kind = "ok") {
  const wrap = $("toastWrap");
  const el = document.createElement("div");
  el.className = `toast ${kind}`;
  el.textContent = msg;
  wrap.appendChild(el);
  setTimeout(() => {
    el.style.opacity = "0";
    setTimeout(() => el.remove(), 220);
  }, 2800);
}

function fmtTime(sec) {
  if (!Number.isFinite(sec) || sec < 0) return "0:00";
  const m = Math.floor(sec / 60);
  const s = Math.floor(sec % 60);
  return `${m}:${String(s).padStart(2, "0")}`;
}

function hashColor(str) {
  let h = 0;
  for (let i = 0; i < str.length; i++) h = (h * 31 + str.charCodeAt(i)) >>> 0;
  return AVATAR_PALETTE[h % AVATAR_PALETTE.length];
}

/* ==================== Voice Cast Strip ==================== */
function renderVoices() {
  const strip = $("voiceStrip");
  strip.innerHTML = "";

  if (!state.selectedRefId && state.refs.length > 0) {
    state.selectedRefId = state.refs[0].id;
  }

  for (const ref of state.refs) {
    const card = document.createElement("div");
    card.className = `voice-card${ref.id === state.selectedRefId ? " active" : ""}`;
    const initial = (ref.name || "V").trim().charAt(0).toUpperCase();
    card.innerHTML = `
      <div class="voice-avatar" style="background:${hashColor(ref.name)}">${escapeHtml(initial)}</div>
      <div class="voice-info">
        <div class="voice-name" title="${escapeHtml(ref.name)}">${escapeHtml(ref.name)}</div>
        <div class="voice-sec">${ref.seconds ?? "?"}s · 24kHz</div>
      </div>
      <div class="voice-mini-actions">
        <button class="mini-icon play" title="试听参考干声">▶</button>
        <button class="mini-icon del" title="删除该角色">✕</button>
      </div>
    `;
    card.addEventListener("click", (e) => {
      if (e.target.closest(".mini-icon")) return;
      state.selectedRefId = ref.id;
      renderVoices();
    });
    card.querySelector(".play").addEventListener("click", (e) => {
      e.stopPropagation();
      playUrl(`/media/ref/${encodeURIComponent(ref.file)}`, `参考干声 · ${ref.name}`, `${ref.seconds}s`, null);
    });
    card.querySelector(".del").addEventListener("click", async (e) => {
      e.stopPropagation();
      if (!confirm(`确定删除角色音色「${ref.name}」吗？`)) return;
      try {
        releaseAudioPlayer();
        const res = await api("/api/refs/delete", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ id: ref.id }),
        });
        state.refs = res.refs;
        if (state.selectedRefId === ref.id) state.selectedRefId = state.refs[0]?.id || "";
        renderVoices();
        toast(`已删除角色「${ref.name}」`);
      } catch (err) {
        toast(err.message, "err");
      }
    });
    strip.appendChild(card);
  }

  const addCard = document.createElement("button");
  addCard.type = "button";
  addCard.className = "voice-add-card";
  addCard.innerHTML = `<span>+</span><span>导入 / 裁剪音色</span>`;
  addCard.addEventListener("click", openRefModal);
  strip.appendChild(addCard);
}

/* ==================== Emotion Mixer & Live 8-Axis Radar ==================== */
function renderPresets() {
  const row = $("presetRow");
  row.innerHTML = "";
  for (const p of state.presets) {
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = `preset-chip${state.activePresetId === p.id ? " active" : ""}`;
    btn.textContent = p.name;
    btn.addEventListener("click", () => {
      state.activePresetId = p.id;
      state.emoMode = p.mode;
      state.emoVector = [...p.vector];
      state.emoAlpha = p.alpha;
      syncEmotionUI();
    });
    row.appendChild(btn);
  }
}

function buildSliders() {
  const box = $("emoSliders");
  box.innerHTML = "";
  state.emoNames.forEach((name, idx) => {
    const color = EMO_COLORS[idx % EMO_COLORS.length];
    const item = document.createElement("div");
    item.className = "emo-slider-item";
    item.innerHTML = `
      <div class="emo-slider-head">
        <span class="emo-label"><i class="emo-dot" style="background:${color}"></i>${name}</span>
        <span class="emo-val" id="emoVal${idx}">${state.emoVector[idx].toFixed(2)}</span>
      </div>
      <input type="range" min="0" max="1" step="0.02" value="${state.emoVector[idx]}"
             class="studio-range" id="emoSlider${idx}" style="--thumb-color:${color}" />
    `;
    const slider = item.querySelector("input");
    slider.addEventListener("input", () => {
      state.emoVector[idx] = parseFloat(slider.value);
      state.activePresetId = "";
      $(`emoVal${idx}`).textContent = state.emoVector[idx].toFixed(2);
      renderPresets();
      drawRadar();
    });
    box.appendChild(item);
  });
}

function drawRadar() {
  const svg = $("emoRadar");
  const cx = 120, cy = 120, maxR = 78;
  const n = state.emoNames.length;
  const angle = (i) => -Math.PI / 2 + (i * 2 * Math.PI) / n;

  let html = `
    <defs>
      <radialGradient id="radarFill" cx="50%" cy="50%" r="55%">
        <stop offset="0%" stop-color="#f4b958" stop-opacity="0.48"/>
        <stop offset="100%" stop-color="#e07c38" stop-opacity="0.16"/>
      </radialGradient>
    </defs>
  `;

  // Concentric octagons
  for (const ring of [0.25, 0.5, 0.75, 1.0]) {
    const pts = [];
    for (let i = 0; i < n; i++) {
      const a = angle(i);
      pts.push(`${(cx + Math.cos(a) * maxR * ring).toFixed(1)},${(cy + Math.sin(a) * maxR * ring).toFixed(1)}`);
    }
    html += `<polygon points="${pts.join(" ")}" fill="none" stroke="rgba(255,255,255,${ring === 1 ? 0.14 : 0.06})" stroke-width="1"/>`;
  }

  // Axis spokes & labels
  const polyPts = [];
  let dots = "";
  for (let i = 0; i < n; i++) {
    const a = angle(i);
    const x2 = cx + Math.cos(a) * maxR;
    const y2 = cy + Math.sin(a) * maxR;
    html += `<line x1="${cx}" y1="${cy}" x2="${x2.toFixed(1)}" y2="${y2.toFixed(1)}" stroke="rgba(255,255,255,0.06)" stroke-width="1"/>`;

    const lx = cx + Math.cos(a) * (maxR + 19);
    const ly = cy + Math.sin(a) * (maxR + 18) + 4;
    html += `<text x="${lx.toFixed(1)}" y="${ly.toFixed(1)}" text-anchor="middle" fill="#9aa1b3" font-size="11">${state.emoNames[i]}</text>`;

    const val = Math.max(0.05, Math.min(1, state.emoVector[i] || 0));
    const px = cx + Math.cos(a) * maxR * val;
    const py = cy + Math.sin(a) * maxR * val;
    polyPts.push(`${px.toFixed(1)},${py.toFixed(1)}`);
    if ((state.emoVector[i] || 0) > 0.01) {
      dots += `<circle cx="${px.toFixed(1)}" cy="${py.toFixed(1)}" r="3.4" fill="${EMO_COLORS[i]}" stroke="#0e1016" stroke-width="1.4"/>`;
    }
  }

  html += `<polygon points="${polyPts.join(" ")}" fill="url(#radarFill)" stroke="#eea156" stroke-width="1.8" stroke-linejoin="round"/>`;
  html += dots;
  svg.innerHTML = html;
}

function syncEmotionUI() {
  document.querySelectorAll("#emoModeSwitch button").forEach((b) => {
    b.classList.toggle("active", b.dataset.mode === state.emoMode);
  });
  $("emoVectorBody").classList.toggle("hidden", state.emoMode !== "vector");
  $("emoAudioBody").classList.toggle("hidden", state.emoMode !== "audio");
  $("emoNoneBody").classList.toggle("hidden", state.emoMode !== "none");

  state.emoVector.forEach((v, i) => {
    const sl = $(`emoSlider${i}`);
    if (sl) sl.value = v;
    const lb = $(`emoVal${i}`);
    if (lb) lb.textContent = Number(v).toFixed(2);
  });
  $("alphaRange").value = state.emoAlpha;
  $("alphaRangeAudio").value = state.emoAlpha;
  $("alphaVal").textContent = state.emoAlpha.toFixed(2);
  $("alphaValAudio").textContent = state.emoAlpha.toFixed(2);

  renderPresets();
  drawRadar();
}

/* ==================== Mastering Audio Player ==================== */
const audioEl = $("audioEl");

function releaseAudioPlayer() {
  audioEl.pause();
  audioEl.removeAttribute("src");
  audioEl.load();
  state.playingKey = null;
  $("playerToggle").textContent = "▶";
  $("playerEq").classList.remove("playing");
  $("timeCur").textContent = "0:00";
  $("timeDur").textContent = "0:00";
  $("playerSeek").value = 0;
}

function playUrl(url, title, sub, key) {
  state.playingKey = key;
  $("playerTitle").textContent = title;
  $("playerSub").textContent = sub;
  audioEl.src = url;
  audioEl.play().catch(() => {});
  renderHistory();
}

audioEl.addEventListener("play", () => {
  $("playerToggle").textContent = "❚❚";
  $("playerEq").classList.add("playing");
});
audioEl.addEventListener("pause", () => {
  $("playerToggle").textContent = "▶";
  $("playerEq").classList.remove("playing");
});
audioEl.addEventListener("ended", () => {
  $("playerToggle").textContent = "▶";
  $("playerEq").classList.remove("playing");
});
audioEl.addEventListener("loadedmetadata", () => {
  $("timeDur").textContent = fmtTime(audioEl.duration);
});
audioEl.addEventListener("timeupdate", () => {
  $("timeCur").textContent = fmtTime(audioEl.currentTime);
  if (audioEl.duration > 0) {
    $("playerSeek").value = Math.round((audioEl.currentTime / audioEl.duration) * 1000);
  }
});
$("playerToggle").addEventListener("click", () => {
  if (!audioEl.src) {
    if (state.history.length > 0) {
      const first = state.history[0];
      playUrl(`/media/output/${encodeURIComponent(first.key)}`, first.ref_name || first.reference, first.text, first.key);
    }
    return;
  }
  if (audioEl.paused) audioEl.play();
  else audioEl.pause();
});
$("playerSeek").addEventListener("input", () => {
  if (audioEl.duration > 0) {
    audioEl.currentTime = (Number($("playerSeek").value) / 1000) * audioEl.duration;
  }
});

/* ==================== Take History List ==================== */
function topEmotionBadges(row) {
  if (row.emo_mode === "audio") return `<span class="badge emo">🎙 情绪音频迁移</span>`;
  if (row.emo_mode === "none" || !Array.isArray(row.emo_vector)) return `<span class="badge emo">自然跟随</span>`;
  const pairs = row.emo_vector
    .map((v, i) => ({ v: Number(v), name: state.emoNames[i], color: EMO_COLORS[i] }))
    .filter((x) => x.v >= 0.15)
    .sort((a, b) => b.v - a.v)
    .slice(0, 2);
  if (!pairs.length) return `<span class="badge emo">自然</span>`;
  return pairs
    .map((p) => `<span class="badge emo" style="color:${p.color}">${p.name} ${Math.round(p.v * 100)}%</span>`)
    .join("");
}

function renderHistory() {
  const list = $("takesList");
  const favCount = state.history.filter((r) => r.favorite).length;
  $("countAll").textContent = state.history.length;
  $("countFav").textContent = favCount;
  $("storageText").textContent = `${(state.storageBytes / 1024 / 1024).toFixed(1)} MB`;

  const rows = state.filterTab === "fav" ? state.history.filter((r) => r.favorite) : state.history;
  if (!rows.length) {
    list.innerHTML = `<div class="empty-state">${
      state.filterTab === "fav" ? "还没有标星保留的配音，点击卡片上的 ★ 即可收藏。" : "暂无试听记录，选好角色并点击「生成情绪配音」开始创作吧。"
    }</div>`;
    return;
  }

  list.innerHTML = "";
  for (const r of rows) {
    const card = document.createElement("div");
    card.className = `take-card${state.playingKey === r.key ? " playing" : ""}`;
    const elapsed = r.elapsedSeconds != null ? ` · 耗时 ${r.elapsedSeconds}s` : "";
    card.innerHTML = `
      <div class="take-head">
        <div class="take-badges">
          <span class="badge voice">${escapeHtml(r.ref_name || r.reference)}</span>
          ${topEmotionBadges(r)}
        </div>
        <span class="mono-muted">${r.seconds}s</span>
      </div>
      <div class="take-text">${escapeHtml(r.text || "")}</div>
      <div class="take-foot">
        <span class="take-meta">种子 ${r.seed} · ${r.speed}x${elapsed}</span>
        <div class="take-btns">
          <button class="mini-icon star-btn${r.favorite ? " active" : ""}" title="${r.favorite ? "取消保留" : "标星保留"}">★</button>
          <button class="mini-icon recall" title="把本条台词、角色、情绪和种子填回">↺</button>
          <button class="mini-icon del" title="移入系统回收站">✕</button>
        </div>
      </div>
    `;
    card.addEventListener("click", (e) => {
      if (e.target.closest(".mini-icon")) return;
      playUrl(`/media/output/${encodeURIComponent(r.key)}`, `${r.ref_name || r.reference} · ${r.seconds}s`, r.text || "", r.key);
    });
    card.querySelector(".star-btn").addEventListener("click", async (e) => {
      e.stopPropagation();
      try {
        const res = await api("/api/history/favorite", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ keys: [r.key], favorite: !r.favorite }),
        });
        state.history = res.history;
        state.storageBytes = res.storage_bytes;
        renderHistory();
      } catch (err) {
        toast(err.message, "err");
      }
    });
    card.querySelector(".recall").addEventListener("click", (e) => {
      e.stopPropagation();
      recallTake(r);
    });
    card.querySelector(".del").addEventListener("click", async (e) => {
      e.stopPropagation();
      if (r.favorite) {
        toast("该条目已标星保留，请先取消 ★ 再删除。", "err");
        return;
      }
      if (!confirm("将这条试听移入系统回收站？")) return;
      try {
        if (state.playingKey === r.key) releaseAudioPlayer();
        const res = await api("/api/history/delete", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ keys: [r.key] }),
        });
        state.history = res.history;
        state.storageBytes = res.storage_bytes;
        renderHistory();
        toast("已移入系统回收站");
      } catch (err) {
        toast(err.message, "err");
      }
    });
    list.appendChild(card);
  }
}

function recallTake(r) {
  $("scriptInput").value = r.text || "";
  updateCharCount();
  $("seedInput").value = r.seed ?? 42;
  $("randomSeedCheck").checked = false;
  state.speed = Number(r.speed || 1.0);
  syncSpeedUI();
  if (r.reference && state.refs.some((x) => x.id === r.reference)) {
    state.selectedRefId = r.reference;
    renderVoices();
  }
  if (["vector", "audio", "none"].includes(r.emo_mode)) state.emoMode = r.emo_mode;
  if (Array.isArray(r.emo_vector) && r.emo_vector.length === 8) {
    state.emoVector = r.emo_vector.map(Number);
  }
  if (r.emo_alpha != null) state.emoAlpha = Number(r.emo_alpha);
  if (r.emo_audio) {
    state.emoAudioPath = r.emo_audio;
    $("emoFileLabel").textContent = `已加载情绪音频：${r.emo_audio.split(/[\\/]/).pop()}`;
  }
  state.activePresetId = "";
  syncEmotionUI();
  toast("参数与情绪配置已填回，并锁定种子以便复现");
}

/* ==================== Generation Lifecycle ==================== */
function setGenStatus(text, cls = "") {
  const line = $("genStatusLine");
  line.className = `status-line ${cls}`.trim();
  $("genStatusText").textContent = text;
}

function setBusy(busy) {
  state.busy = busy;
  $("btnGenerate").disabled = busy;
  $("btnGenerate").querySelector(".gen-idle-icon").classList.toggle("hidden", busy);
  $("btnGenerate").querySelector(".gen-wave").classList.toggle("hidden", !busy);
  $("genBtnLabel").textContent = busy ? "正在合成中…" : "生成情绪配音";
}

async function triggerGenerate() {
  if (state.busy) return;
  const text = $("scriptInput").value.trim();
  if (!state.selectedRefId) {
    toast("请先点击「+ 导入 / 裁剪角色」添加至少一个角色音色", "err");
    openRefModal();
    return;
  }
  if (!text) {
    toast("请输入台词文本", "err");
    return;
  }
  if (state.emoMode === "audio" && !state.emoAudioPath) {
    toast("请先上传一段情绪参考音频，或切换到「8 维向量」模式", "err");
    return;
  }

  setBusy(true);
  setGenStatus("正在发送任务到本地推理引擎…", "busy");
  try {
    const res = await api("/api/generate", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        text,
        reference: state.selectedRefId,
        emo_mode: state.emoMode,
        emo_vector: state.emoVector,
        emo_alpha: state.emoAlpha,
        emo_audio: state.emoAudioPath,
        speed: state.speed,
        seed: Number($("seedInput").value || 42),
        random_seed: $("randomSeedCheck").checked,
      }),
    });
    if (res.seed != null) $("seedInput").value = res.seed;
    pollGeneration();
  } catch (err) {
    setBusy(false);
    setGenStatus(`生成失败：${err.message}`, "error");
    toast(err.message, "err");
  }
}

async function pollGeneration() {
  try {
    const data = await api("/api/status");
    const job = data.job || {};
    if (data.gpu_info && data.gpu_info.gpu) {
      const lv = data.gpu_info.low_vram ? " · 8GB 低显存卸载加速" : "";
      $("gpuMeta").textContent = `${data.gpu_info.gpu} (${data.gpu_info.vram_gb} GB)${lv} · 本地离线`;
    }
    if (job.busy) {
      setGenStatus(job.message || "正在合成语音…", "busy");
      setTimeout(pollGeneration, 450);
      return;
    }
    setBusy(false);
    if (job.stage === "done" && job.last_result) {
      setGenStatus(job.message || "生成完成", "");
      const h = await api("/api/history");
      state.history = h.history;
      state.storageBytes = h.storage_bytes;
      renderHistory();
      const latest = state.history[0];
      if (latest) {
        playUrl(`/media/output/${encodeURIComponent(latest.key)}`, `${latest.ref_name || latest.reference} · ${latest.seconds}s`, latest.text || "", latest.key);
      }
      toast(job.message || "配音生成完成！");
    } else if (job.stage === "error") {
      setGenStatus(job.message || "生成失败", "error");
      toast(job.error || "生成失败", "err");
    } else {
      setGenStatus(job.message || "就绪", "");
    }
  } catch (err) {
    setBusy(false);
    setGenStatus(`状态查询中断：${err.message}`, "error");
  }
}

/* ==================== Upload & Reference Trimmer Modal ==================== */
async function uploadRawFile(file, kind = "ref") {
  const res = await fetch(`/api/upload/raw?kind=${encodeURIComponent(kind)}`, {
    method: "POST",
    headers: { "X-Filename": encodeURIComponent(file.name) },
    body: file,
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.error || "上传失败");
  return data;
}

function openRefModal() {
  state.uploadedRefPath = "";
  $("refFileInput").value = "";
  $("refFileLabel").textContent = "拖入音视频文件（MP4 / MP3 / M4A / WAV / FLAC），或点击浏览";
  $("refNameInput").value = "";
  $("refStartInput").value = "0";
  $("refEndInput").value = "";
  $("trimPreviewBox").classList.add("hidden");
  $("trimAudioEl").src = "";
  $("refModal").classList.remove("hidden");
}

function bindDropzone(zoneEl, inputEl, onFile) {
  zoneEl.addEventListener("click", () => inputEl.click());
  inputEl.addEventListener("change", () => {
    if (inputEl.files && inputEl.files[0]) onFile(inputEl.files[0]);
  });
  zoneEl.addEventListener("dragover", (e) => {
    e.preventDefault();
    zoneEl.classList.add("dragover");
  });
  zoneEl.addEventListener("dragleave", () => zoneEl.classList.remove("dragover"));
  zoneEl.addEventListener("drop", (e) => {
    e.preventDefault();
    zoneEl.classList.remove("dragover");
    if (e.dataTransfer.files && e.dataTransfer.files[0]) onFile(e.dataTransfer.files[0]);
  });
}

/* ==================== Setup Wizard & Diagnostics ==================== */
function renderDoctor(d) {
  const pill = $("envPill");
  pill.classList.remove("ok", "err");

  if (d.ready) {
    pill.classList.add("ok");
    $("envPillText").textContent = `就绪 · ${d.gpu || "CUDA"}`;
    $("gpuMeta").textContent = `${d.gpu} (${d.vram_gb} GB) · 本地离线运行`;
    $("setupBanner").classList.add("hidden");
  } else {
    pill.classList.add("err");
    $("envPillText").textContent = "需配置环境";
    $("setupBanner").classList.remove("hidden");
    const reasons = [];
    if (!d.cuda) reasons.push("未检测到 CUDA GPU");
    if (!d.indextts_ok) reasons.push("未检测到 indextts 模块");
    if (!d.models_ok) reasons.push(`缺少 ${d.missing_models.length} 个权重文件`);
    $("setupBannerMsg").textContent = `当前环境未完全就绪（${reasons.join(" / ")}），点击右侧按钮可一键扫描 ComfyUI 或自动下载权重。`;
    $("gpuMeta").textContent = d.gpu ? `${d.gpu} (${d.vram_gb} GB) · 待完成环境配置` : "等待配置本地推理环境";
  }

  const setCard = (id, ok, text) => {
    const el = $(id);
    el.classList.remove("ok", "warn");
    el.classList.add(ok ? "ok" : "warn");
    el.querySelector(".diag-val").textContent = text;
  };
  setCard("diagGpu", d.cuda, d.cuda ? `✓ ${d.gpu} (${d.vram_gb} GB)` : "⚠ 未检测到 CUDA");
  setCard("diagPy", d.python_ok && d.indextts_ok, d.indextts_ok ? "✓ indextts 就绪" : "⚠ 未找到 indextts 模块");
  setCard(
    "diagModel",
    d.models_ok,
    d.models_ok ? `✓ 完整 (${d.present_models_count}/${d.total_models_count})` : `⚠ 缺少 ${d.missing_models.length} 个文件`
  );
}

async function runDoctor() {
  const btn = $("btnRecheck");
  const oldLabel = btn ? btn.textContent : "";
  if (btn) {
    btn.disabled = true;
    btn.textContent = "正在体检…";
  }
  try {
    const d = await api("/api/doctor");
    renderDoctor(d);
    return d;
  } catch (err) {
    $("envPillText").textContent = "体检失败";
    return null;
  } finally {
    if (btn) {
      btn.disabled = false;
      btn.textContent = oldLabel || "重新体检";
    }
  }
}

function openSettingsModal() {
  $("cfgPython").value = state.config.python_exe || "";
  $("cfgModelDir").value = state.config.model_dir || "checkpoints";
  $("cfgRepo").value = state.config.indextts_repo || "";
  $("cfgLowVram").value = state.config.low_vram_mode || "auto";
  $("cfgFp16").checked = state.config.use_fp16 !== false;
  $("cfgKernel").checked = Boolean(state.config.use_cuda_kernel);
  $("settingsModal").classList.remove("hidden");
  runDoctor();
}

async function startDownload(source) {
  try {
    const modelDir = $("cfgModelDir").value.trim() || "checkpoints";
    $("dlLog").classList.remove("hidden");
    $("dlLog").textContent = `正在启动 ${source} 下载任务（目标：${modelDir}）…`;
    await api("/api/download", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ source, model_dir: modelDir }),
    });
    pollDownload();
  } catch (err) {
    toast(err.message, "err");
  }
}

async function pollDownload() {
  try {
    const d = await api("/api/download/status");
    $("dlLog").classList.remove("hidden");
    $("dlLog").textContent = (d.logs || []).join("\n");
    $("dlLog").scrollTop = $("dlLog").scrollHeight;
    if (d.running) {
      setTimeout(pollDownload, 900);
    } else if (d.done) {
      toast("模型权重下载完成！");
      runDoctor();
    } else if (d.error) {
      toast(d.error, "err");
    }
  } catch {
    // ignore transient errors
  }
}

/* ==================== Misc Helpers & Event Wiring ==================== */
function escapeHtml(s) {
  return String(s).replace(/[&<>"']/g, (m) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[m]));
}

function updateCharCount() {
  $("charCount").textContent = `${$("scriptInput").value.length} / 500`;
}

function syncSpeedUI() {
  document.querySelectorAll("#speedPills button").forEach((b) => {
    b.classList.toggle("active", Number(b.dataset.speed) === state.speed);
  });
}

function wireEvents() {
  $("scriptInput").addEventListener("input", updateCharCount);
  $("scriptInput").addEventListener("keydown", (e) => {
    if ((e.ctrlKey || e.metaKey) && e.key === "Enter") {
      e.preventDefault();
      triggerGenerate();
    }
  });

  document.querySelectorAll("#speedPills button").forEach((b) => {
    b.addEventListener("click", () => {
      state.speed = Number(b.dataset.speed);
      syncSpeedUI();
    });
  });

  document.querySelectorAll("#emoModeSwitch button").forEach((b) => {
    b.addEventListener("click", () => {
      state.emoMode = b.dataset.mode;
      syncEmotionUI();
    });
  });

  const syncAlpha = (v) => {
    state.emoAlpha = parseFloat(v);
    $("alphaRange").value = state.emoAlpha;
    $("alphaRangeAudio").value = state.emoAlpha;
    $("alphaVal").textContent = state.emoAlpha.toFixed(2);
    $("alphaValAudio").textContent = state.emoAlpha.toFixed(2);
  };
  $("alphaRange").addEventListener("input", (e) => syncAlpha(e.target.value));
  $("alphaRangeAudio").addEventListener("input", (e) => syncAlpha(e.target.value));

  document.querySelectorAll("#historyTabs button").forEach((b) => {
    b.addEventListener("click", () => {
      state.filterTab = b.dataset.filter;
      document.querySelectorAll("#historyTabs button").forEach((x) => x.classList.toggle("active", x === b));
      renderHistory();
    });
  });

  $("btnGenerate").addEventListener("click", triggerGenerate);
  $("btnAddRefTop").addEventListener("click", openRefModal);
  $("btnSettings").addEventListener("click", openSettingsModal);
  $("envPill").addEventListener("click", openSettingsModal);
  $("btnBannerFix").addEventListener("click", openSettingsModal);

  $("btnFreeVram").addEventListener("click", async () => {
    await api("/api/stop", { method: "POST" });
    setBusy(false);
    setGenStatus("已停止后台进程并释放 GPU 显存", "");
    toast("GPU 显存已释放");
  });

  $("btnOpenOut").addEventListener("click", () => api("/api/open-outputs", { method: "POST" }));

  $("btnCleanUnkept").addEventListener("click", async () => {
    const unkept = state.history.filter((r) => !r.favorite);
    if (!unkept.length) {
      toast("没有可清理的未保留项");
      return;
    }
    if (!confirm(`确定将 ${unkept.length} 条未标星试听移入系统回收站？（已保留 ★ 项目不受影响）`)) return;
    try {
      releaseAudioPlayer();
      const res = await api("/api/history/clean-unkept", { method: "POST" });
      state.history = res.history;
      state.storageBytes = res.storage_bytes;
      renderHistory();
      toast(`已将 ${res.deleted} 条试听移入回收站`);
    } catch (err) {
      toast(err.message, "err");
    }
  });

  // Modal close buttons
  document.querySelectorAll("[data-close]").forEach((btn) => {
    btn.addEventListener("click", () => $(btn.dataset.close).classList.add("hidden"));
  });

  // Dropzones
  bindDropzone($("refDropzone"), $("refFileInput"), async (file) => {
    try {
      $("refFileLabel").textContent = `正在上传 ${file.name}…`;
      const up = await uploadRawFile(file, "ref");
      state.uploadedRefPath = up.path;
      $("refFileLabel").textContent = `✓ 已选择：${up.name}`;
      if (!$("refNameInput").value.trim()) {
        $("refNameInput").value = file.name.replace(/\.[^.]+$/, "").slice(0, 22);
      }
    } catch (err) {
      toast(err.message, "err");
    }
  });

  bindDropzone($("emoDropzone"), $("emoFileInput"), async (file) => {
    try {
      $("emoFileLabel").textContent = `正在加载 ${file.name}…`;
      const up = await uploadRawFile(file, "emo");
      state.emoAudioPath = up.path;
      $("emoFileLabel").textContent = `✓ 已选择情绪参考：${up.name}`;
      toast("情绪参考音频已就绪");
    } catch (err) {
      toast(err.message, "err");
    }
  });

  $("btnPreviewTrim").addEventListener("click", async () => {
    if (!state.uploadedRefPath) return toast("请先拖入或选择参考音视频文件", "err");
    try {
      $("btnPreviewTrim").disabled = true;
      const res = await api("/api/refs/preview", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          src_path: state.uploadedRefPath,
          start_sec: Number($("refStartInput").value || 0),
          end_sec: $("refEndInput").value.trim(),
        }),
      });
      $("trimPreviewBox").classList.remove("hidden");
      $("trimAudioEl").src = res.preview_url;
      $("trimAudioEl").play().catch(() => {});
      $("trimSecLabel").textContent = `截取时长 ${res.seconds}s`;
    } catch (err) {
      toast(err.message, "err");
    } finally {
      $("btnPreviewTrim").disabled = false;
    }
  });

  $("btnSaveRef").addEventListener("click", async () => {
    const name = $("refNameInput").value.trim();
    if (!state.uploadedRefPath || !name) return toast("请先选择音视频文件并填写角色名称", "err");
    try {
      $("btnSaveRef").disabled = true;
      const res = await api("/api/refs/save", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          src_path: state.uploadedRefPath,
          name,
          start_sec: Number($("refStartInput").value || 0),
          end_sec: $("refEndInput").value.trim(),
        }),
      });
      state.refs = res.refs;
      state.selectedRefId = res.item.id;
      renderVoices();
      $("refModal").classList.add("hidden");
      toast(`已添加角色「${res.item.name}」（${res.item.seconds}s）`);
    } catch (err) {
      toast(err.message, "err");
    } finally {
      $("btnSaveRef").disabled = false;
    }
  });

  // Settings actions
  $("btnAutoScan").addEventListener("click", async () => {
    const btn = $("btnAutoScan");
    const oldText = btn.textContent;
    btn.disabled = true;
    btn.textContent = "正在扫描本机…";
    try {
      const res = await api("/api/scan");
      const box = $("scanResults");
      box.classList.remove("hidden");
      if (!res.candidates.length) {
        box.innerHTML = `<div class="scan-item"><span>未在常见盘符扫描到现成 ComfyUI 或模型目录，可手动填写或直接点击下方下载权重。</span></div>`;
        return;
      }
      box.innerHTML = "";
      for (const c of res.candidates) {
        const item = document.createElement("div");
        item.className = "scan-item";
        item.innerHTML = `
          <div><strong>${escapeHtml(c.label)}</strong><div class="mono-muted">${escapeHtml(c.model_dir)}</div></div>
          <button class="btn btn-accent btn-xs">一键填入</button>
        `;
        item.querySelector("button").addEventListener("click", () => {
          $("cfgPython").value = c.python_exe || "";
          $("cfgModelDir").value = c.model_dir || "checkpoints";
          $("cfgRepo").value = c.indextts_repo || "";
          toast("已自动填入路径，请点击「保存设置」生效");
        });
        box.appendChild(item);
      }
    } catch (err) {
      toast(err.message, "err");
    } finally {
      btn.disabled = false;
      btn.textContent = oldText;
    }
  });

  $("btnDlModelScope").addEventListener("click", () => startDownload("modelscope"));
  $("btnDlHF").addEventListener("click", () => startDownload("huggingface"));
  $("btnRecheck").addEventListener("click", runDoctor);

  $("btnSaveSettings").addEventListener("click", async () => {
    const btn = $("btnSaveSettings");
    const oldText = btn.textContent;
    btn.disabled = true;
    btn.textContent = "正在保存并检测…";
    try {
      const payload = {
        python_exe: $("cfgPython").value.trim(),
        model_dir: $("cfgModelDir").value.trim() || "checkpoints",
        indextts_repo: $("cfgRepo").value.trim(),
        low_vram_mode: $("cfgLowVram").value,
        use_fp16: $("cfgFp16").checked,
        use_cuda_kernel: $("cfgKernel").checked,
        theme: "dark",
      };
      const res = await api("/api/config", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      state.config = res.config;
      if (res.doctor) {
        renderDoctor(res.doctor);
        if (res.doctor.ready) {
          toast("✓ 设置已保存，环境检测全部通过！");
          $("settingsModal").classList.add("hidden");
        } else {
          toast("设置已保存，请查看上方体检卡片补全缺失项");
        }
      } else {
        toast("✓ 环境设置已保存");
        await runDoctor();
      }
    } catch (err) {
      toast(`保存失败：${err.message}`, "err");
    } finally {
      btn.disabled = false;
      btn.textContent = oldText;
    }
  });
}

async function init() {
  wireEvents();
  try {
    const boot = await api("/api/bootstrap");
    state.emoNames = boot.emo_names || state.emoNames;
    state.presets = boot.presets || [];
    state.config = boot.config || {};
    state.refs = boot.refs || [];
    state.history = boot.history || [];
    state.storageBytes = boot.storage_bytes || 0;

    buildSliders();
    renderVoices();
    syncEmotionUI();
    renderHistory();
    updateCharCount();
    runDoctor();

    // Resume live progress if page was reloaded during an active generation
    const st = await api("/api/status").catch(() => null);
    if (st && st.job && st.job.busy) {
      setBusy(true);
      pollGeneration();
    }
  } catch (err) {
    toast(`初始化失败：${err.message}`, "err");
  }
}

init();
