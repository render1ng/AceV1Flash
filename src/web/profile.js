import {exampleFamily} from "/prompts.js";
import {renderTimeline} from "/stage-timeline.js";
import {language, serverText, t} from "/i18n.js";

const byId = (name) => document.getElementById("profile-" + name);
const text = (key, values) => t("profile." + key, values);
// The example families of the benchmark suite, as catalog keys under "profile.genre.".
const GENRES = {Country:"country", Pop:"pop", Dance:"dance", Electronic:"electronic", Metal:"metal",
  "Hip Hop":"hip_hop", "Regional Music":"regional"};
const number = (value) => Number.isFinite(value) ? value.toFixed(1) : "—";
// The "pytorch" route is the vLLM language model with the PyTorch DiT and audio decoder;
// naming it by the audio models alone reads as if the language model ran on PyTorch too.
const runtime = (backend) => backend === "pytorch" ? "vLLM + PyTorch" : backend?.toUpperCase();
const label = (row) => [row.model, runtime(row.backend), row.precision, text(row.mode), "AR ×" + row.concurrency,
  row.swaps ? text("swap") : ""].filter(Boolean).join(" · ");
const stages = ["plan", "abc", "music"];
const make = (tag, value) => {
  const node = document.createElement(tag);
  if (value != null) node.textContent = value;
  return node;
};

function capacity(device, unified) {
  if (!Number.isFinite(device?.total_mib)) return text("capacityUnknown");
  const gib = Number((device.total_mib / 1024).toFixed(1));
  return text(unified ? "unifiedCapacity" : "vramCapacity", {gib});
}

// Profile and ordinary song generation share the same three timing lanes.
function sampleTimeline(sample) {
  const items = [];
  for (const stage of stages) {
    for (const span of sample.stages?.[stage]?.spans || []) {
      const start = Math.max(0, span.start - (sample.queue_seconds || 0));
      const seconds = span.end - span.start;
      items.push({lane:"lm", stage, label:stageName(stage), start, end:start + seconds, seconds});
    }
  }
  const active = sample.live_stage;
  if (active && active.seconds > 0) {
    items.push({lane:"lm", stage:active.stage, label:stageName(active.stage), start:Math.max(0, active.start),
      end:Math.max(0, active.start) + active.seconds, seconds:active.seconds});
  }
  for (const w of sample.windows || []) {
    if (!["dit","decoder"].includes(w.event) || !Number.isFinite(w.seconds) || !Number.isFinite(w.elapsed)) continue;
    items.push({lane:w.event === "dit" ? "dit" : "decoder", label:w.start + "–" + w.end,
      start:Math.max(0,w.elapsed-w.seconds), end:w.elapsed, seconds:w.seconds});
  }
  return items;
}

function stageName(stage) {
  return {plan:"Plan", abc:"ABC", music:"Music"}[stage] || stage;
}

// All three stages share one scale. The marker is the song mean and the
// shaded interval spans one sample standard deviation on either side.
function rateBands(statistics, live) {
  const chart = make("section");
  chart.className = "rate-chart";
  const rows = stages.map(stage => {
    const {mean, sd} = statistics?.[stage] || {};
    const rates = live.map(s => s.live_stage)
      .filter(s => s?.stage === stage && Number.isFinite(s.tok_s));
    const now = rates.length ? rates.reduce((sum, s) => sum + s.tok_s, 0) / rates.length : null;
    return {stage, mean, sd, now};
  });
  const largest = Math.max(1, ...rows.map(r => Math.max((r.mean || 0) + (r.sd || 0), r.now || 0)));
  const step = 10 ** Math.floor(Math.log10(largest));
  const scale = Math.ceil(largest / step) * step;
  chart.append(make("h3", "AR · tok/s"), make("small", text("rateLegend")));
  for (const {stage, mean, sd, now} of rows) {
    const row = make("div");
    row.className = "rate-row";
    row.dataset.stage = stage;
    const track = make("span");
    track.className = "rate-track";
    if (Number.isFinite(mean)) {
      if (Number.isFinite(sd) && sd > 0) {
        const band = make("i");
        const lower = Math.max(0, mean - sd);
        band.className = "rate-band";
        band.style.left = lower / scale * 100 + "%";
        band.style.width = (mean + sd - lower) / scale * 100 + "%";
        track.append(band);
      }
      const marker = make("i");
      marker.className = "rate-mean";
      marker.style.left = mean / scale * 100 + "%";
      track.append(marker);
    }
    const values = make("span");
    values.className = "rate-values";
    values.append(make("strong", number(mean)));
    if (Number.isFinite(sd)) values.append(make("small", " ± " + number(sd)));
    if (Number.isFinite(now)) {
      const dot = make("i");
      dot.className = "rate-now";
      dot.style.left = now / scale * 100 + "%";
      track.append(dot);
      values.append(make("em", text("rateNow") + " " + number(now)));
    }
    row.append(make("b", stageName(stage)), track, values);
    chart.append(row);
  }
  const axis = make("div");
  axis.className = "rate-axis";
  axis.append(make("span", "0"), make("span", scale + " tok/s"));
  chart.append(axis);
  return chart;
}

