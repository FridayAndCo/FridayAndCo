// The Gilded Hour audio layer. All sounds are pre-baked WAVs under /audio/
// (regenerate with tools/make_audio.py). The AudioContext is created lazily
// on the first user gesture to satisfy browser autoplay policies; until then
// every play() call is a silent no-op. Audio must never break the game: every
// entry point is wrapped so a decode or playback failure degrades to silence.
const GHAudio = (function () {
  // per-sound gain trims; the ambient bed sits well under the SFX
  const VOLS = {
    ambient: 0.55, click: 0.5, confirm: 0.8, cash: 0.8,
    toast_good: 0.7, toast_bad: 0.7, night: 0.85, digest: 0.8, fanfare: 0.8,
    shutter: 0.75, foreclosure: 0.8, stage: 0.8, arrival: 0.75,
    book: 0.8, talk: 0.55, whisper: 0.8,
    goodnight: 0.7, bill: 0.75, missnight: 0.65,
  };
  const NAMES = Object.keys(VOLS);

  let ctx = null;
  let master = null;
  let ambientSrc = null;
  let ambientGain = null;
  let phaseFilter = null;
  const buffers = {};
  let muted = false;
  let unlocked = false;
  try { muted = localStorage.getItem('gh_audio_muted') === '1'; } catch (e) { /* private mode */ }

  function ensure() {
    if (ctx) return true;
    try {
      const AC = window.AudioContext || window.webkitAudioContext;
      if (!AC) return false;
      ctx = new AC();
      master = ctx.createGain();
      master.gain.value = muted ? 0 : 1;
      master.connect(ctx.destination);
      phaseFilter = ctx.createBiquadFilter();
      phaseFilter.type = 'lowpass';
      phaseFilter.frequency.value = 20000;
      phaseFilter.connect(master);
    } catch (e) { ctx = null; return false; }
    return true;
  }

  function startAmbient() {
    if (!ctx || ambientSrc || !buffers.ambient) return;
    try {
      ambientSrc = ctx.createBufferSource();
      ambientSrc.buffer = buffers.ambient;
      ambientSrc.loop = true;
      const g = ctx.createGain();
      g.gain.setValueAtTime(0.0001, ctx.currentTime);
      g.gain.linearRampToValueAtTime(1.0, ctx.currentTime + 3.0); // gentle fade-in
      ambientGain = g;
      ambientSrc.connect(g);
      g.connect(phaseFilter);
      ambientSrc.start();
      if (nightOn) applyNight();
    } catch (e) { ambientSrc = null; }
  }

  function loadAll() {
    for (const name of NAMES) {
      fetch((window.location.pathname.indexOf('/ext-assets/gilded_hour/') === 0 ? '/ext-assets/gilded_hour/www/audio/' : '/audio/') + name + '.wav')
        .then(function (r) { return r.arrayBuffer(); })
        .then(function (b) { return ctx.decodeAudioData(b); })
        .then(function (buf) {
          buffers[name] = buf;
          if (name === 'ambient') startAmbient();
        })
        .catch(function () { /* missing file: silence, never a crash */ });
    }
  }

  function unlock() {
    if (unlocked) return;
    if (!ensure()) return;
    unlocked = true;
    try { if (ctx.state === 'suspended') ctx.resume(); } catch (e) {}
    loadAll();
    updateButton();
  }

  // duck the ambient bed while a sting speaks: a short dip and recovery
  function duck(holdSec) {
    if (!ctx || !ambientGain) return;
    try {
      const t = ctx.currentTime;
      const g = ambientGain.gain;
      g.cancelScheduledValues(t);
      g.setValueAtTime(Math.max(g.value, 0.0001), t);
      g.linearRampToValueAtTime(0.35, t + 0.25);
      g.setValueAtTime(0.35, t + 0.25 + (holdSec || 1.5));
      g.linearRampToValueAtTime(nightOn ? 0.5 : 1.0, t + 0.25 + (holdSec || 1.5) + 1.2);
    } catch (e) { /* silence */ }
  }

  let nightOn = false;

  function applyNight() {
    if (!ctx || !phaseFilter || !ambientGain) return;
    try {
      const t = ctx.currentTime;
      const f = phaseFilter.frequency;
      const g = ambientGain.gain;
      f.cancelScheduledValues(t);
      g.cancelScheduledValues(t);
      f.setValueAtTime(f.value, t);
      g.setValueAtTime(Math.max(g.value, 0.0001), t);
      if (nightOn) {
        f.linearRampToValueAtTime(520, t + 2.5);
        g.linearRampToValueAtTime(0.5, t + 2.5);
      } else {
        f.linearRampToValueAtTime(20000, t + 2.5);
        g.linearRampToValueAtTime(1.0, t + 2.5);
      }
    } catch (e) { /* silence */ }
  }

  function night(on) {
    on = !!on;
    if (on === nightOn) return;
    nightOn = on;
    applyNight();
  }

  function play(name, volScale) {
    if (muted || !unlocked || !ctx || !buffers[name]) return;
    try {
      const src = ctx.createBufferSource();
      src.buffer = buffers[name];
      const g = ctx.createGain();
      g.gain.value = VOLS[name] * (volScale || 1);
      src.connect(g);
      g.connect(master);
      src.start();
    } catch (e) { /* silence */ }
  }

  function setMuted(m) {
    muted = !!m;
    try { localStorage.setItem('gh_audio_muted', muted ? '1' : '0'); } catch (e) {}
    if (master && ctx) {
      try {
        master.gain.cancelScheduledValues(ctx.currentTime);
        master.gain.linearRampToValueAtTime(muted ? 0 : 1, ctx.currentTime + 0.15);
      } catch (e) { master.gain.value = muted ? 0 : 1; }
    }
    updateButton();
  }

  function toggle() {
    if (!unlocked) { unlock(); return; } // first tap turns sound on
    setMuted(!muted);
  }

  function updateButton() {
    const b = document.getElementById('hud-audio');
    if (!b) return;
    // speaker-off glyph until unlocked or muted, speaker-on otherwise
    const SVG_OPEN = "<svg viewBox='0 0 24 24' width='18' height='18' fill='none' stroke='currentColor' stroke-width='1.7' stroke-linecap='round' stroke-linejoin='round' aria-hidden='true'><path d='M4 9.5v5h3.5L12 18.5v-13L7.5 9.5H4z'/><path d='M15.5 9a4.2 4.2 0 0 1 0 6'/><path d='M17.8 6.8a7.4 7.4 0 0 1 0 10.4'/></svg>";
    const SVG_OFF = "<svg viewBox='0 0 24 24' width='18' height='18' fill='none' stroke='currentColor' stroke-width='1.7' stroke-linecap='round' stroke-linejoin='round' aria-hidden='true'><path d='M4 9.5v5h3.5L12 18.5v-13L7.5 9.5H4z'/><path d='M16 9.5l5 5M21 9.5l-5 5'/></svg>";
    b.innerHTML = (muted || !unlocked) ? SVG_OFF : SVG_OPEN;
    b.title = !unlocked ? 'Enable sound' : (muted ? 'Sound off - click to enable' : 'Sound on - click to mute');
    b.classList.toggle('off', muted || !unlocked);
  }

  return { unlock: unlock, play: play, duck: duck, night: night, toggle: toggle, setMuted: setMuted,
           updateButton: updateButton,
           isMuted: function () { return muted; },
           isUnlocked: function () { return unlocked; } };
})();

// Browsers require a gesture before audio may start: unlock on first tap
// anywhere. { once: true } keeps the listener off the hot path afterwards.
document.addEventListener('pointerdown', function () { GHAudio.unlock(); }, { once: true });
