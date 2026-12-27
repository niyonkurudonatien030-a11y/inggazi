// Small helpers. Every page also works without this file.
document.addEventListener("click", (e) => {
  const t = e.target.closest("[data-do]");
  if (!t) return;
  if (t.dataset.do === "print") window.print();
});

document.addEventListener("submit", (e) => {
  const form = e.target;
  if (form.dataset.confirm && !window.confirm(form.dataset.confirm)) return e.preventDefault();
  if (form.dataset.sent) return e.preventDefault(); // a double tap must not send twice
  if (form.method === "post" && !("again" in form.dataset)) form.dataset.sent = "1";
});
window.addEventListener("pageshow", () => document.querySelectorAll("form[data-sent]").forEach((f) => delete f.dataset.sent));

document.querySelectorAll("[data-find]").forEach((box) => {
  const rows = document.getElementById(box.dataset.find).querySelectorAll(box.dataset.rows || "tbody tr");
  box.addEventListener("input", () => {
    const words = box.value.toLowerCase();
    rows.forEach((r) => (r.hidden = !r.textContent.toLowerCase().includes(words)));
  });
});

document.querySelectorAll("[data-go]").forEach((el) => el.addEventListener("change", () => el.form.submit()));

const badges = document.querySelectorAll("[data-badge]");
if (badges.length) {
  const look = async () => {
    if (document.hidden) return; // lets the free server rest when nobody is looking
    try {
      const answer = await fetch("/api/unread");
      if (!answer.ok || answer.redirected) return;
      const n = await answer.json();
      if ([...badges].some((b) => n[b.dataset.badge] > Number(b.textContent || 0)) && remember.get("sound")) beep();
      badges.forEach((b) => { b.textContent = n[b.dataset.badge]; b.hidden = !n[b.dataset.badge]; });
      const ring = document.getElementById("ring");
      if (ring && !document.getElementById("call")) { // somebody calls: a bar on every page, with a sound
        ring.hidden = !n.ring;
        if (n.ring) { ring.querySelector("span").textContent = `${n.ring.names}: ${n.ring.kind} call`; ring.querySelector("a").href = n.ring.url; beep(); }
      }
    } catch { /* offline: try again later */ }
  };
  setInterval(look, 12000); setTimeout(look, 1500); // a call rings for one minute, so this must be quick
  document.addEventListener("visibilitychange", () => { if (!document.hidden) look(); }); // back on the page: look at once
}

// Install on the phone, and an optional sound when a new alert or message arrives.
if ("serviceWorker" in navigator) navigator.serviceWorker.register("/sw.js").catch(() => {});
let installer;
window.addEventListener("beforeinstallprompt", (e) => {
  e.preventDefault();
  installer = e;
  getWords();
});
const remember = { get: (k) => { try { return localStorage.getItem(k); } catch { return null; } }, set: (k, v) => { try { localStorage.setItem(k, v); } catch { /* private window */ } } };
const beep = () => {
  try {
    const sound = new AudioContext(), tone = sound.createOscillator(), soft = sound.createGain();
    tone.frequency.value = 880; soft.gain.setValueAtTime(0.25, sound.currentTime); soft.gain.exponentialRampToValueAtTime(0.001, sound.currentTime + 0.7);
    tone.connect(soft).connect(sound.destination); tone.start(); tone.stop(sound.currentTime + 0.7);
  } catch { /* no sound here */ }
};
document.querySelectorAll('[data-do="sound"]').forEach((b) => {
  const show = () => (b.textContent = `Sound for new alerts: ${remember.get("sound") ? "on" : "off"}`);
  b.hidden = false; show();
  b.addEventListener("click", () => { remember.set("sound", remember.get("sound") ? "" : "1"); show(); if (remember.get("sound")) beep(); });
});
// The button says what it does: Download when there is a file for Android, Install when the browser is ready, and otherwise Get the app, a page with the steps.
const agent = navigator.userAgent, device = /FBAN|FBAV|Instagram|WhatsApp|; wv\)/.test(agent) ? "inside" : /iPhone|iPad|iPod/.test(agent) || (/Macintosh/.test(agent) && navigator.maxTouchPoints > 1) ? "ios" : /Android/.test(agent) ? "android" : "computer";
let already = false;
function getWords() {
  const root = document.documentElement, file = root.dataset.apk;
  root.dataset.get = file && device === "android" ? "file" : installer ? "install" : "how";
  root.dataset.device = device; root.toggleAttribute("data-ready", !!installer);
  document.querySelectorAll('a[data-do="install"]').forEach((b) => (b.href = root.dataset.get === "file" ? file : "/app"));
  const say = document.getElementById("getsay"); if (!say) return;
  const which = already ? "installed" : installer || root.dataset.get === "file" ? "" : "onbeforeinstallprompt" in window && device !== "inside" ? "wait" : "steps";
  say.hidden = !which; say.querySelectorAll("[data-say]").forEach((s) => (s.hidden = s.dataset.say !== which));
}
getWords();
navigator.getInstalledRelatedApps?.().then((all) => { already = all.length > 0; getWords(); }).catch(() => {});
document.addEventListener("click", (e) => { const b = e.target.closest('[data-do="install"]'); if (b && installer && (b.tagName === "BUTTON" || document.documentElement.dataset.get === "install")) { e.preventDefault(); const ask = installer; installer = null; ask.prompt(); ask.userChoice.finally(getWords); } });
window.addEventListener("appinstalled", () => { already = true; installer = null; getWords(); document.querySelectorAll(".getapp").forEach((b) => (b.hidden = true)); });
if (matchMedia("(display-mode: standalone)").matches || navigator.standalone) document.documentElement.classList.add("asapp"); // already the app: no download button
{
  const bar = document.getElementById("getbar"), key = "ingazi-getbar";
  let until = 0; try { until = +localStorage.getItem(key) || 0; } catch { /* private window */ }
  if (bar && Date.now() > until) bar.hidden = false;
  document.querySelector('[data-do="getbar-close"]')?.addEventListener("click", () => { bar.hidden = true; try { localStorage.setItem(key, Date.now() + 7 * 864e5); } catch { /* private window */ } });
  document.querySelectorAll("[data-device]").forEach((d) => (d.open = d.dataset.device === device));
}