function songBar(s, title, scale, chosen, click) {
  const button = make("button");
  button.type = "button";
  button.className = "bench-song";
  button.setAttribute("aria-pressed", chosen);
  button.onclick = click;
  const track = make("span");
  track.className = "bench-song-track";
  const first = s.first_pcm_seconds;
  if (Number.isFinite(first)) {
    const fill = make("i");
    fill.style.width = Math.min(100, first / scale * 100) + "%";
    const marker = make("b");
    marker.className = "bench-first";
    marker.style.left = fill.style.width;
    track.append(fill, marker);
  }
  button.append(make("span", title), track,
    make("strong", Number.isFinite(first) ? number(first) + " s" : "—"));
  return button;
}

function factList(pairs) {
  const list = make("dl");
  list.className = "bench-values";
  for (const [key,value] of pairs) {
    if (value == null) continue;
    list.append(make("dt",key),make("dd",value));
  }
  return list;
}

function choices(select, entries, value) {
  // Keep native pickers open and keyboard focus stable between progress ticks.
  if (select.length !== entries.length || entries.some(([k,v],i) =>
    select.options[i].value !== String(k) || select.options[i].text !== v)) {
    select.replaceChildren(...entries.map(([k,v]) => new Option(v,k)));
  }
  select.value = value;
}

// Use real installed recipes from the service. Opening the dialog never submits work.
function selectionForm(get, error) {
  let catalog = null;
  const adapter = byId("adapter");
  const checks = (id) => [...byId(id).querySelectorAll("input:checked")].map(input => JSON.parse(input.value));
  const device = () => catalog?.devices.find(d => d.id === adapter.value);
  const selection = () => ({
    device: adapter.value, samples: checks("samples"), bits: checks("bits"),
    modes: checks("modes"), concurrency: checks("concurrency"),
  });

  function populate(id, items, selected) {
    const container = byId(id);
    container.replaceChildren();
    for (const [value, title] of items) {
      const label = make("label"), input = make("input");
      input.type = "checkbox";
      input.value = JSON.stringify(value);
      input.checked = selected.includes(value);
      label.title = title;
      label.append(input, make("span", title));
      container.append(label);
    }
  }

  const precision = (v) => v === null ? text("config") : v === 16
    ? (device()?.backend === "cpp" ? "FP16" : "BF16") : "INT" + v;
  function update() {
    const d = device(), chosen = selection();
    const count = chosen.samples.length;
    const runs = count * chosen.bits.length * chosen.modes.length * chosen.concurrency.length;
    byId("count").value = count;
    byId("start").disabled = !d || !runs;
    byId("machine").textContent = d?.name || text("noRecipe");
    byId("capacity").textContent = d ? capacity(d, d.unified_memory) : "";
    byId("recipe").textContent = !d ? "" : !runs ? text("selectOne") : [
      runtime(d.backend), chosen.bits.map(precision).join("/"),
      chosen.modes.map(m => text(m)).join("/"), "AR ×" + chosen.concurrency.join("/"),
      text(count === runs ? "songsOnly" : "jobs", {songs:count, runs})
    ].join(" · ");
  }

  function chooseDevice() {
    const d = device();
    populate("bits", (d?.bits || []).map(v => [v, precision(v)]), d?.bits.slice(0,1) || []);
    populate("concurrency", (d?.concurrency || []).map(v => [v, String(v)]), [1]);
    update();
  }
  adapter.onchange = chooseDevice;
  for (const field of ["bits","modes","samples","concurrency"]) byId(field).onchange = update;
  byId("count").onchange = () => {
    const inputs = [...byId("samples").querySelectorAll("input")];
    const n = Math.max(1, Math.min(inputs.length, Math.floor(Number(byId("count").value) || 1)));
    const ordered = [...inputs.filter(i => i.checked), ...inputs.filter(i => !i.checked)];
    ordered.forEach((input, i) => { input.checked = i < n; });
    update();
  };
  async function load() {
    if (catalog) { update(); return; }
    byId("start").disabled = true;
    try {
      catalog = await get("/api/profile/options");
      adapter.replaceChildren(...catalog.devices.map(d => new Option(d.name + " · " + runtime(d.backend), d.id)));
      byId("count").max = catalog.samples.length;
      populate("samples", catalog.samples.map(c => [c.id, c.id + " · " +
        (c.language?.toUpperCase() || text("instrumental")) + " · " + c.caption]), catalog.defaults);
      populate("modes", [["stream",text("stream")],["whole",text("whole")]], ["stream"]);
      chooseDevice();
    } catch (e) { catalog = null; error(e.message); }
  }
  return {load, selection};
}

