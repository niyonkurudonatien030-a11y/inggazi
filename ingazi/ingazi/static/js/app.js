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
  document.querySelectorAll('[data-do="install"]').forEach((b) => (b.hidden = false));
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
// One press where the browser allows it. Everywhere else the link opens a page with the steps for this device.
document.addEventListener("click", (e) => { if (e.target.closest('[data-do="install"]') && installer) { e.preventDefault(); installer.prompt(); installer = null; } });
window.addEventListener("appinstalled", () => document.querySelectorAll(".getapp").forEach((b) => (b.hidden = true)));
if (matchMedia("(display-mode: standalone)").matches || navigator.standalone) document.documentElement.classList.add("asapp"); // already the app: no download button
{
  const bar = document.getElementById("getbar"), key = "ingazi-getbar";
  let until = 0; try { until = +localStorage.getItem(key) || 0; } catch { /* private window */ }
  if (bar && Date.now() > until) bar.hidden = false;
  document.querySelector('[data-do="getbar-close"]')?.addEventListener("click", () => { bar.hidden = true; try { localStorage.setItem(key, Date.now() + 7 * 864e5); } catch { /* private window */ } });
  const agent = navigator.userAgent, kind = /FBAN|FBAV|Instagram|WhatsApp|; wv\)/.test(agent) ? "inside" : /iPhone|iPad|iPod/.test(agent) || (/Macintosh/.test(agent) && navigator.maxTouchPoints > 1) ? "ios" : /Android/.test(agent) ? "android" : "computer";
  document.querySelectorAll("[data-device]").forEach((d) => (d.open = d.dataset.device === kind));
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
document.querySelectorAll('input[type="file"]').forEach((box) => box.addEventListener("change", async () => {
  const bag = new DataTransfer();
  for (const f of box.files) bag.items.add(await smaller(f));
  box.files = bag.files;
}));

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