// Questions that appear only when they are needed, such as the choices of a poll.
const only = () => document.querySelectorAll("[data-only]").forEach((box) => {
  const open = [...box.closest("form").querySelectorAll("[data-kind]")].some((s) => s.value === box.dataset.only);
  box.hidden = !open;
});
document.querySelectorAll("[data-kind]").forEach((s) => s.addEventListener("change", only));
only();

// Large photos are made small on the phone before sending. It saves data and removes the place where the photo was taken.
const smaller = async (f) => {
  if (!/^image\/(jpeg|png|webp)$/.test(f.type)) return f;
  try {
    const pic = await createImageBitmap(f), k = Math.min(1, 1400 / Math.max(pic.width, pic.height));
    const c = Object.assign(document.createElement("canvas"), { width: Math.round(pic.width * k), height: Math.round(pic.height * k) });
    const pen = c.getContext("2d"); pen.fillStyle = "#fff"; pen.fillRect(0, 0, c.width, c.height); pen.drawImage(pic, 0, 0, c.width, c.height);
    const small = await new Promise((done) => c.toBlob(done, "image/jpeg", 0.82));
    return new File([small], f.name.replace(/\.\w+$/, "") + ".jpg", { type: "image/jpeg" });
  } catch { return f; }
};
// ---------- video: record it here, or make a large one smaller, so that it fits and costs less internet ----------
const MOST = 19 * 1024 * 1024, SHORT = 60; // bytes that the server accepts, with some room; seconds of a short
const filmType = () => window.MediaRecorder && ["video/mp4;codecs=avc1.42E01E,mp4a.40.2", "video/webm;codecs=vp8,opus", "video/webm", "video/mp4"].find((t) => MediaRecorder.isTypeSupported(t));
const filmFile = (parts, type) => new File(parts, `video-${Date.now()}.${type.includes("mp4") ? "mp4" : "webm"}`, { type: type.split(";")[0] });
const secondsOf = (f) => new Promise((done) => {
  const v = document.createElement("video"), end = (n) => { URL.revokeObjectURL(v.src); done(n); };
  v.preload = "metadata"; v.onloadedmetadata = () => end(Number.isFinite(v.duration) ? v.duration : 0); v.onerror = () => end(0); v.src = URL.createObjectURL(f);
});
const lighter = async (f, say) => { // plays the video once and records it again, smaller. It takes as long as the video
  const long = await secondsOf(f), type = filmType();
  if (!long || !type || !HTMLCanvasElement.prototype.captureStream) throw new Error("This video is larger than 20 MB, and this browser cannot make it smaller. Record it here instead.");
  if (long > 180) throw new Error("This video is longer than 3 minutes. Cut it first, or share a link.");
  const v = document.createElement("video"), c = document.createElement("canvas"), pen = c.getContext("2d"), sound = new AudioContext(), out = sound.createMediaStreamDestination();
  v.playsInline = true; v.src = URL.createObjectURL(f);
  try {
    await new Promise((ok, no) => { v.onloadeddata = ok; v.onerror = () => no(new Error("This video cannot be read here.")); });
    const k = Math.min(1, 854 / Math.max(v.videoWidth, v.videoHeight));
    c.width = 2 * Math.round(v.videoWidth * k / 2); c.height = 2 * Math.round(v.videoHeight * k / 2);
    sound.createMediaElementSource(v).connect(out); await sound.resume();
    const parts = [], rec = new MediaRecorder(new MediaStream([...c.captureStream(25).getVideoTracks(), ...out.stream.getAudioTracks()]), { mimeType: type, videoBitsPerSecond: Math.min(1500000, (MOST * 6.4) / long - 96000), audioBitsPerSecond: 96000 });
    rec.ondataavailable = (e) => e.data.size && parts.push(e.data);
    const ended = new Promise((ok) => (rec.onstop = ok));
    pen.drawImage(v, 0, 0, c.width, c.height); rec.start(1000); await v.play();
    const paint = setInterval(() => { pen.drawImage(v, 0, 0, c.width, c.height); say(`Making the video smaller: ${Math.min(99, Math.round(100 * v.currentTime / long))}%. Keep this page open.`); }, 40);
    await new Promise((ok) => (v.onended = ok));
    clearInterval(paint); rec.stop(); await ended;
    return Object.assign(filmFile(parts, type), { long });
  } finally { URL.revokeObjectURL(v.src); sound.close(); }
};
const recorder = () => new Promise((done) => { // the camera inside Ingazi, one minute at most
  const box = Object.assign(document.createElement("div"), { className: "recorder" }), view = document.createElement("video"), say = document.createElement("p"), keys = document.createElement("div");
  box.setAttribute("role", "dialog"); box.setAttribute("aria-label", "Record a video"); say.setAttribute("role", "status");
  view.playsInline = view.muted = view.autoplay = true; box.append(say, view, keys); document.body.append(box); document.body.classList.add("held");
  let stream, rec, clock, face = "user", film;
  const off = () => { clearInterval(clock); stream?.getTracks().forEach((t) => t.stop()); stream = null; };
  const close = (f) => { off(); if (view.src) URL.revokeObjectURL(view.src); box.remove(); document.body.classList.remove("held"); done(f); };
  const show = (...list) => { keys.replaceChildren(...list.map(([label, press, tone = "ghost"]) => { const b = Object.assign(document.createElement("button"), { type: "button", className: `btn ${tone}`, textContent: label }); b.addEventListener("click", press); return b; })); keys.querySelector("button")?.focus(); };
  const ready = async () => {
    off(); say.textContent = "Opening the camera"; show(["Cancel", () => close(null)]);
    try { stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true }, video: { facingMode: face, width: { ideal: 854 }, height: { ideal: 480 }, frameRate: { ideal: 25 } } }); }
    catch { say.textContent = "Allow the camera and microphone for this site, then try again."; show(["Try again", ready, ""], ["Cancel", () => close(null)]); return; }
    if (!box.isConnected) return off();
    if (view.src) { URL.revokeObjectURL(view.src); view.removeAttribute("src"); }
    view.controls = false; view.muted = true; view.srcObject = stream; view.classList.toggle("flip-face", face === "user"); view.play().catch(() => {});
    say.textContent = "One minute at most"; show(["Record", start, "red"], ["Other camera", () => { face = face === "user" ? "environment" : "user"; ready(); }], ["Cancel", () => close(null)]);
  };
  const start = () => {
    const type = filmType(), parts = [], at = Date.now();
    rec = new MediaRecorder(stream, { mimeType: type, videoBitsPerSecond: 1300000, audioBitsPerSecond: 96000 });
    rec.ondataavailable = (e) => e.data.size && parts.push(e.data);
    rec.onstop = () => {
      film = Object.assign(filmFile(parts, type), { long: Math.min(SHORT, (Date.now() - at) / 1000) }); off();
      view.srcObject = null; view.classList.remove("flip-face"); view.muted = false; view.controls = true; view.src = URL.createObjectURL(film); say.textContent = `${Math.round(film.long)} seconds`;
      show(["Use this video", () => close(film), "gold"], ["Record again", ready], ["Cancel", () => close(null)]);
    };
    rec.start(1000); show(["Stop", () => rec.state === "recording" && rec.stop(), "red"]);
    const tick = () => { const s = (Date.now() - at) / 1000; say.textContent = `● ${Math.floor(s)} / ${SHORT} seconds`; if (s >= SHORT && rec.state === "recording") rec.stop(); };
    tick(); clock = setInterval(tick, 200);
  };
  box.addEventListener("keydown", (e) => { if (e.key === "Escape") close(null); });
  ready();
});

