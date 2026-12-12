// Prompt library: the built-in examples and the user's saved prompts, in one window.
//
// The dice in Create draws a random prompt from what the window's filters select (source,
// language, style family, search), so a filter set once keeps the dice on, say, Japanese
// rock. "Use" fills Create's description and lyrics. Saved prompts live on the service
// (/api/prompts) so the page, the command line and agents share them.
import {language as uiLanguage, t} from "/i18n.js";

const $ = (id) => document.getElementById(id);
const FILTERS = "prompt-filters";
let examples = [], mine = [];
let filters = {source:"examples", language:"", family:"", query:""};
let previous = null;

// Benchmark song labels use the same genre metadata as the prompt library.
export function exampleFamily(id) {
  return examples.find(example=>example.id===id)?.family || "";
}

function stored() { try { return JSON.parse(localStorage.getItem(FILTERS)||"null"); } catch { return null; } }
function remember() { try { localStorage.setItem(FILTERS,JSON.stringify(filters)); } catch { /* storage may be off */ } }

// A language code as a name in the page's language ("Japanese"), instrumental as a word.
function languageName(code) {
  if(!code) return "";
  if(code==="instrumental") return t("prompts.instrumental");
  try { return new Intl.DisplayNames([uiLanguage],{type:"language"}).of(code)||code; } catch { return code; }
}

function pool() {
  const rows = filters.source==="mine" ? mine : examples;
  const query = filters.query.trim().toLowerCase();
  return rows.filter((row)=>(!filters.language||row.language===filters.language)
    && (!filters.family||row.family===filters.family||row.style===filters.family)
    && (!query||[row.name,row.caption,row.lyrics,row.style,row.family].some((v)=>String(v||"").toLowerCase().includes(query))));
}

function fill(row) {
  const form=$("form");
  form.elements.caption.value=row.caption;
  form.elements.lyrics.value=row.lyrics||"";
  previous=row.id;
  $("random").title=[row.name||row.id, row.style, languageName(row.language)].filter(Boolean).join(" · ");
}

export function randomPrompt() {
  let rows=pool();
  if(!rows.length) rows=examples;           // nothing matches: fall back to every example
  if(!rows.length) return;
  const choices=rows.length>1?rows.filter((row)=>row.id!==previous):rows;
  fill(choices[Math.floor(Math.random()*choices.length)]);
}

// Language and style options of the current source, most common first.
function options(select, key, label, name=(v)=>v) {
  const rows = filters.source==="mine" ? mine : examples;
  const counts=new Map();
  for(const row of rows) if(row[key]) counts.set(row[key],(counts.get(row[key])||0)+1);
  const current=filters[key];
  select.replaceChildren(new Option(t(label),""),
    ...[...counts].sort((a,b)=>b[1]-a[1]||String(a[0]).localeCompare(b[0]))
      .map(([value,count])=>new Option(`${name(value)}  ${count}`,value)));
  select.value=counts.has(current)?current:"";
  filters[key]=select.value;
}

function tag(text) { const span=document.createElement("span"); span.className="tag"; span.textContent=text; return span; }

function card(row) {
  const item=document.createElement("li");
  item.className="prompt";
  const open=document.createElement("button");
  open.type="button"; open.className="prompt-open"; open.setAttribute("aria-expanded","false");
  const tags=document.createElement("span"); tags.className="prompt-tags";
  if(row.style||row.family) tags.append(tag(row.style||row.family));
  if(row.language) tags.append(tag(languageName(row.language)));
  const text=document.createElement("span"); text.className="prompt-caption"; text.textContent=row.caption;
  // A saved prompt's own name, when it says more than the description's first words.
  const named=filters.source==="mine"&&row.name&&!row.caption.startsWith(row.name);
  if(named) { const name=document.createElement("strong"); name.className="prompt-name"; name.textContent=row.name; open.append(tags,name,text); }
  else open.append(tags,text);
  const use=document.createElement("button");
  use.type="button"; use.className="prompt-use"; use.textContent=t("prompts.use");
  use.onclick=()=>{ fill(row); $("prompt-library").close(); };
  const detail=document.createElement("div"); detail.className="prompt-detail"; detail.hidden=true;
  const lyrics=document.createElement("pre"); lyrics.textContent=row.lyrics||t("prompts.no_lyrics");
  detail.append(lyrics);
  if(filters.source==="mine") detail.append(editor(row));
  open.onclick=()=>{
    const shown=detail.hidden;
    detail.hidden=!shown; open.setAttribute("aria-expanded",String(shown)); item.classList.toggle("open",shown);
  };
  const actions=document.createElement("div"); actions.className="prompt-actions";
  actions.append(use);
  if(filters.source==="mine") {
    const remove=document.createElement("button");
    remove.type="button"; remove.className="quiet glyph"; remove.title=t("prompts.delete"); remove.setAttribute("aria-label",t("prompts.delete"));
    remove.innerHTML='<svg viewBox="0 0 16 16" aria-hidden="true"><path d="M3 4.5h10M6.5 4.5V3h3v1.5M4.5 4.5l.7 8.5h5.6l.7-8.5"/></svg>';
    remove.onclick=async()=>{ if(confirm(t("prompts.delete_confirm",{name:row.name}))) await change({action:"delete",id:row.id}); };
    actions.append(remove);
  }
  item.append(open,actions,detail);
  return item;
}

