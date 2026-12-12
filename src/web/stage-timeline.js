import {t} from "/i18n.js";

const LANES = ["lm","dit","decoder"];

export function renderTimeline(board, summary, timeline, firstAudio, complete, elapsed = 0) {
  board.dataset.empty=t("trace.empty");
  const previousFocus = board.contains(document.activeElement) && document.activeElement.dataset.focus;
  board.replaceChildren();
  summary.replaceChildren();
  if(!timeline.length && !Number.isFinite(firstAudio)) return;
  const total=Math.max(...timeline.map((item)=>item.end),firstAudio||0, elapsed, 0.001);
  const fact=(name,seconds)=>{
    const row=document.createElement("div"), dt=document.createElement("dt"), dd=document.createElement("dd");
    dt.textContent=name;
    dd.textContent=`${seconds.toFixed(1)} s`;
    row.append(dt,dd);
    summary.append(row);
  };
  if(firstAudio!==undefined) fact(t("trace.first_audio"),firstAudio);
  if(complete) fact(t("trace.total"),total);
  const legend = document.createElement("div");
  legend.className = "stage-key";
  for (const [stage, title] of [["plan", t("sampling.plan")], ["abc", "ABC"], ["music", t("sampling.music")]]) {
    if (!timeline.some(item => item.stage === stage)) continue;
    const label = document.createElement("span");
    label.dataset.stage = stage;
    label.textContent = title;
    legend.append(label);
  }
  if (legend.childElementCount) board.append(legend);
  for(const lane of LANES) {
    const items=timeline.filter((item)=>item.lane===lane);
    const row=document.createElement("div"), name=document.createElement("span"), track=document.createElement("div"), sum=document.createElement("span");
    row.className="lane";
    row.dataset.lane=lane;
    name.className="lane-name";
    name.textContent=t("trace.lane."+lane);
    track.className="lane-track";
    for(const item of items) {
      const bar=document.createElement("button");
      bar.type = "button";
      if (item.stage) bar.dataset.stage = item.stage;
      bar.className="bar";
      bar.style.left=`${100*item.start/total}%`;
      bar.style.width=`${100*(item.end-item.start)/total}%`;
      const caption = item.label + " · " + item.seconds.toFixed(3) + " s";
      bar.dataset.focus = lane + "-" + (item.stage || "") + "-" + item.start;
      bar.setAttribute("aria-label", name.textContent + " · " + caption);
      bar.onpointerenter = bar.onfocus = bar.onclick = () => showTip(board, bar, caption);
      bar.onpointerleave = () => { if (document.activeElement !== bar) hideTip(board); };
      bar.onblur = () => hideTip(board);
      track.append(bar);
    }
    if(firstAudio!==undefined) {
      const tick=document.createElement("span");
      tick.className="tick";
      tick.style.left=`${100*firstAudio/total}%`;
      tick.onpointerenter=()=>showTip(board,tick,`${t("trace.first_audio")}: ${firstAudio.toFixed(2)} s`);
      tick.onpointerleave=()=>hideTip(board);
      track.append(tick);
    }
    sum.className="lane-total";
    sum.textContent=`${items.reduce((value,item)=>value+item.seconds,0).toFixed(1)} s`;
    row.append(name,track,sum);
    board.append(row);
  }
  const axis=document.createElement("div"), scale=document.createElement("span");
  axis.className="axis";
  scale.className="axis-scale";
  for(const mark of [0,total/2,total]) {
    const label=document.createElement("span");
    label.textContent=`${mark.toFixed(0)} s`;
    scale.append(label);
  }
  axis.append(document.createElement("span"),scale,document.createElement("span"));
  board.append(axis);
  if (previousFocus) board.querySelector('[data-focus="' + CSS.escape(previousFocus) + '"]')?.focus({preventScroll:true});
}
// The exact figures of the bar under the pointer, shown at once (a title tooltip appears late).
function showTip(container, target, text) {
  hideTip(container);
  const tip=document.createElement("span"), board=container.getBoundingClientRect(), box=target.getBoundingClientRect();
  tip.className="tip";
  tip.textContent=text;
  container.append(tip);
  const half=tip.getBoundingClientRect().width/2;
  const centre=Math.min(board.width-half,Math.max(half,box.left+box.width/2-board.left));
  tip.style.left=`${centre}px`;
  tip.style.top=`${box.top-board.top-6}px`;
}
function hideTip(container) { container.querySelector(".tip")?.remove(); }