// ---------- see a file large before it is sent. The file stays on the phone while it is looked at ----------
const iconFor = (name) => document.getElementById("fileicons")?.content.querySelector(`[data-i="${name}"] svg`)?.cloneNode(true) || "";
const kindOf = (f) => ({ image: "image", video: "video", audio: "audio" })[f.type.split("/")[0]] || "document";
const badge = (f) => { const b = document.createElement("b"); b.append(iconFor(kindOf(f)), (f.name.split(".").pop() || "file").toUpperCase().slice(0, 5)); return b; };
const PICTURE = /^image\/(jpeg|png|webp|gif)$/;
const sizeOf = (f) => (f.size < 1024 * 1024 ? `${Math.max(1, Math.round(f.size / 1024))} KB` : `${(f.size / 1024 / 1024).toFixed(1)} MB`);
const look = (files, start, { save, remove, again } = {}) => new Promise((done) => {
  const el = (tag, more = {}, ...inside) => { const e = Object.assign(document.createElement(tag), more); e.append(...inside); return e; };
  const from = document.activeElement, box = el("div", { className: "viewer" }), title = el("p"), room = el("div", { className: "viewroom" }), keys = el("div", { className: "viewkeys" });
  box.setAttribute("role", "dialog"); box.setAttribute("aria-modal", "true"); box.setAttribute("aria-label", "See the file before sending"); title.setAttribute("role", "status");
  box.append(title, room, keys); document.body.append(box); document.body.classList.add("held");
  box.addEventListener("click", (e) => e.stopPropagation()); // a small menu behind it must stay open
  let n = start, url = "";
  const close = (yes) => { room.replaceChildren(); if (url) URL.revokeObjectURL(url); box.remove(); document.body.classList.remove("held"); from?.focus?.({ preventScroll: true }); done(yes); };
  const key = (label, press, tone = "ghost") => { const b = el("button", { type: "button", className: `btn ${tone}`, textContent: label }); b.addEventListener("click", press); return b; };
  const step = (d) => { n = (n + d + files.length) % files.length; show(); };
  const show = () => {
    if (!files.length) return close(false);
    n = Math.min(n, files.length - 1); if (url) URL.revokeObjectURL(url);
    const f = files[n], kind = f.type.split("/")[0]; url = URL.createObjectURL(f);
    title.textContent = `${files.length > 1 ? `${n + 1} / ${files.length} · ` : ""}${f.name} · ${sizeOf(f)}`;
    const card = (...more) => el("div", { className: "viewfile" }, badge(f), el("span", { className: "pre", textContent: f.name }), ...more);
    if (PICTURE.test(f.type)) {
      const pic = el("img", { src: url, alt: `Chosen picture: ${f.name}` }); pic.addEventListener("click", () => pic.classList.toggle("near")); room.replaceChildren(pic);
    } else if (kind === "video") room.replaceChildren(el("video", { src: url, controls: true, playsInline: true, preload: "metadata" }));
    else if (kind === "audio") room.replaceChildren(card(el("audio", { src: url, controls: true })));
    else if (f.type === "text/plain" || /\.txt$/i.test(f.name)) { const t = el("pre", { textContent: "" }); room.replaceChildren(t); f.slice(0, 20000).text().then((x) => (t.textContent = x + (f.size > 20000 ? "\n…" : ""))); }
    else if (f.type === "application/pdf" || /\.pdf$/i.test(f.name)) room.replaceChildren(card(el("a", { className: "btn ghost", href: url, target: "_blank", textContent: "Open the PDF" })));
    else room.replaceChildren(card(el("small", { textContent: "This kind of file has no picture here. Check the name and size." })));
    room.scrollTo(0, 0);
    keys.replaceChildren(...(files.length > 1 ? [key("‹", () => step(-1)), key("›", () => step(1))] : []), ...(remove && !save ? [key("Remove", () => { files = remove(n); show(); })] : []), ...(again ? [key("Choose again", () => { close(false); again(); })] : []), ...(save ? [key("Cancel", () => close(false))] : []), key(save || "Done", () => close(true), "gold"));
    keys.querySelectorAll("button").forEach((b) => { if (b.textContent === "‹") b.setAttribute("aria-label", "Previous file"); if (b.textContent === "›") b.setAttribute("aria-label", "Next file"); });
    keys.lastElementChild.focus({ preventScroll: true });
  };
  box.addEventListener("keydown", (e) => {
    if (e.key === "Escape") close(false); else if (files.length > 1 && e.key === "ArrowLeft") step(-1); else if (files.length > 1 && e.key === "ArrowRight") step(1);
    else if (e.key === "Tab") { const all = [...box.querySelectorAll("button,a,video,audio")], first = all[0], last = all.at(-1); if (e.shiftKey && document.activeElement === first) { e.preventDefault(); last.focus(); } else if (!e.shiftKey && document.activeElement === last) { e.preventDefault(); first.focus(); } }
  });
  show();
});