// A saved prompt's name and tags, editable in place; delete asks first.
function editor(row) {
  const box=document.createElement("div"); box.className="prompt-edit";
  const fields={};
  for(const [key,label] of [["name","prompts.name"],["language","prompts.language_code"],["style","prompts.style"]]) {
    const field=document.createElement("label");
    const span=document.createElement("span"); span.textContent=t(label);
    const input=document.createElement("input"); input.value=row[key]||"";
    field.append(span,input); box.append(field); fields[key]=input;
  }
  const save=document.createElement("button"); save.type="button"; save.textContent=t("prompts.save_changes");
  save.onclick=async()=>{
    await change({action:"update",id:row.id,...Object.fromEntries(Object.entries(fields).map(([k,v])=>[k,v.value]))});
  };
  const actions=document.createElement("div"); actions.className="prompt-edit-actions"; actions.append(save);
  box.append(actions);
  return box;
}

function render() {
  options($("prompt-language"),"language","prompts.all_languages",languageName);
  options($("prompt-family"),"family","prompts.all_styles");
  for(const button of document.querySelectorAll("#prompt-source button"))
    button.setAttribute("aria-pressed",String(button.dataset.source===filters.source));
  const rows=pool();
  $("prompt-list").replaceChildren(...rows.map(card));
  $("prompt-count").textContent=t("prompts.count",{n:rows.length});
  $("prompt-empty").hidden=rows.length>0;
  $("prompt-empty").textContent=t(filters.source==="mine"?"prompts.empty_mine":"prompts.empty");
  remember();
}

async function load() {
  try { mine=(await (await fetch("/api/prompts")).json()).prompts||[]; } catch { mine=[]; }
}

async function change(data) {
  const response=await fetch("/api/prompts",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(data)});
  const reply=await response.json();
  if(!response.ok) throw new Error(reply.error||response.status);
  await load();
  render();
  return reply;
}

// Mark an icon button as done for a moment (its name says what happened).
function done(button,key) {
  const title=button.title;
  button.classList.add("done"); button.title=t(key);
  setTimeout(()=>{ button.classList.remove("done"); button.title=title; },1500);
}

export async function savePrompt(values, button) {
  if(!String(values.caption||"").trim()) return;
  await change({action:"save",...values});
  done(button,"prompts.saved");
}

export function setupPrompts() {
  filters={...filters,...(stored()||{})};
  fetch("/examples.json").then((reply)=>reply.json()).then((rows)=>{ examples=rows; }).catch(()=>{});
  load();
  $("random").onclick=randomPrompt;
  $("prompt-random").onclick=()=>{ randomPrompt(); $("prompt-library").close(); };
  $("prompts-open").onclick=async()=>{
    await load();
    $("prompt-query").value=filters.query;
    render();
    $("prompt-library").showModal();
  };
  $("prompt-close").onclick=()=>$("prompt-library").close();
  $("prompt-library").addEventListener("click",(event)=>{ if(event.target===$("prompt-library")) $("prompt-library").close(); });
  for(const button of document.querySelectorAll("#prompt-source button"))
    button.onclick=()=>{ filters.source=button.dataset.source; filters.language=filters.family=""; render(); };
  $("prompt-language").onchange=(event)=>{ filters.language=event.target.value; render(); };
  $("prompt-family").onchange=(event)=>{ filters.family=event.target.value; render(); };
  $("prompt-query").oninput=(event)=>{ filters.query=event.target.value; render(); };
  $("prompt-save").onclick=()=>savePrompt({caption:$("form").elements.caption.value,lyrics:$("form").elements.lyrics.value},$("prompt-save"));
}