export function setupProfile(api, updateModels) {
  const dialog = byId("dialog");
  let report = null, timer = 0, generation = 0, selected = 0, stopping = false, cachedDetail = null;
  const get = async (path, data) => (await api(path, data)).json();
  function url(id, compact = false) {
    const query = new URLSearchParams();
    if (id) query.set("id", id);
    if (compact) query.set("compact", "1");
    if (id !== "reference" && byId("baseline").value) query.set("compare", byId("baseline").value);
    return "/api/profile?" + query;
  }
  const error = (message) => { byId("error").textContent = serverText(message || ""); };

  const form = selectionForm(get, error);
  let savedReports = [];
  let compareAxis = "precision";
  let compareMetric = "first_pcm_seconds";
  function pane(showReport) {
    byId("setup").hidden = showReport;
    byId("report-pane").hidden = !showReport;
    byId("nav").hidden = showReport;
    byId("badge").hidden = !showReport;
    byId("tab-run").setAttribute("aria-pressed", String(!showReport));
    byId("tab-report").setAttribute("aria-pressed", String(showReport));
  }
  byId("tab-run").onclick = () => { pane(false); void form.load(); };
  byId("tab-report").onclick = () => { pane(true); void refresh(); };

  let view = "songs", pinned = null, manualConfig = false, plotKey = "";
  function selectSong(id) {
    pinned = id === pinned ? null : id;
    render();
  }
  byId("views").onclick = (event) => {
    const button = event.target.closest("button");
    if (button) { view = button.value; render(); }
  };
  byId("config").onchange = () => {
    selected = Number(byId("config").value);
    pinned = null;
    manualConfig = true;
    render();
    if (report?.status === "running") void refresh();
  };

  function sampleTitle(s) {
    const sample = report.suite?.samples?.find(entry => entry.id === s.id);
    if (!sample) return s.id;
    const lang = sample.language ? new Intl.DisplayNames([language],{type:"language"}).of(sample.language) : text("instrumental");
    const family=exampleFamily(sample.example_id);
    const genre=GENRES[family] ? text("genre."+GENRES[family]) : family;
    return s.id+"　"+(lang && genre ? text("sampleLabel",{language:lang,genre}) : lang || genre);
  }

  function render() {
    const active = report?.status === "running";
    const progress = report?.progress || {};
    if (active && !manualConfig && Number.isInteger(progress.index)) selected = progress.index;
    const base = report?.rows?.[selected];
    const row = active && cachedDetail?.id === report.id && cachedDetail.row.index === selected
      ? {...cachedDetail.row,...base,samples:cachedDetail.row.samples} : base;
    const live = active && progress.index === selected ? progress.live_samples || [] : [];
    const bySample = new Map((row?.samples || []).map(s=>[s.id,s]));
    for (const s of live) if (!bySample.has(s.id)) bySample.set(s.id,s);
    const samples = [...bySample.values()];
    const detail = bySample.get(pinned) || bySample.get(live[0]?.id) || samples[0];
    byId("tab-run").disabled = active;
    byId("badge").textContent = report ? text(report.status) : "";
    const comparisonSource = savedReports.find(r => r.status==="complete" && r.groups>1 && r.device===report?.device?.gpu?.name);
    byId("history-compare").hidden = active || !comparisonSource || view==="configs";
    byId("history-compare").onclick = () => {
      byId("history").value=comparisonSource.id;
      view="configs"; selected=0; pinned=null; plotKey="";
      void refresh();
    };
    byId("stop").hidden = !active;
    byId("stop").disabled = stopping;
    byId("results").hidden = !row;
    byId("download").hidden = byId("markdown").hidden = !report;
    byId("config").hidden = (report?.rows?.length || 0)<2;
    choices(byId("config"),(report?.rows || []).map((r,i)=>[i,label(r)]),selected);
    byId("single-config").textContent = row && byId("config").hidden ? label(row) : "";
    const device = report?.device;
    byId("device").textContent = device ? [device.gpu?.name, capacity({
      total_mib: device.gpu?.total_mib ?? (device.unified_memory ? device.ram_mib : null)
    }, device.unified_memory)].filter(Boolean).join(" · ") : "";
    const status = [report?.profile_mode === "reused" ? text("samplesSource") : report && text("localRun")];
    if (report?.total_samples) status.push(text("measuredCount",{n:report.completed_samples,total:report.total_samples}));
    if (active && progress.phase) status.push(text(progress.phase === "export" ? "exporting" : progress.phase),...(progress.sample_ids||[]));
    if (!active && report?.finished_at && report?.started_at && report.profile_mode!=="reused") {
      const seconds=Math.round(report.finished_at-report.started_at);
      status.push(text("wallTime",{m:Math.floor(seconds/60),s:seconds%60}));
    }
    byId("status").textContent = report ? status.filter(Boolean).join(" · ") : text("noReports");
    byId("issue").textContent = [report?.error, report?.restore_error, row?.status!=="ok" && row?.reason]
      .filter(Boolean).map(serverText).join(" · ");
    const bar = byId("bar"); bar.hidden = !active;
    if (report?.total_samples) { bar.max=report.total_samples; bar.value=report.resolved_samples; }
    else bar.removeAttribute("value");
    byId("headline").replaceChildren();
    if (!report) { byId("comparison").replaceChildren(); return; }
    byId("download").href=url(report.id);
    byId("download").download="acemusic-profile-"+report.id+".json";
    byId("markdown").href="/api/profile/report.md?id="+encodeURIComponent(report.id);
    byId("markdown").download="acemusic-profile-"+report.id+".md";
    byId("baseline").disabled=report.id==="reference";
    const cmp = byId("comparison");
    cmp.replaceChildren();
    if (report.comparison) {
      if (!report.comparison.compatible) cmp.textContent=text("incompatible");
      else {
        const pairs = [[text("batchDelta"),row?.delta_realtime_percent,"%"],[text("netPeak"),row?.delta_device_peak_increase_mib," MiB"],
          ...stages.map(k=>[stageName(k),row?.delta_stage_tok_s?.[k]," tok/s"])];
        const values = pairs.filter(([,v])=>Number.isFinite(v)).map(([k,v,u])=>[k,(v>0?"+":"")+number(v)+u]);
        if (values.length) cmp.append(factList(values)); else cmp.textContent=text("noMatch");
      }
    }
    if (!row) return;
    const mem = (live.length && progress.memory) || row.memory || row.configuration?.load_memory;
    const metrics = [[text("scoreFirst"),row.statistics?.first_pcm_seconds?.mean," s",1],
      [text("scoreSpeed"),row.statistics?.inverse_rtf?.mean,"×",2],
      [text("scoreTotal"),row.statistics?.generation_seconds?.mean," s",1],
      [text("netPeak"), Number.isFinite(mem?.device_peak_increase_mib) ? mem.device_peak_increase_mib/1024 : NaN," GiB",2]];
    for (const [name,v,unit,digits] of metrics) {
      if (!Number.isFinite(v)) continue;
      const box=make("div");
      box.append(make("strong",v.toFixed(digits)+unit),make("small",name));
      byId("headline").append(box);
    }
    for (const button of byId("views").querySelectorAll("button")) {
      button.hidden=button.value==="configs" && report.rows.length<2;
      button.setAttribute("aria-pressed",button.value===view);
    }
    const plot = byId("plot");
    // Preserve disclosure, focus and hover between reads that carry no new measurements.
    const key=JSON.stringify([report.id,selected,view,pinned,samples.map(s=>[s.id,s.status,s.elapsed,s.windows?.length,s.generation_seconds]),
      row.status,report.status,live.map(s => [s.id, s.live_stage?.stage, s.live_stage?.tok_s]),progress.memory?.latest?.seconds,report.rows.map(r=>r.status)]);
    if (key===plotKey) return;
    plotKey=key;
    const focus = plot.contains(document.activeElement) && document.activeElement.dataset.focus;
    plot.replaceChildren();
    if (view==="memory") {
      const vals=[[text("netPeak"),mem?.device_peak_increase_mib],
        [text("baselineMemory"),mem?.baseline_device_used_mib],
        [text("absolutePeak"),mem?.peak_device_used_mib ?? mem?.device_used_mib],
        [text("memDevice"),mem?.latest?.device_used_mib],
        [text("memPhysical"),mem?.worker_footprint_mib],[text("memProcess"),mem?.worker_rss_mib]];
      const measured=vals.filter(([,v])=>Number.isFinite(v)).map(([k,v])=>[k,(v/1024).toFixed(2)+" GiB"]);
      if (measured.length) plot.append(factList(measured)); else plot.append(make("p",text("noMemory")));
      if (Number.isFinite(mem?.device_used_mib) && !Number.isFinite(mem?.baseline_device_used_mib)) {
        plot.append(make("small", text("baselineMissing")));
      }
      return;
    }
    if (view==="configs") {
      const controls=make("div");
      controls.className="bench-switch";
      for (const [key,title] of [["precision","quant"],["mode","outputMode"],["concurrency","parallel"]]) {
        const button=make("button",text(title));
        button.setAttribute("aria-pressed",compareAxis===key);
        button.onclick=()=>{compareAxis=key;plotKey="";render();};
        controls.append(button);
      }
      const metric=make("select");
      metric.setAttribute("aria-label",text("plotMetric"));
      choices(metric,[["generation_seconds",text("scoreTotal")],["first_pcm_seconds",text("scoreFirst")],["inverse_rtf",text("scoreSpeed")]],compareMetric);
      metric.onchange=()=>{compareMetric=metric.value;plotKey="";render();};
      controls.append(metric);plot.append(controls);
      const comparable=report.rows.filter(r=>["model","backend","precision","mode","concurrency"]
        .every(k=>k===compareAxis||r[k]===row[k]));
      const scale=Math.max(1,...comparable.map(r=>r.statistics?.[compareMetric]?.mean??0));
      for (const r of comparable) {
        const value=r.statistics?.[compareMetric]?.mean;
        const button=make("button");
        button.className="bench-song";
        const name=compareAxis==="mode"?text(r.mode):compareAxis==="concurrency"?"AR ×"+r.concurrency:r.precision;
        const count=r.summary?.succeeded;
        const partial=Number.isFinite(count)&&count<report.suite.samples.length?" · "+count+"/"+report.suite.samples.length:"";
        const track=make("span");track.className="bench-song-track";
        if(Number.isFinite(value)){
          const fill=make("i");fill.style.width=value/scale*100+"%";track.append(fill);
        }
        button.append(make("span",name+partial),track,make("strong",Number.isFinite(value)?
          value.toFixed(compareMetric==="inverse_rtf"?2:1)+(compareMetric==="inverse_rtf"?"×":" s"):text(r.status)));
        button.onclick=()=>{selected=r.index;manualConfig=true;view="songs";pinned=null;render();if(active)void refresh();};
        plot.append(button);
      }
      return;
    }
    if (!samples.length) { plot.append(make("p",text("noSamples"))); return; }
    if (live.length && view==="songs") {
      const current = live.find(s => s.live_stage);
      if (current) {
        const rate = make("p");
        rate.className = "bench-live-speed";
        rate.append(make("strong",number(current.live_stage.tok_s)),make("span","tok/s · "+stageName(current.live_stage.stage)+" · "+sampleTitle(current)));
        plot.append(rate);
      }
      if (Number.isFinite(mem?.latest?.device_used_mib)) {
        plot.append(make("p",text("memDevice")+" · "+(mem.latest.device_used_mib/1024).toFixed(2)+" GiB"));
      }
    }
    if (view==="songs") {
      const legend=make("p",text("scoreFirst"));
      legend.className="bench-legend";
      plot.append(legend);
      const scale=Math.max(1,...samples.map(s=>s.first_pcm_seconds??0));
      for (const s of samples) {
        const button=songBar(s,sampleTitle(s),scale,s.id===pinned || (active && s.id===detail.id),()=>selectSong(s.id));
        button.dataset.focus="song-"+s.id;
        plot.append(button);
      }
    }
    if (view==="ar") plot.append(rateBands(row.statistics, live));
    if (view==="songs" && detail && (active || pinned)) {
      const heading=make("h3",sampleTitle(detail)+" · "+t("trace.title"));
      const board=make("div");board.className="timeline";
      const summary=make("dl");summary.className="facts";
      const end=detail.generation_seconds??detail.elapsed??0;
      renderTimeline(board,summary,sampleTimeline(detail),detail.first_pcm_seconds??undefined,detail.status==="ok"||detail.status==="complete",end);
      plot.append(heading,summary,board);

    }
    if (focus) plot.querySelector('[data-focus="'+CSS.escape(focus)+'"]')?.focus({preventScroll:true});
  }

  async function history() {
    const saved = await get("/api/profile/history");
    savedReports = saved;
    byId("tab-report").hidden = !saved.length;
    for (const name of ["history", "baseline"]) {
      const select = byId(name);
      const prior = select.value;
      select.replaceChildren(new Option(text(name === "history" ? "latest" : "none"), ""));
      if (name === "history") select.add(new Option(text("referenceName"), "reference"));
      for (const item of saved) {
        const date = new Date(item.started_at * 1000).toLocaleString(language);
        select.add(new Option(date + " · " + (item.revision?.slice(0, 7) || item.version), item.id));
      }
      select.value = prior;
    }
  }

  async function refresh() {
    clearTimeout(timer);
    const version = ++generation;
    try {
      let next = await get(url(byId("history").value, true));
      if (next && next.status !== "running") next = await get(url(next.id));
      else if (next) {
        if (!manualConfig && Number.isInteger(next.progress?.index)) selected = next.progress.index;
        // Compact polls omit window data. Fetch the selected row's details only after
        // a new sample or a state transition, and retain them between progress ticks.
        const row = next.rows?.[selected];
        if (row?.sample_count && (cachedDetail?.id !== next.id || cachedDetail.row.index !== selected
            || cachedDetail.row.status !== row.status || cachedDetail.row.samples.length !== row.sample_count)) {
          const full = await get(url(next.id));
          if (version === generation) cachedDetail = {id:full.id, row:full.rows[selected]};
        }
      }
      if (version !== generation || !dialog.open) return;
      const ended = report?.status === "running" && next?.status !== "running";
      report = next;
      error("");
      render();
      if (ended) { await history(); await updateModels(); }
      if (next?.status === "running" && version === generation) timer = setTimeout(refresh, 750);
    } catch (e) {
      if (version !== generation) return;
      error(e.message);
      if (dialog.open && report?.status === "running") timer = setTimeout(refresh, 1800);
    }
  }

  const open = async (id = "") => {
    if (!dialog.open) dialog.showModal();
    byId("title").focus({preventScroll:true});
    error("");
    pane(Boolean(id));
    try {
      await history();
      byId("history").value = id;
      selected = 0; manualConfig = false; pinned = null; view = "songs"; plotKey = "";
      const latest = await get("/api/profile?compact=1");
      stopping = false;
      const active = latest?.status === "running";
      byId("tab-run").disabled = active;
      if (id || active) { pane(true); await refresh(); }
      else await form.load();
    } catch (e) { error(e.message); }
  };
  byId("open").onclick = () => open();
  const route = () => {
    const match = /^#profile(?:\/(reference|[0-9a-f]{32}))?$/.exec(location.hash);
    if (match) void open(match[1] || "");
  };
  window.addEventListener("hashchange", route);
  route();
  byId("close").onclick = () => dialog.close();
  dialog.addEventListener("close", () => {
    ++generation; clearTimeout(timer);
    if (location.hash.startsWith("#profile")) window.history.replaceState(null,"",location.pathname+location.search);
  });
  byId("history").onchange = () => { selected = 0; manualConfig = false; pinned = null; view = "songs"; plotKey = ""; void refresh(); };
  byId("baseline").onchange = refresh;
  byId("start").onclick = async () => {
    byId("start").disabled = true;
    try {
      await get("/api/profile", {selection:form.selection()});
      pane(true);
      byId("history").value = "";
      selected = 0; manualConfig = false; pinned = null; view = "songs"; plotKey = "";
      stopping = false;
      await refresh();
      await updateModels();
    } catch (e) { error(e.message); byId("start").disabled = false; }
  };
  byId("stop").onclick = async () => {
    stopping = true;
    render();
    try { await get("/api/profile/stop", {id:report.id}); }
    catch (e) { stopping = false; error(e.message); render(); }
  };
}