// Every place that takes pictures or videos offers both: the camera, or something that is already on the phone.
document.querySelectorAll('input[type="file"]').forEach((box) => {
  const form = box.form, button = form?.querySelector("button:not([type=button])"), words = button?.textContent;
  const takes = /image|jpe?g|png/.test(box.accept), films = /video/.test(box.accept), auto = form && "auto" in form.dataset;
  let last = () => box.click(); // the button that was used, for "Choose again"
  const shown = Object.assign(document.createElement("span"), { className: "chosen" }); shown.setAttribute("aria-live", "polite");
  const use = async (files) => {
    if (!files.length) return;
    if (button) { button.disabled = true; button.textContent = "Preparing"; } // sending waits until everything is small
    const bag = new DataTransfer(); let short = "", wrong = "";
    for (const f of files) {
      if (f.type.startsWith("video/")) {
        try {
          const g = f.size > MOST ? await lighter(f, (t) => (shown.textContent = t)) : f;
          const long = g.long || f.long || (await secondsOf(g));
          if (g.size > MOST) throw new Error("This video is still larger than 20 MB. Choose a shorter one.");
          if (long && long <= SHORT + 1) short = "1";
          bag.items.add(g);
        } catch (e) { wrong = e.message; }
      } else bag.items.add(await smaller(f));
    }
    put([...bag.files], wrong); mark(short);
    if (button) { button.disabled = false; button.textContent = words; }
    if (!box.files.length) return;
    // see it large before it is sent. A single photo that saves itself waits for this answer
    look(box.files, 0, { save: auto && "Save", remove: (n) => { put([...box.files].filter((_, i) => i !== n)); return box.files; }, again: () => last() }).then((yes) => {
      if (!auto) return;
      if (yes && box.files.length) { form.requestSubmit(); if (button) { button.disabled = true; button.textContent = "Saving"; } } else put([]);
    });
  };
  const mark = (short) => { if (!films || !form) return; let m = form.querySelector('input[name="short"]'); if (!m) { m = Object.assign(document.createElement("input"), { type: "hidden", name: "short" }); form.append(m); } m.value = short; };
  const put = (files, wrong = "") => { // the chosen files, each with a small picture that opens large
    const bag = new DataTransfer(); files.forEach((f) => bag.items.add(f)); box.files = bag.files;
    if (!files.some((f) => f.type.startsWith("video/"))) mark("");
    shown.querySelectorAll("img,video").forEach((i) => URL.revokeObjectURL(i.src));
    shown.replaceChildren(...[...box.files].map((f, n) => {
      const b = Object.assign(document.createElement("button"), { type: "button", className: "seefile" }); b.setAttribute("aria-label", `See ${f.name}`);
      const kind = f.type.split("/")[0], url = () => URL.createObjectURL(f);
      b.append(PICTURE.test(f.type) ? Object.assign(document.createElement("img"), { src: url(), alt: "" }) : kind === "video" ? Object.assign(document.createElement("video"), { src: url() + "#t=0.1", muted: true, playsInline: true, preload: "metadata" }) : badge(f),
        Object.assign(document.createElement("small"), { textContent: `${f.name.length > 22 ? f.name.slice(0, 14) + "…" + f.name.slice(-7) : f.name}, ${sizeOf(f)}` }));
      b.addEventListener("click", (e) => { e.preventDefault(); look(box.files, n, { remove: (i) => { put([...box.files].filter((_, k) => k !== i)); return box.files; } }); });
      return b;
    }), ...(wrong ? [Object.assign(document.createElement("span"), { className: "note red", textContent: wrong })] : []));
  };
  box.addEventListener("change", () => use([...box.files]));
  const row = Object.assign(document.createElement("span"), { className: "picker" }), touch = matchMedia("(any-pointer: coarse)").matches;
  const paper = box.accept.split(",").map((x) => x.trim()).filter((x) => /^\.(?!jpe?g|png)/.test(x)).join(","), sounds = /audio/.test(box.accept);
  const key = (name, label, press) => { const b = Object.assign(document.createElement("button"), { type: "button", className: `pickkey ${name}` }), w = document.createElement("span"); w.textContent = label; b.append(iconFor(name), w); b.addEventListener("click", (e) => { e.preventDefault(); last = press; press(); }); row.append(b); return b; };
  const ask = (accept, camera, add) => { // opens the camera app, the gallery or the files of the phone
    const eye = Object.assign(document.createElement("input"), { type: "file", accept, hidden: true, multiple: !camera && box.multiple });
    if (camera) eye.setAttribute("capture", camera);
    eye.addEventListener("change", () => { use([...(add && box.multiple ? [...box.files].filter((f) => f.type.startsWith("image/")) : []), ...eye.files]); eye.remove(); });
    document.body.append(eye); eye.click();
  };
  if (takes && touch) key("camera", "Camera", () => ask("image/*", box.dataset.face ? "user" : "environment", true)); // a computer has no camera app to open
  if (films && (touch || navigator.mediaDevices)) {
    const film = key("video", "Video", async () => { if (!navigator.mediaDevices?.getUserMedia || !filmType()) return ask("video/*", "environment"); const f = await recorder(); if (f) use([f]); });
    if (location.hash === "#video") { film.classList.add("now"); film.scrollIntoView({ block: "center" }); }
  }
  if (takes) key("image", "Gallery", () => ask(films ? "image/*,video/*" : "image/*"));
  if (paper) key("document", "Document", () => ask(paper));
  if (sounds) key("audio", "Audio", () => ask("audio/*"));
  if (!row.children.length) return void box.after(shown);
  box.classList.add("tucked"); box.tabIndex = -1; box.after(row, shown);
  if (form) form.addEventListener("submit", () => { if (box.files.length && button && !auto) setTimeout(() => { button.disabled = true; button.textContent = "Sending"; }, 0); });
});
window.addEventListener("pageshow", (e) => { if (e.persisted && document.querySelector(".tucked")) location.reload(); }); // back after sending: start clean

