// One call between two phones. The sound and picture go directly from phone to phone.
(() => {
  const box = document.getElementById("call");
  if (!box) return;
  const $ = (id) => document.getElementById(id), caller = !!box.dataset.caller, video = box.dataset.kind === "video";
  const say = (words) => ($("callsay").textContent = words);
  let peer, stream, since = 0, waiting = [], held = [], early = [], timer, status = box.dataset.status, voice = 0, sign = new Set(), over = false, busy = false;

  const post = async (path, data) => {
    const f = new FormData();
    f.append("csrf", box.dataset.csrf);
    for (const [k, v] of Object.entries(data)) for (const one of [].concat(v)) f.append(k, one);
    const r = await fetch(`/calls/${box.dataset.id}/${path}`, { method: "POST", body: f });
    if (!r.ok || r.redirected) throw new Error("not answered");
    return r.json();
  };
  const leave = (words, back) => {
    if (over) return;
    over = true; clearTimeout(timer); say(words);
    stream?.getTracks().forEach((t) => t.stop()); peer?.close();
    setTimeout(() => location.assign(back || "/messages"), 1100);
  };

  // ---------- the microphone: how long a voice is heard, and signs of a voice that a program made ----------
  const listen = () => {
    const track = stream.getAudioTracks()[0];
    if (/virtual|vb-audio|voicemeeter|blackhole|stereo mix|loopback|soundflower/i.test(track.label)) sign.add("device");
    const sound = new AudioContext(), ear = sound.createAnalyser();
    ear.fftSize = 2048; sound.createMediaStreamSource(stream).connect(ear);
    const wave = new Float32Array(ear.fftSize), tones = [];
    let floor = 0.004, dead = 0, quiet = 0, asleep = 0;
    document.addEventListener("click", () => sound.resume().catch(() => {}));
    setInterval(() => {
      if (over) return;
      if (sound.state !== "running") { sound.resume().catch(() => {}); if (++asleep === 30) say("Tap the screen once, so that your voice is counted."); return; }
      ear.getFloatTimeDomainData(wave);
      let sum = 0; for (const x of wave) sum += x * x;
      const loud = Math.sqrt(sum / wave.length);
      $("level").value = Math.min(1, loud * 6);
      if (!track.enabled) return;
      if (loud > Math.max(0.012, floor * 3)) {
        voice += 0.1;
        const tone = pitch(wave, sound.sampleRate);
        if (tone) { tones.push(12 * Math.log2(tone / 110)); if (tones.length > 400) tones.shift(); }
      } else { quiet++; if (loud < 0.00002) dead++; floor = floor * 0.95 + loud * 0.05; }
      // A living voice moves up and down, and a real room is never perfectly silent. Both signs are needed.
      if (tones.length >= 250 && quiet >= 40) {
        const mid = tones.reduce((a, b) => a + b, 0) / tones.length, spread = Math.sqrt(tones.reduce((a, b) => a + (b - mid) ** 2, 0) / tones.length);
        if (spread < 0.5 && dead / quiet > 0.25) sign.add("flat");
      }
    }, 100);
  };
  const pitch = (w, rate) => { // the first strong repeat between 75 and 400 Hz: later repeats are only copies of it
    const from = Math.floor(rate / 400), all = [];
    let best = 0;
    for (let lag = from; lag < rate / 75; lag++) {
      let s = 0, e = 0, f = 0; for (let i = 0; i + lag < w.length; i += 3) { s += w[i] * w[i + lag]; e += w[i] * w[i]; f += w[i + lag] * w[i + lag]; }
      const r = e && f ? s / Math.sqrt(e * f) : 0; all.push(r); if (r > best) best = r;
    }
    if (best < 0.6) return 0;
    let k = all.findIndex((r) => r > best * 0.92);
    while (k + 1 < all.length && all[k + 1] > all[k]) k++;
    return rate / (from + k);
  };

  // ---------- the connection ----------
  const media = async () => {
    if (!navigator.mediaDevices?.getUserMedia) throw new Error("This browser cannot make calls.");
    try { stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: false }, video: video && { width: { ideal: 960 }, height: { ideal: 540 }, facingMode: "user" } }); }
    catch { throw new Error(video ? "Allow the microphone and camera for this site, then call again." : "Allow the microphone for this site, then call again."); }
    if (video) { $("ours").srcObject = stream; box.classList.add("selfview"); }
    ["mute", "camera", "voices"].forEach((id) => $(id) && ($(id).hidden = false));
    listen();
  };
  const connect = () => {
    peer = new RTCPeerConnection({ iceServers: JSON.parse(box.dataset.ice) });
    stream.getTracks().forEach((t) => peer.addTrack(t, stream));
    for (const s of peer.getSenders()) if (s.track?.kind === "video") { // a clear face, as far as the network allows
      const p = s.getParameters(); if (!p.encodings?.length) p.encodings = [{}];
      p.encodings[0].maxBitrate = 1400000; p.degradationPreference = "balanced"; s.setParameters(p).catch(() => {});
    }
    peer.ontrack = (e) => { $("theirs").srcObject = e.streams[0]; };
    peer.onicecandidate = (e) => e.candidate && waiting.push(JSON.stringify({ ice: e.candidate }));
    peer.onconnectionstatechange = () => {
      if (peer.connectionState === "connected") { say("Connected"); box.classList.add("oncall"); $("calltime").hidden = false; }
      if (peer.connectionState === "disconnected") say("The connection is weak");
      if (peer.connectionState === "failed") say("The phones cannot reach each other on these networks. Try another Wi-Fi.");
    };
  };
  const take = async (m) => {
    if (m.sdp) {
      await peer.setRemoteDescription(m.sdp);
      for (const c of early.splice(0)) await peer.addIceCandidate(c);
      if (m.sdp.type === "offer") { await peer.setLocalDescription(await peer.createAnswer()); waiting.push(JSON.stringify({ sdp: peer.localDescription })); }
    } else if (m.ice) { peer.remoteDescription ? await peer.addIceCandidate(m.ice) : early.push(m.ice); }
  };
  const live = () => peer?.connectionState === "connected";
  const beat = async () => {
    if (over || busy) return;
    busy = true; clearTimeout(timer);
    held = waiting.splice(0);
    const heard = Math.floor(voice);
    try {
      const r = await post("beat", { since, on: live() ? "1" : "0", voice: heard, sign: [...sign].join(" "), signal: held });
      voice -= heard; held = [];
      if (status === "ringing" && r.status === "active" && caller) {
        say("Connecting"); connect();
        await peer.setLocalDescription(await peer.createOffer({ offerToReceiveVideo: video }));
        waiting.push(JSON.stringify({ sdp: peer.localDescription }));
      }
      status = r.status;
      for (const [id, body] of r.signals) { if (peer) { since = id; await take(JSON.parse(body)); } }
      $("calltime").textContent = `${Math.floor(r.seconds / 60)}:${String(r.seconds % 60).padStart(2, "0")}`;
      if (r.sign.length) say(`This call may not count: ${r.sign.join(", ")}.`);
      if (!["ringing", "active"].includes(status)) return leave({ declined: "Declined", missed: "No answer" }[status] || "The call ended", r.back);
    } catch { waiting = held.concat(waiting); held = []; } finally { busy = false; }
    if (!over) timer = setTimeout(beat, waiting.length ? 150 : live() ? 4000 : 1000);
  };

  $("answer")?.addEventListener("click", async () => {
    $("answer").disabled = true;
    try { await media(); await post("do", { do: "answer" }); status = "active"; $("answer").hidden = true; $("hang").querySelector("span").textContent = "End"; say("Connecting"); connect(); beat(); }
    catch (e) { say(e.message === "not answered" ? "This call has ended." : e.message); $("answer").disabled = false; }
  });
  $("hang").addEventListener("click", async () => { let back; try { back = (await post("do", { do: "end" })).back; } catch { /* the server ends it later */ } leave("The call ended", back); });
  const toggle = (id, kind, on, off) => $(id)?.addEventListener("click", () => {
    const t = stream?.getTracks().find((x) => x.kind === kind); if (!t) return;
    t.enabled = !t.enabled; $(id).setAttribute("aria-pressed", !t.enabled); $(id).querySelector("span").textContent = t.enabled ? on : off;
  });
  toggle("mute", "audio", "Mute", "Unmute"); toggle("camera", "video", "Camera off", "Camera on");
  window.addEventListener("pagehide", () => { if (!over) { const f = new FormData(); f.append("csrf", box.dataset.csrf); f.append("do", "end"); navigator.sendBeacon(`/calls/${box.dataset.id}/do`, f); } });

  if (caller && status === "ringing") media().then(beat).catch(async (e) => { say(e.message); try { await post("do", { do: "end" }); } catch { /* ends by itself */ } });
  else if (!caller && status === "ringing") beat();
  else { say("This call is open on another page, or the page was reloaded. End it and call again."); beat(); }
})();
