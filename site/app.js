(async () => {
document.documentElement.classList.add("js");
const $ = (s) => document.querySelector(s);
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const reduced = matchMedia("(prefers-reduced-motion: reduce)").matches;

// ---------- data: fetched from the feed the agent exports (data/articles.json)
async function load() {
  try {
    const r = await fetch("data/articles.json", { cache: "no-cache" });
    if (r.ok) return await r.json();
  } catch (e) {}
  return window.SITE_DATA || { articles: [], categories: [], author: { handle: "", name: "" } };
}
const intro = startIntro();          // the countdown runs while the feed loads
const D = await load();

const CAT = Object.fromEntries(D.categories.map((c) => [c.id, c]));
const TZ = "Asia/Kolkata";
const fDate = new Intl.DateTimeFormat("en-IN", { timeZone: TZ, day: "numeric", month: "long", year: "numeric" });
const fShort = new Intl.DateTimeFormat("en-IN", { timeZone: TZ, day: "numeric", month: "short", year: "numeric" });
const fTime = new Intl.DateTimeFormat("en-IN", { timeZone: TZ, hour: "2-digit", minute: "2-digit", hour12: false });
const fDay = new Intl.DateTimeFormat("en-GB", { timeZone: TZ, day: "2-digit" });
const fMon = new Intl.DateTimeFormat("en-GB", { timeZone: TZ, month: "short", year: "numeric" });
const KIND = { thread: "Thread", tweet: "Post", reply: "Reply" };
const handle = D.author.handle || "Speaks_Div";
const name = D.author.name || "Divyansh";
const label = (t) => CAT[t]?.label || t;
const COLOR = { imax: "#4d7cff", plf: "#a35cff", picture: "#ffc832", sound: "#ff4f3f", framing: "#2ec4e6",
  release: "#ff8a1f", theatres: "#ff6fb5", home: "#8bd346", reports: "#17c3a5" };
const LIGHT = new Set(["picture", "framing", "release", "home", "reports"]);   // bright colours take dark text
const tint = (a) => COLOR[a.tags[0]] || "#ffc832";

const A = D.articles.map((a) => ({
  ...a, t: new Date(a.date).getTime(),
  photo: a.sections.flatMap((s) => s.media).map((m) => (m.kind === "photo" ? m.src : m.poster)).find(Boolean) || "",
  hay: [a.title, a.dek, ...a.tags.map(label), ...a.sections.map((s) => s.heading + " " + s.original),
        ...(a.replies || []).map((r) => r.body)].join(" ").toLowerCase(),
}));
const byId = Object.fromEntries(A.map((a) => [a.id, a]));
const newest = [...A].sort((x, y) => y.t - x.t);
const billing = (a) => [fDate.format(new Date(a.t)), a.kind === "thread" ? `Thread · ${a.tweet_count} posts` : KIND[a.kind], `${a.read_min} min read`]
  .map((x) => `<span>${esc(x)}</span>`).join("");

// ---------- text → html (escape first, then light markup)
const linkify = (s) => s.replace(/https?:\/\/[^\s<]+[^\s<.,;:!?)"']/g, (u) => `<a href="${u}" target="_blank" rel="noopener">${u.replace(/^https?:\/\/(www\.)?/, "").slice(0, 42)}</a>`);
// **bold**, *italics* and __underline__ from the editor, applied only outside links.
const marks = (t) => t
  .replace(/\*\*(?=\S)(.+?)(?<=\S)\*\*/g, "<strong>$1</strong>")
  .replace(/__(?=\S)(.+?)(?<=\S)__/g, "<u>$1</u>")
  .replace(/(^|[^\w*])\*(?=\S)([^*\n]+?)(?<=\S)\*(?![\w*])/g, "$1<em>$2</em>");
const inline = (s) => linkify(s).split(/(<a [^>]*>.*?<\/a>)/g).map((part, i) => (i % 2 ? part : marks(part))).join("");
function render(text) {
  return esc(text).split(/\n{2,}/).map((b) => {
    const lines = b.split("\n");
    if (lines.length > 1 && lines.every((l) => /^\s*(?:[-•]|&gt;|\d+[.)])\s+/.test(l))) {
      const ordered = lines.every((l) => /^\s*\d+[.)]\s+/.test(l));
      const items = lines.map((l) => `<li>${inline(l.replace(/^\s*(?:[-•]|&gt;|\d+[.)])\s+/, ""))}</li>`).join("");
      return ordered ? `<ol>${items}</ol>` : `<ul>${items}</ul>`;
    }
    if (/^&gt;\s/.test(b)) return `<p class="point">${inline(b.replace(/^&gt;\s*/, "")).replace(/\n/g, "<br>")}</p>`;
    return `<p>${inline(b).replace(/\n/g, "<br>")}</p>`;
  }).join("");
}
function media(m, when) {
  if (m.kind === "photo")
    return `<figure class="shot rv"><img src="${esc(m.src)}" alt="${esc(m.alt || "Photo posted with this tweet")}" loading="lazy"><figcaption>Posted with this tweet${when ? " · " + esc(when) : ""}</figcaption></figure>`;
  if (m.src && !m.href)
    return `<figure class="shot rv"><video src="${esc(m.src)}" controls preload="metadata"></video></figure>`;
  return `<figure class="shot rv"><a class="vid" href="${esc(m.href || "#")}" target="_blank" rel="noopener" aria-label="Watch the video on X">
    ${m.poster ? `<img src="${esc(m.poster)}" alt="${esc(m.alt || "Video frame")}" loading="lazy">` : ""}</a><figcaption>Video · watch on X</figcaption></figure>`;
}

// ---------- intro: film-leader countdown, then the frame opens
function startIntro() {
  const L = $("#leader");
  let seen = false;
  try { seen = sessionStorage.getItem("leader") === "1"; } catch (e) {}
  if (reduced || seen || location.hash.startsWith("#a-")) { L.classList.add("gone"); return Promise.resolve(); }
  document.body.classList.add("intro");
  return new Promise((done) => {
    const n = $("#leader-n");
    let i = 3, over = false, tick = 0;
    const finish = () => {
      if (over) return; over = true; clearInterval(tick);
      try { sessionStorage.setItem("leader", "1"); } catch (e) {}
      L.classList.add("open");
      document.body.classList.remove("intro");
      setTimeout(() => L.classList.add("gone"), 1400);
      done();
    };
    tick = setInterval(() => {
      i -= 1;
      if (i <= 0) return finish();
      n.classList.add("flip");
      setTimeout(() => { n.textContent = i; n.classList.remove("flip"); }, 130);
    }, 900);
    $("#skip").addEventListener("click", finish);
    addEventListener("keydown", (e) => { if (e.key === "Escape" || e.key === "Enter") finish(); }, { once: true });
  });
}

// ---------- reveals (content is never left hidden: a fallback shows what is on screen)
const io = "IntersectionObserver" in window ? new IntersectionObserver((es) => {
  for (const e of es) if (e.isIntersecting) { e.target.classList.add("in"); io.unobserve(e.target); }
}, { rootMargin: "0px 0px -8% 0px" }) : null;
function watch(root = document) {
  root.querySelectorAll(".rv:not(.in)").forEach((el) => (io && !reduced ? io.observe(el) : el.classList.add("in")));
}
setInterval(() => document.querySelectorAll(".rv:not(.in)").forEach((el) => {
  if (el.getBoundingClientRect().top < innerHeight) el.classList.add("in");
}), 1500);

// ---------- home
const words = (s) => esc(s).split(/\s+/).map((w, i) => `<span class="w"><span style="transition-delay:${0.1 + i * 0.06}s">${w}</span></span>`).join(" ");
function hero() {
  const longest = [...A].filter((x) => x.kind === "thread").sort((x, y) => y.tweet_count - x.tweet_count || y.t - x.t);
  const a = longest.find((x) => x.photo) || longest[0] || newest[0];
  const H = $("#hero");
  ["#h-dek", "#h-bill", ".hero .ctas"].forEach((s, i) => { const el = $(s); el.classList.add("fade"); el.style.transitionDelay = `${0.45 + i * 0.12}s`; });
  intro.then(() => requestAnimationFrame(() => H.classList.add("settled")));
  if (!a) { $("#h-title").innerHTML = words("No posts yet"); return; }
  $("#h-title").innerHTML = words(a.title);
  $("#h-dek").textContent = a.dek;
  $("#h-bill").innerHTML = billing(a);
  $("#h-read").href = `#a-${a.id}`;
  $("#h-read").textContent = a.kind === "thread" ? "Read the thread" : "Read the post";
  $("#h-x").href = a.url;
  const img = $("#hero-img");
  if (a.photo) img.innerHTML = `<img src="${esc(a.photo)}" alt="">`;
  else { img.classList.add("nophoto"); img.dataset.word = (a.tags[0] ? label(a.tags[0]) : "Cinema").toUpperCase(); }
}
function marquee() {
  const bits = [...new Set([...D.categories.filter((c) => A.some((a) => a.tags.includes(c.id))).map((c) => c.label),
    ...newest.filter((a) => a.kind === "thread").slice(0, 6).map((a) => a.title)])];
  const one = bits.map((b) => `<span>${esc(b)}</span>`).join("");
  $("#track").innerHTML = one + one;
}
function lobby() {
  const cats = D.categories.map((c) => ({ ...c, list: newest.filter((a) => a.tags.includes(c.id)) })).filter((c) => c.list.length)
    .sort((x, y) => y.list.length - x.list.length);
  const used = new Set();
  $("#posters").innerHTML = cats.map((c, i) => {
    const pic = c.list.find((a) => a.photo && !used.has(a.photo)) || c.list.find((a) => a.photo);
    if (pic) used.add(pic.photo);
    return `<a class="poster rv d${i % 4}${pic ? "" : " bare"}${LIGHT.has(c.id) ? " light" : ""}" style="--c:${COLOR[c.id] || "#ff4f3f"};--tilt:${i % 2 ? 1.5 : -1.5}deg" href="#c-${c.id}">
      ${pic ? `<img src="${esc(pic.photo)}" alt="" loading="lazy" draggable="false">` : ""}
      <span class="no">No. ${String(i + 1).padStart(2, "0")}</span><span class="ct">${c.list.length} posts</span>
      <span class="bd"><h3>${esc(c.label)}</h3><p>${esc(c.blurb)}</p><span class="go">Browse <span>→</span></span></span>
    </a>`;
  }).join("");
  const P = $("#posters");
  const step = () => (P.querySelector(".poster")?.getBoundingClientRect().width || 300) + 20;
  $("#prev").onclick = () => P.scrollBy({ left: -step() * 2, behavior: "smooth" });
  $("#next").onclick = () => P.scrollBy({ left: step() * 2, behavior: "smooth" });
  // drag to scroll with the mouse
  let down = false, sx = 0, sl = 0, moved = false;
  P.addEventListener("pointerdown", (e) => { if (e.pointerType !== "mouse") return; down = true; moved = false; sx = e.clientX; sl = P.scrollLeft; });
  addEventListener("pointermove", (e) => { if (!down) return; const dx = e.clientX - sx; if (Math.abs(dx) > 5) { moved = true; P.classList.add("drag"); } P.scrollLeft = sl - dx; });
  addEventListener("pointerup", () => { if (!down) return; down = false; P.classList.remove("drag"); });
  P.addEventListener("click", (e) => { if (moved) { e.preventDefault(); e.stopPropagation(); moved = false; } }, true);

  $("#fcols").innerHTML = `
    <div><h4>Formats</h4>${cats.slice(0, 6).map((c) => `<a href="#c-${c.id}">${esc(c.label)}</a>`).join("")}</div>
    <div><h4>Read</h4><button data-kind="thread">Threads</button><button data-kind="tweet">Posts</button><a href="#programme">Everything</a></div>
    <div><h4>Follow</h4><a href="https://x.com/${esc(handle)}" target="_blank" rel="noopener">@${esc(handle)} on X</a></div>`;
}
const card = (a, i) => `<a class="card rv d${i % 3}" style="--c:${tint(a)}" href="#a-${a.id}">
  ${a.photo ? `<img src="${esc(a.photo)}" alt="" loading="lazy">` : ""}
  <p class="meta">${esc(a.tags.slice(0, 2).map(label).join(" · "))}</p>
  <h3>${esc(a.title)}</h3>${a.dek ? `<p>${esc(a.dek)}</p>` : ""}
  <span class="when">${esc(fShort.format(new Date(a.t)))} · ${a.kind === "thread" ? `${a.tweet_count} posts` : KIND[a.kind]}</span></a>`;
function threads() {
  const big = [...A].filter((a) => a.kind === "thread").sort((x, y) => (y.tweet_count + y.likes / 50) - (x.tweet_count + x.likes / 50)).slice(0, 5);
  if (!big.length) { $("#threads").hidden = true; return; }
  $("#bento").innerHTML = big.map(card).join("");
}
function quote() {
  const cands = [...A].filter((a) => a.kind !== "reply").sort((x, y) => y.likes - x.likes);
  for (const a of cands) {
    const s = a.sections.find((s) => s.original.trim().length > 60 && !/🧵\s*$/.test(s.original.trim()) && !/https?:/.test(s.original));
    if (!s) continue;
    const text = s.original.replace(/\s+/g, " ").trim();
    let cut = text;
    if (text.length > 200) {
      const m = text.slice(0, 200).match(/^.*[.!?](?=\s)/);
      if (!m || m[0].length < 70) continue;
      cut = m[0];
    }
    $("#q-text").textContent = cut;
    $("#q-by").textContent = `${name}, ${fDate.format(new Date(s.date))}`;
    $("#q-link").href = `#a-${a.id}`;
    $("#quote blockquote").classList.add("rv");
    $("#quote").hidden = false;
    return;
  }
}

// ---------- programme
const state = { q: "", cat: "all", kind: "all", sort: "new", limit: 20 };
function filtered() {
  const ws = state.q.toLowerCase().split(/\s+/).filter(Boolean);
  let list = A.filter((a) => (state.cat === "all" || a.tags.includes(state.cat)) && (state.kind === "all" || a.kind === state.kind));
  if (ws.length) {
    list = list.map((a) => {
      let s = 0;
      for (const w of ws) { if (!a.hay.includes(w)) return null; s += a.title.toLowerCase().includes(w) ? 3 : 1; }
      return [a, s];
    }).filter(Boolean).sort((x, y) => y[1] - x[1] || y[0].t - x[0].t).map((x) => x[0]);
    if (state.sort === "old") list.sort((x, y) => x.t - y.t);
  } else list.sort((x, y) => (state.sort === "new" ? y.t - x.t : x.t - y.t));
  return list;
}
const row = (a, i) => {
  const d = new Date(a.t);
  return `<li style="animation-delay:${Math.min(i % 20, 10) * 40}ms"><a class="row" style="--c:${tint(a)}" href="#a-${a.id}">
    <span class="date"><b>${esc(fDay.format(d))}</b><span>${esc(fMon.format(d))}</span></span>
    <span class="txt"><h3>${esc(a.title)}</h3>${a.dek ? `<p>${esc(a.dek)}</p>` : ""}
      <span class="meta">${[...a.tags.slice(0, 2).map(label), a.kind === "thread" ? `🧵 ${a.tweet_count} posts` : KIND[a.kind], `${a.read_min} min`].map((x) => `<i>${esc(x)}</i>`).join("")}</span></span>
    <span class="th${a.photo ? "" : " none"}">${a.photo ? `<img src="${esc(a.photo)}" alt="" loading="lazy">` : ""}</span>
  </a></li>`;
};
function drawList() {
  const list = filtered();
  const where = state.cat === "all" ? "" : ` in ${label(state.cat)}`;
  $("#count").textContent = state.q ? `${list.length} result${list.length === 1 ? "" : "s"} for “${state.q}”${where}` : `${list.length} post${list.length === 1 ? "" : "s"}${where}`;
  $("#list").innerHTML = list.length ? list.slice(0, state.limit).map(row).join("") : `<li class="empty"><p>Nothing on this screen. Try another word.</p></li>`;
  $("#more").hidden = list.length <= state.limit;
}
function drawChips() {
  const n = Object.fromEntries(D.categories.map((c) => [c.id, A.filter((a) => a.tags.includes(c.id)).length]));
  const chips = [{ id: "all", label: "All formats", n: A.length }, ...D.categories.filter((c) => n[c.id]).map((c) => ({ id: c.id, label: c.label, n: n[c.id] }))];
  $("#chips").innerHTML = chips.map((c) => `<button class="chip" data-c="${c.id}" style="--c:${COLOR[c.id] || "#ffc832"}" aria-pressed="${state.cat === c.id}">${esc(c.label)}<span>${c.n}</span></button>`).join("");
}
function setKind(k) { state.kind = k; state.limit = 20; for (const b of $("#kinds").children) b.setAttribute("aria-pressed", b.dataset.k === k); drawList(); }
function setCat(c) { state.cat = c; state.limit = 20; drawChips(); drawList(); }

// ---------- reader
function openArticle(id) {
  const a = byId[id];
  if (!a) { location.hash = ""; return; }
  $("#home").hidden = true; $("#reader").hidden = false;
  $("#r-kicker").textContent = a.tags.slice(0, 3).map(label).join(" · ");
  $("#r-title").textContent = a.title;
  $("#r-dek").textContent = a.dek;
  $("#r-dek").hidden = !a.dek;
  const d = new Date(a.t);
  $("#r-bill").innerHTML = [`${name} · @${handle}`, `${fDate.format(d)}, ${fTime.format(d)} IST`,
    a.kind === "thread" ? `Thread · ${a.tweet_count} posts` : KIND[a.kind], `${a.read_min} min read`].map((x) => `<span>${esc(x)}</span>`).join("");
  $("#r-x").href = a.url;
  const R = $("#r-img");
  R.innerHTML = a.photo ? `<img src="${esc(a.photo)}" alt="">` : "";
  R.className = "r-img" + (a.photo ? "" : " hero-img nophoto");
  R.dataset.word = a.photo ? "" : (a.tags[0] ? label(a.tags[0]) : "Cinema").toUpperCase();
  $("#r-body").style.setProperty("--c", tint(a));
  $("#r-body").innerHTML = a.sections.map((s, i) => {
    const sd = new Date(s.date);
    // A thread reads as one article: no per-tweet numbers or times between the parts.
    const reel = "";
    return `<section class="post rv${i === 0 ? " lede" : ""}">${reel}
      ${s.heading ? `<h2>${esc(s.heading)}</h2>` : ""}
      ${s.body.trim() ? render(s.body) : ""}
      ${s.quote_url ? `<a class="qlink" href="${esc(s.quote_url)}" target="_blank" rel="noopener">View the quoted post on X →</a>` : ""}
    </section>${s.media.map((m) => media(m, fShort.format(sd))).join("")}`;
  }).join("") + ((a.replies || []).length ? `<section class="replies rv">
    <button class="r-toggle" type="button" aria-expanded="false" aria-controls="r-list">
      <span class="r-label">Show his replies to others</span><span class="r-n">${a.replies.length}</span></button>
    <div class="r-list" id="r-list" hidden><p class="r-note">Replies he posted to other people inside this thread.</p>${a.replies.map((r) => `
    <div class="reply"><p class="r-to">To @${esc(r.replying_to)} · <a href="${esc(r.url)}" target="_blank" rel="noopener">${esc(fShort.format(new Date(r.date)))}</a></p>
    ${render(r.body)}${r.media.map((m) => media(m)).join("")}</div>`).join("")}</div></section>` : "");
  const more = newest.filter((x) => x.id !== a.id && x.tags.some((t) => a.tags.slice(0, 2).includes(t))).slice(0, 3);
  const fill = newest.filter((x) => x.id !== a.id && !more.includes(x)).slice(0, 3 - more.length);
  $("#r-next").innerHTML = more.concat(fill).map(card).join("");
  document.title = `${a.title} · Speaks_Div`;
  jump(0);
  watch($("#reader"));
}

// ---------- smooth wheel scrolling (desktop mouse only; keyboard, touch and scrollbar stay native)
let target = scrollY, cur = scrollY, raf = 0;
const maxY = () => document.documentElement.scrollHeight - innerHeight;
function frame() {
  cur += (target - cur) * 0.11;
  if (Math.abs(target - cur) < 0.5) { cur = target; raf = 0; }
  else raf = requestAnimationFrame(frame);
  scrollTo(0, cur);
}
function jump(y) { cancelAnimationFrame(raf); raf = 0; target = cur = y; scrollTo(0, y); }
function glideTo(y) {
  y = Math.max(0, Math.min(maxY(), y));
  if (reduced) return jump(y);
  if (!raf) cur = scrollY;
  target = y; if (!raf) raf = requestAnimationFrame(frame);
}
const glide = (el) => glideTo(el.getBoundingClientRect().top + scrollY - 60);
if (!reduced && matchMedia("(pointer: fine)").matches) {
  addEventListener("wheel", (e) => {
    if (e.ctrlKey || document.body.classList.contains("intro") || e.target.closest(".posters, .scroll, select")) return;
    if (Math.abs(e.deltaX) > Math.abs(e.deltaY)) return;
    e.preventDefault();
    glideTo((raf ? target : scrollY) + e.deltaY * (e.deltaMode === 1 ? 40 : 1));
  }, { passive: false });
}
addEventListener("scroll", () => { if (!raf) target = cur = scrollY; }, { passive: true });
document.addEventListener("click", (e) => {
  const l = e.target.closest('a[href^="#"]');
  const id = l && l.getAttribute("href").slice(1);
  const el = id && !/^(a|c)-/.test(id) && document.getElementById(id);
  if (el && $("#reader").hidden) { e.preventDefault(); history.pushState(null, "", "#" + id); glide(el); }
});

// ---------- routing (#a-<id> opens a post, #c-<format> filters the list)
let lastHome = 0;
function route() {
  const h = location.hash;
  const m = h.match(/^#a-(\d+)$/);
  if (m) { if ($("#reader").hidden) lastHome = scrollY; return openArticle(m[1]); }
  const wasReader = !$("#reader").hidden;
  $("#reader").hidden = true; $("#home").hidden = false;
  document.title = "Speaks_Div cinema tech";
  const c = h.match(/^#c-(\w+)$/);
  const sec = ["#programme", "#screens", "#threads"].includes(h) && document.getElementById(h.slice(1));
  if (c && CAT[c[1]]) { setCat(c[1]); requestAnimationFrame(() => (wasReader ? jump($("#programme").offsetTop - 60) : glide($("#programme")))); }
  else if (sec) requestAnimationFrame(() => (wasReader ? jump(sec.offsetTop - 60) : glide(sec)));
  else if (wasReader) jump(lastHome);
}
const go = () => {
  if (!document.startViewTransition || reduced) return route();
  const t = document.startViewTransition(route);
  t.ready.catch(() => {}); t.finished.catch(() => {});
};

// ---------- events
$("#q").addEventListener("input", (e) => { state.q = e.target.value.trim(); state.limit = 20; drawList(); });
$("#sort").addEventListener("change", (e) => { state.sort = e.target.value; drawList(); });
$("#chips").addEventListener("click", (e) => { const b = e.target.closest("button"); if (b) setCat(b.dataset.c); });
$("#kinds").addEventListener("click", (e) => { const b = e.target.closest("button"); if (b) setKind(b.dataset.k); });
$("#more").addEventListener("click", () => { state.limit += 20; drawList(); });
$("#r-body").addEventListener("click", (e) => {
  const t = e.target.closest(".r-toggle"); if (!t) return;
  const open = t.getAttribute("aria-expanded") !== "true";
  t.setAttribute("aria-expanded", open);
  t.querySelector(".r-label").textContent = open ? "Hide his replies to others" : "Show his replies to others";
  const list = $("#r-list"); list.hidden = !open;
  if (open) list.querySelectorAll(".rv").forEach((el) => el.classList.add("in"));
});
document.addEventListener("click", (e) => {
  const k = e.target.closest("[data-kind]");
  if (k) { setKind(k.dataset.kind); if (location.hash !== "#programme") location.hash = "#programme"; else glide($("#programme")); }
});
const toSearch = () => {
  if (!$("#reader").hidden) location.hash = "#programme";
  setTimeout(() => { glide($("#programme")); $("#q").focus({ preventScroll: true }); }, 80);
};
$("#find").addEventListener("click", toSearch);
addEventListener("keydown", (e) => { if (e.key === "/" && document.activeElement !== $("#q")) { e.preventDefault(); toSearch(); } });
addEventListener("hashchange", go);
const bar = $("#progress"), topbar = $("#top");
addEventListener("scroll", () => {
  topbar.classList.toggle("solid", scrollY > 40);
  if ($("#reader").hidden) { bar.style.transform = "scaleX(0)"; return; }
  bar.style.transform = `scaleX(${maxY() > 0 ? Math.min(1, scrollY / maxY()) : 0})`;
}, { passive: true });

// ---------- boot
$("#xlink").href = `https://x.com/${handle}`;
$("#fine").textContent = `Every post here was written by ${name} (@${handle}) and appears word for word, with the photos he posted. Dates are when each post first went up on X, in Indian time.${D.generated ? ` Updated ${fDate.format(new Date(D.generated))}.` : ""}`;
hero(); marquee(); lobby(); threads(); quote(); drawChips(); drawList(); route();
["#screens .head", "#threads .head", "#programme .head", "#programme .controls", ".next .head", ".credits"].forEach((s) => document.querySelectorAll(s).forEach((el) => el.classList.add("rv")));
watch();
})();