// Shorts: the one on the screen plays, the others rest.
(() => {
  const films = document.querySelectorAll(".short video"); if (!films.length) return;
  const list = document.querySelector(".shorts"), fit = () => { list.style.height = Math.max(380, innerHeight - (list.getBoundingClientRect().top + scrollY) - (document.querySelector(".tabs")?.offsetHeight || 0) - 10) + "px"; };
  fit(); addEventListener("resize", fit); document.fonts?.ready.then(fit);
  let loud = false;
  const set = () => { films.forEach((v) => (v.muted = !loud)); document.querySelectorAll('[data-do="loud"]').forEach((b) => (b.textContent = loud ? "Sound on" : "Sound off")); };
  const eye = new IntersectionObserver((all) => all.forEach(({ target: v, isIntersecting }) => {
    if (!isIntersecting) return v.pause();
    v.play().catch(() => { v.muted = true; v.play().catch(() => {}); });
    const next = v.closest(".short").nextElementSibling?.querySelector("video"); if (next) next.preload = "metadata";
  }), { threshold: 0.6 });
  films.forEach((v) => { eye.observe(v); v.addEventListener("click", () => (v.paused ? v.play() : v.pause())); });
  document.querySelectorAll('[data-do="loud"]').forEach((b) => b.addEventListener("click", () => { loud = !loud; set(); }));
})();

// Send a link with the phone's own share sheet, or copy it.
document.addEventListener("click", async (e) => {
  const b = e.target.closest("[data-share]");
  if (!b) return;
  try {
    if (navigator.share) await navigator.share({ url: b.dataset.share });
    else { await navigator.clipboard.writeText(b.dataset.share); b.textContent = "Link copied"; }
  } catch { /* closed without sharing */ }
});

// The menu slides in from the side. Without this script the button opens the menu as a page.
(() => {
  const side = document.getElementById("menu"), veil = document.querySelector(".veil"), button = document.querySelector('.quick [data-do="menu"]');
  if (!side || !button) return;
  const show = (open) => {
    side.hidden = veil.hidden = !open; button.setAttribute("aria-expanded", open); document.body.classList.toggle("held", open);
    if (open) side.querySelector("button").focus(); else button.focus();
  };
  button.addEventListener("click", (e) => { e.preventDefault(); show(side.hidden); });
  document.querySelectorAll('[data-do="menu-close"]').forEach((b) => b.addEventListener("click", () => show(false)));
  document.addEventListener("keydown", (e) => {
    if (side.hidden) return;
    if (e.key === "Escape") show(false);
    if (e.key === "Tab") { // the keyboard stays inside the open menu
      const all = [...side.querySelectorAll("a,button,summary")].filter((x) => x.offsetParent), first = all[0], last = all.at(-1);
      if (e.shiftKey && document.activeElement === first) { e.preventDefault(); last.focus(); } else if (!e.shiftKey && document.activeElement === last) { e.preventDefault(); first.focus(); }
    }
  });
  window.addEventListener("pageshow", (e) => { if (e.persisted && !side.hidden) show(false); });
})();

// Share and Save open one at a time, and close with a press outside.
document.addEventListener("click", (e) => document.querySelectorAll("details.pop[open]").forEach((d) => { if (!d.contains(e.target)) d.open = false; }));
if (navigator.share) document.querySelectorAll("[data-more]").forEach((b) => (b.hidden = false));
document.addEventListener("click", async (e) => {
  const b = e.target.closest("[data-copy]");
  if (!b) return;
  try { await navigator.clipboard.writeText(b.dataset.copy); b.textContent = "Link copied"; } catch { window.prompt("Copy this link", b.dataset.copy); }
});

// Counts words and marks common mistakes while a person writes. Everything stays on the phone; the person decides.
const checks = [
  [/\b(\w+)\s+\1\b/gi, (m) => (/^(had|that|very|so|no|bye|ha|buhoro|gake|vuba|cyane)$/i.test(m[1]) ? "" : `“${m[1]}” is written twice`)],
  [/(^|[\s(])i(?=['’\s](m|ll|ve|d|am|was|will|have|want|think|can|do|did|like|need|go|know|see|work|live|study|\s)?)/g, () => "write “I” with a capital letter"],
  [/\b(he|she|it) (have|do|go|want|need|like|work|know|make|don['’]t)\b/gi, (m) => `“${m[0]}”: use ${{ have: "has", do: "does", go: "goes", want: "wants", need: "needs", like: "likes", work: "works", know: "knows", make: "makes" }[m[2].toLowerCase()] || "doesn’t"}`],
  [/\b(they|we|you) (was|is|has)\b/gi, (m) => `“${m[0]}”: use ${{ was: "were", is: "are", has: "have" }[m[2].toLowerCase()]}`],
  [/\bi (is|are|has)\b/gi, (m) => `“${m[0]}”: use ${m[1].toLowerCase() === "has" ? "have" : "am"}`],
  [/\ba ([aeio]\w+)/gi, (m) => (/^(one|once|eu|on$|in$|and$|as$|at$|or$|of$|is$|are$|i$)/i.test(m[1]) ? "" : `“${m[0]}”: use “an ${m[1]}”`)],
  [/\ban ([bcdfgjklmnpqrstvwxyz]\w{2,})/g, (m) => `“${m[0]}”: use “a ${m[1]}”`],
  [/\b(?:did|didn['’]?t|did not) (?:went|saw|came|took|gave|made|bought|wrote)\b/gi, (m) => `“${m[0]}”: after “did”, use the simple verb`],
  [/\b(can|must|should|will|could|would) to\b/gi, (m) => `“${m[0]}”: leave out “to”`],
  [/\b(informations|advices|equipments|furnitures|softwares|homeworks|childrens|peoples are)\b/gi, (m) => `“${m[0]}” has no s at the end`],
  [/\b(recieve|seperate|definately|occured|untill|wich|teh|becouse|beleive|goverment|enviroment|tommorow|adress|acommodate|neccessary|succesful|gramar|writting|studing)\b/gi, (m) => `check the spelling of “${m[1]}”`],
  [/\bmore (better|easier|bigger|faster|cheaper)\b/gi, (m) => `“${m[0]}”: use “${m[1]}”`],
  [/ +[,.!?;:](?=\s|$)/g, () => "no space before , . ! ?"], [/[a-z][,;](?=[A-Za-z])/g, () => "put a space after a comma"],
  [/[.!?] +[a-z]/g, () => "start a sentence with a capital letter"],
];
const tips = (text) => { const out = []; for (const [p, say] of checks) for (const m of text.matchAll(p)) { const t = say(m); if (t && !out.includes(t)) out.push(t); } return out; };
const wordsIn = (text) => (text.replace(/https?:\/\/\S+/g, " ").match(/\p{L}+(?:['’-]\p{L}+)*/gu) || []).length;
document.querySelectorAll("[data-write]").forEach((box) => {
  const bar = Object.assign(document.createElement("div"), { className: "counter" }), n = document.createElement("span"), more = document.createElement("details"), head = document.createElement("summary"), list = document.createElement("ul");
  more.append(head, list); bar.append(n, more);
  (box.closest("label") || box).after(bar);
  let pasted = 0, hidden;
  if (box.dataset.write === "chat" && box.form) { hidden = Object.assign(document.createElement("input"), { type: "hidden", name: "pasted", value: "0" }); box.form.append(hidden); box.addEventListener("paste", (e) => { pasted += (e.clipboardData?.getData("text") || "").length; hidden.value = pasted; }); }
  const show = () => {
    const w = wordsIn(box.value), t = tips(box.value);
    bar.hidden = !w; n.textContent = `${w} ${w === 1 ? "word" : "words"}`; more.hidden = !t.length; head.textContent = `${t.length} to check`;
    list.replaceChildren(...t.slice(0, 8).map((x) => Object.assign(document.createElement("li"), { textContent: x })));
  };
  box.addEventListener("input", show); show();
});

// A meeting has two minutes: the clock runs, and the page follows what the other person does.
document.querySelectorAll("[data-left]").forEach((clock) => {
  const end = Date.now() + clock.dataset.left * 1000;
  const run = setInterval(() => {
    const s = Math.max(0, Math.ceil((end - Date.now()) / 1000));
    clock.textContent = `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`; clock.classList.toggle("last", s <= 20);
    if (!s) { clearInterval(run); setTimeout(() => location.reload(), 1200); }
  }, 250);
  if (clock.dataset.watch) setInterval(async () => {
    try { const r = await fetch(clock.dataset.watch); if (r.ok && !r.redirected && (await r.json()).key !== clock.dataset.key) location.reload(); } catch { /* offline: try again */ }
  }, 2000);
});

// Scan a code inside the app, on phones that can. Other phones use their own camera app.
(() => {
  const start = document.querySelector('[data-do="scan"]'), room = document.getElementById("scanner");
  if (!start || !("BarcodeDetector" in window) || !navigator.mediaDevices?.getUserMedia) return;
  start.hidden = false;
  const view = room.querySelector("video"); let stream, eye;
  const stop = () => { clearInterval(eye); stream?.getTracks().forEach((t) => t.stop()); room.hidden = true; };
  start.addEventListener("click", async () => {
    try { stream = await navigator.mediaDevices.getUserMedia({ video: { facingMode: "environment" } }); } catch { start.textContent = "Allow the camera, or type the code"; return; }
    room.hidden = false; view.srcObject = stream; await view.play();
    const reader = new BarcodeDetector({ formats: ["qr_code"] });
    eye = setInterval(async () => {
      try {
        for (const c of await reader.detect(view)) {
          const m = c.rawValue.match(/\/meet\/c\/([A-Z0-9]{8})$/); // only a code of this app, and only on this address
          if (m) { stop(); location.assign("/meet/c/" + m[1]); }
        }
      } catch { /* the picture is not ready */ }
    }, 300);
  });
  room.querySelector('[data-do="scan-stop"]').addEventListener("click", stop);
})();

// Alerts on this phone when Ingazi is closed (Web Push). The phone keeps its own key; Ingazi keeps only its address.
document.querySelectorAll('[data-do="push"]').forEach(async (b) => {
  if (!("serviceWorker" in navigator) || !("PushManager" in window) || !("Notification" in window)) return;
  const token = document.querySelector('meta[name="csrf"]')?.content || "";
  const bytes = (text) => { const s = atob((text + "===".slice((text.length + 3) % 4)).replace(/-/g, "+").replace(/_/g, "/")); return Uint8Array.from(s, (c) => c.charCodeAt(0)); };
  const plain = (buf) => btoa(String.fromCharCode(...new Uint8Array(buf))).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
  const tell = (path, sub) => {
    const form = new FormData(); form.append("csrf", token); form.append("endpoint", sub.endpoint);
    if (path === "/push/on") { form.append("p256dh", plain(sub.getKey("p256dh"))); form.append("auth", plain(sub.getKey("auth"))); }
    return fetch(path, { method: "POST", body: form, credentials: "same-origin" });
  };
  const worker = await navigator.serviceWorker.ready;
  let sub = await worker.pushManager.getSubscription();
  const show = () => (b.textContent = `Alerts on this phone: ${sub ? "on" : "off"}`);
  b.hidden = false; show();
  if (sub) tell("/push/on", sub); // the server may have forgotten it: say it again
  b.addEventListener("click", async () => {
    try {
      if (sub) { await tell("/push/off", sub); await sub.unsubscribe(); sub = null; }
      else {
        if ((await Notification.requestPermission()) !== "granted") { b.textContent = "Alerts are blocked in this browser's settings"; return; }
        sub = await worker.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: bytes(b.dataset.key) });
        const answer = await tell("/push/on", sub);
        if (!answer.ok) { await sub.unsubscribe(); sub = null; b.textContent = "This browser cannot receive alerts from Ingazi"; return; }
      }
      show();
    } catch { b.textContent = "Alerts could not start here. Install Ingazi as an app, then try again."; }
  });
});

// Links: nobody has to type https://. Under the box, the finished address can be opened to try it.
const cleanLink = (text) => {
  let v = text.trim(); const inside = v.match(/https?:\/\/\S+/i);
  if (inside) v = inside[0] === v ? v : inside[0].replace(/[.,;)>”"']+$/, ""); else if (/\s/.test(v) || /^[a-z][a-z0-9+.-]*:(?!\d)/i.test(v)) return "";
  v = "https://" + v.replace(/^(https?:)?\/\//i, "");
  const host = v.slice(8).split(/[/?#]/)[0];
  return v.length <= 500 && !/[\s<>"\\]/.test(v) && /^([\p{L}\d]([\p{L}\d_-]*[\p{L}\d])?\.)+(\p{L}{2,}|xn--[a-z0-9-]+)\.?(:\d{1,5})?$/iu.test(host) ? v : "";
};
document.querySelectorAll("[data-link]").forEach((box) => {
  const see = Object.assign(document.createElement("a"), { className: "seelink", target: "_blank", rel: "noopener noreferrer", hidden: true });
  box.after(see);
  const show = () => {
    const v = cleanLink(box.value);
    box.setCustomValidity(box.value.trim() && !v ? "Write the link like example.com/page" + (box.required ? "." : ", or leave it empty.") : "");
    see.hidden = !v; if (v) { see.href = v; see.textContent = v; }
  };
  box.addEventListener("input", show); box.addEventListener("change", () => { const v = cleanLink(box.value); if (v) box.value = v; show(); }); show();
});
// ---------- long forms in small steps: a few questions, then Next. Creating an account stays on one page ----------
(() => {
  const said = [...(document.getElementById("stepwords")?.content.querySelectorAll("i") || [])].map((i) => i.textContent);
  const [NEXT, BACK, STEP, CHECK, CHANGE, AGAIN, CLEAR, FILE] = said.length === 8 ? said : ["Next", "Back", "Step", "Check your answers", "Change", "Your unfinished answers are here again.", "Start again", "Choose the photo or file again."], who = document.getElementById("stepwords")?.dataset.me;
  document.querySelector('form[action$="/logout"]')?.addEventListener("submit", () => { try { sessionStorage.clear(); } catch { /* private window */ } });
  const store = { get: (k) => { try { return JSON.parse(sessionStorage.getItem(k)); } catch { return null; } }, set: (k, v) => { try { v === null ? sessionStorage.removeItem(k) : sessionStorage.setItem(k, JSON.stringify(v)); } catch { /* private window */ } } };
  const wrong = document.querySelector(".flash .red, .flash.red, .note.red.flash"), sent = store.get("ingazi-sent");
  if (sent && !wrong) store.set(sent, null); // it arrived, so the draft is not needed
  store.set("ingazi-sent", null);
  const make = (tag, more = {}, ...inside) => { const e = Object.assign(document.createElement(tag), more); e.append(...inside); return e; };
  const PRIVATE = /^\/(verify|recover|premium|packages|security|password|two|login|my-data)/;

  document.querySelectorAll("form").forEach((form) => {
    const box = form.querySelector(":scope > .fields, :scope > div > .fields");
    if (!box || form.method !== "post" || "whole" in form.dataset || "auto" in form.dataset) return;
    const units = []; let end = null;
    for (const child of [...box.children]) {
      if (child.matches('input[type="hidden"]')) continue;
      if (child.querySelector("button:not([type=button])") && !child.matches("label,fieldset")) { end = child; continue; }
      if (child.matches("label,fieldset")) units.push([child]); else if (units.length) units.at(-1).push(child);
    }
    if (!end || units.length < 3) return;
    const steps = []; let room = 0; // two short questions, or one long, on each step
    for (const u of units) {
      const size = u[0].matches("fieldset") || u[0].querySelector('textarea,input[type="file"]') ? 2 : 1;
      if (size > room || !steps.length) { steps.push([]); room = 2; }
      steps.at(-1).push(u); room -= size;
    }
    const controls = (step) => step.flat(2).flatMap((e) => [...e.querySelectorAll("input,select,textarea")]).filter((c) => c.name && c.type !== "hidden" && !c.closest("[hidden]"));
    const alive = (step) => step.some((u) => !u[0].hidden);
    const button = end.querySelector("button:not([type=button])"), info = make("p", { className: "stepinfo" }), bar = make("progress"), summary = make("div", { className: "stepcheck wide" });
    info.setAttribute("role", "status"); bar.setAttribute("aria-hidden", "true");
    const back = make("button", { type: "button", className: "btn ghost", textContent: BACK }), next = make("button", { type: "button", className: "btn", textContent: NEXT }), nav = make("div", { className: "stepnav wide" }, back, next);
    box.prepend(make("div", { className: "stephead wide" }, info, bar)); box.append(summary, nav); nav.append(end); end.classList.add("stepend");
    const review = steps.length > 2; let at = 0;
    const list = () => [...steps.keys()].filter((i) => alive(steps[i])).concat(review ? [steps.length] : []);

    const answers = () => summary.replaceChildren(make("h3", { textContent: CHECK }), ...steps.flatMap((step, i) => !alive(step) ? [] : step.filter((u) => !u[0].hidden).map((u) => {
      const all = controls([u]); if (!all.length) return null;
      const name = u[0].matches("fieldset") ? u[0].querySelector("legend").textContent : (u[0].querySelector("span") && u[0].matches(".check") ? u[0].querySelector("span").textContent : [...u[0].childNodes].find((n) => n.nodeType === 3 && n.textContent.trim())?.textContent.trim() || "");
      const value = all.map((c) => c.type === "password" ? "••••" : c.type === "file" ? [...c.files].map((f) => f.name).join(", ") : c.type === "checkbox" ? (c.checked ? (u[0].matches("fieldset") ? c.closest("label").textContent.trim() : "✓") : "") : c.tagName === "SELECT" ? (c.value ? c.selectedOptions[0]?.textContent : "") : c.value).filter(Boolean).join(", ");
      const go = make("button", { type: "button", className: "bare", textContent: CHANGE }); go.addEventListener("click", () => show(i, true));
      return make("div", { className: "said-row" }, make("div", {}, make("small", { textContent: name }), make("div", { className: "pre", textContent: value ? value.slice(0, 160) : "–" })), go);
    }).filter(Boolean)));
    const show = (n, focus) => {
      at = n; const way = list(), last = way.at(-1) === n;
      steps.forEach((s, i) => s.flat().forEach((e) => e.classList.toggle("later", i !== n)));
      summary.classList.toggle("later", n < steps.length); if (n === steps.length) answers();
      info.textContent = `${STEP} ${way.indexOf(n) + 1} / ${way.length}`; bar.max = way.length; bar.value = way.indexOf(n) + 1;
      back.hidden = way[0] === n; next.hidden = last; end.classList.toggle("later", !last);
      if (!focus) return;
      const first = n < steps.length ? controls(steps[n]).find((c) => !c.matches(".tucked")) : button;
      first?.focus({ preventScroll: true });
      const y = box.getBoundingClientRect().top; if (y < 70 || y > innerHeight * 0.6) scrollTo({ top: scrollY + y - 84 });
    };
    const good = (n) => { const bad = n < steps.length && controls(steps[n]).find((c) => !c.checkValidity()); if (bad) bad.reportValidity(); return !bad; };
    const forward = () => { if (good(at)) { const way = list(); show(way[way.indexOf(at) + 1] ?? at, true); } };
    next.addEventListener("click", forward);
    back.addEventListener("click", () => { const way = list(); show(way[Math.max(0, way.indexOf(at) - 1)], true); });
    form.addEventListener("keydown", (e) => { if (e.key === "Enter" && e.target.matches("input,select") && !next.hidden) { e.preventDefault(); forward(); } });
    button.addEventListener("click", (e) => { const n = list().find((i) => i < steps.length && controls(steps[i]).some((c) => !c.checkValidity())); if (n !== undefined) { e.preventDefault(); show(n); good(n); } });
    form.addEventListener("change", () => show(at)); // some answers open or close another question

    // what is written stays on this phone until it is sent, or until the page is closed
    if (!PRIVATE.test(new URL(form.action).pathname)) {
      const id = `ingazi-draft|${who}|${new URL(form.action).pathname}|${form.querySelector('[name="do"]')?.value || ""}|${form.querySelector('[name="id"]')?.value || ""}`;
      const kept = [...form.elements].filter((c) => c.name && !["hidden", "file", "password", "submit", "button"].includes(c.type));
      const read = () => kept.map((c) => (c.type === "checkbox" ? c.checked : c.value)), plain = JSON.stringify(read()), old = store.get(id);
      if (Array.isArray(old) && old.length === kept.length && JSON.stringify(old) !== plain) {
        kept.forEach((c, i) => { if (c.type === "checkbox") c.checked = !!old[i]; else c.value = old[i]; });
        kept.filter((c) => "kind" in c.dataset).forEach((c) => c.dispatchEvent(new Event("change", { bubbles: true })));
        const clear = make("button", { type: "button", className: "bare", textContent: CLEAR }); clear.addEventListener("click", () => { store.set(id, null); location.reload(); });
        box.prepend(make("p", { className: "note gold wide" }, AGAIN + " " + (form.querySelector('input[type="file"]') ? FILE + " " : ""), clear));
        const fold = form.closest("details"); if (fold && wrong) fold.open = true;
      }
      form.addEventListener("input", () => store.set(id, read()));
      form.addEventListener("submit", (e) => { if (!e.defaultPrevented) { store.set(id, read()); store.set("ingazi-sent", id); } });
    }
    show(0);
    if (location.hash === "#video") { const n = steps.findIndex((s) => s.flat().some((e) => e.querySelector(".picker .now"))); if (n > 0) show(n); }
  });
})();
