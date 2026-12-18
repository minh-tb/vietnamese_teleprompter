import { api, scriptLibrary, timeLabel } from './script_library.js';
import { KaraokeRenderer } from './karaoke_renderer.js';
import { ScrollController } from './scroll_controller.js';
import { SpeechClient } from './speech_client.js';
import { studioMicTest } from './mic_test.js';

const $ = id => document.getElementById(id);
const root = document.documentElement;
const defaults = {
  mode:'voice', family:'sans', size:64, line:1.45, spacing:0, align:'center', width:82,
  speed:65, voiceSpeed:1, damping:220, eye:38, marker:'Pointers', delay:'0', device:'',
  theme:0, foreground:'#ffffff', background:'#000000', dim:30,
  flipH:false, flipV:false, rawMic:false, debug:false
};
const families = {
  sans:'-apple-system, BlinkMacSystemFont, "Segoe UI", Arial, sans-serif',
  serif:'Georgia, "Times New Roman", serif',
  mono:'"SF Mono", Menlo, Consolas, "Courier New", monospace'
};
const themes = [
  ['#ffffff','#000000'], ['#ffed42','#000000'], ['#ffb342','#000000'],
  ['#6aff87','#000000'], ['#191b20','#fcf9f0']
];
const prefs = {...defaults};
try {
  const saved = JSON.parse(localStorage.getItem('cue.settings'));
  if (saved && typeof saved === 'object') {
    for (const [k, def] of Object.entries(defaults)) {
      if (!Object.hasOwn(saved, k)) continue;
      const v = saved[k];
      if (typeof def === 'boolean') prefs[k] = Boolean(v);
      else if (typeof def === 'number') {
        if (typeof v === 'number' && Number.isFinite(v)) prefs[k] = v;
      } else if (typeof v === 'string') {
        prefs[k] = v;
      }
    }
    if (!['voice', 'manual'].includes(prefs.mode)) prefs.mode = defaults.mode;
    if (!Object.hasOwn(families, prefs.family)) prefs.family = defaults.family;
    if (!['left', 'center'].includes(prefs.align)) prefs.align = defaults.align;
    if (!['Pointers', 'Band', 'Hidden'].includes(prefs.marker)) prefs.marker = defaults.marker;
    if (prefs.theme < 0 || prefs.theme > 5 || !Number.isInteger(prefs.theme)) prefs.theme = defaults.theme;
    prefs.voiceSpeed = Math.round(Math.max(.4, Math.min(2, prefs.voiceSpeed)) * 10) / 10;
  }
} catch {}
const settingInputs = [...document.querySelectorAll('[data-setting]')];
const themeButtons = [...document.querySelectorAll('[data-theme]')];
const sizeButtons = [...document.querySelectorAll('[data-size]')];
themeButtons.forEach((button, i) => {
  button.style.setProperty('--fg', themes[i]?.[0]);
  button.style.setProperty('--bg', themes[i]?.[1]);
});
const measureCtx = document.createElement('canvas').getContext('2d');
let analysis, analysisVersion = 0, scriptText, editTimer, toastTimer, quietTimer;
let rateCacheKey = '', rateCacheLines = 1, lastMode = null;
let presenting = false, playing = false, starting = false, generation = 0;
let playedMs = 0, startedAt = 0, elapsedSeconds = 0;
let lastAlignment, lastUpdate, eyeY, requestNumber = 0;
let lastMicUpdate = 0, lastPointer = null, pointerHeld = false, inHudZone = false;
const HUD_ZONE_PX = 108;
let confirmedCursor = -1, predictedCursor = -1, lastConfirmAt = 0;
const scroll = new ScrollController($('track'));
const karaoke = new KaraokeRenderer($('track'), seek, layout);
const voice = new SpeechClient(alignment, ms => $('rtt').textContent = ms.toFixed(1) + ' ms', error => {
  if (micTest.active) return micTest.stop(error);
  if (presenting && prefs.mode === 'voice' && (playing || starting)) pause();
  notify(error);
});
const micTest = studioMicTest(voice, microphones);

function notify(message) {
  clearTimeout(toastTimer);
  $('toast').textContent = message;
  $('toast').hidden = false;
  toastTimer = setTimeout(() => $('toast').hidden = true, 3300);
}

function icon(id) {
  const svg = document.createElement('template');
  svg.innerHTML = '<svg class="ico" aria-hidden="true"><use href="#i-' + id + '"/></svg>';
  return svg.content.firstChild;
}

function renderSample() {
  const excerpt = $('excerpt');
  excerpt.replaceChildren();
  const tokens = analysis?.tokens.slice(0, 28) || [];
  tokens.forEach(({raw}, i) => {
    const word = document.createElement('span');
    word.textContent = raw;
    if (i) excerpt.append(' ');
    excerpt.append(word);
  });
  alignSample();
}

function alignSample() {
  const excerpt = $('excerpt');
  const words = [...excerpt.children];
  if (!words.length || !excerpt.offsetWidth) return;
  const first = words[0].offsetTop;
  const secondLine = words.findIndex(word => word.offsetTop > first);
  const active = secondLine < 0 ? Math.floor(words.length / 3) : secondLine;
  const y = words[active].offsetTop + words[active].offsetHeight / 2;
  excerpt.style.transform = 'translateY(' + -y + 'px)';
  words.forEach((word, i) => {
    word.className = i < active ? 'is-spoken' : i === active ? 'is-active' : '';
  });
}
new ResizeObserver(alignSample).observe($('excerpt'));

function updateRate() {
  if (!analysis) return;
  const {word_count:words, syllable_count:syllables} = analysis.stats;
  const key = `${analysisVersion}|${prefs.family}|${prefs.size}|${prefs.spacing}|${prefs.width}|${innerWidth}`;
  if (key !== rateCacheKey) {
    measureCtx.font = '600 ' + prefs.size + 'px ' + families[prefs.family];
    const width = innerWidth * prefs.width / 100;
    let lines = 1, used = 0;
    const space = measureCtx.measureText(' ').width + prefs.spacing;
    for (const token of analysis.tokens) {
      const advance = measureCtx.measureText(token.raw).width + token.raw.length * prefs.spacing;
      if (token.space.includes('\n') || (used && used + advance > width)) {
        lines += token.space.split('\n').length - 1 || 1;
        used = 0;
      }
      used += advance + space;
    }
    rateCacheKey = key;
    rateCacheLines = lines;
  }
  const factor = 60 * prefs.speed / (rateCacheLines * prefs.size * prefs.line);
  $('rate').textContent = Math.round(syllables * factor) + ' SPM · ' + Math.round(words * factor) + ' WPM';
  $('multiplier').textContent = (.1 + (prefs.speed - 5) * 19.9 / 645).toFixed(1) + '×';
}

function edited() {
  clearTimeout(editTimer);
  $('start').disabled = true;
  const id = ++requestNumber;
  const text = $('text').value;
  editTimer = setTimeout(async () => {
    try {
      const result = await api('tokenize', 'POST', {text});
      if (id !== requestNumber) return;
      analysis = result;
      analysisVersion++;
      scriptText = text;
      const stats = result.stats;
      $('words').textContent = stats.word_count + ' words';
      $('syllables').textContent = stats.syllable_count + ' syllables';
      $('duration').textContent = timeLabel(stats.estimated_seconds_at_150wpm);
      $('start').disabled = !stats.word_count;
      renderSample();
      updateRate();
    } catch (error) { notify(error.message); }
  }, 140);
}

function pressed(id, state) {
  $(id).setAttribute('aria-pressed', String(state));
}

function settings() {
  try { localStorage.setItem('cue.settings', JSON.stringify(prefs)); } catch {}
  const p = prefs;
  const manual = p.mode === 'manual';
  const [fg, bg] = themes[p.theme] || [p.foreground, p.background];
  const vars = {
    'tp-fg':fg, 'tp-bg':bg, 'tp-size':p.size + 'px', 'tp-line':p.line, 'tp-width':p.width + '%',
    'tp-spacing':p.spacing + 'px', 'tp-family':families[p.family], 'tp-align':p.align,
    'tp-dim-opacity':p.dim / 100, 'tp-eye':p.eye + '%',
    'preview-size':p.size * .46 + 'px', 'preview-spacing':p.spacing * .46 + 'px',
    'flip-h':p.flipH ? -1 : 1, 'flip-v':p.flipV ? -1 : 1,
    accent:p.theme === 4 ? '#08715c' : '#71e6c0'
  };
  for (const [key, value] of Object.entries(vars)) root.style.setProperty('--' + key, value);
  document.body.dataset.marker = p.marker;
  for (const input of settingInputs) {
    const value = p[input.id];
    if (input.type === 'checkbox') input.checked = value;
    else input.value = value;
    if (input.type === 'range') {
      $(input.id + '-value').value = input.id === 'voiceSpeed' ? value.toFixed(1) : value;
      input.style.setProperty('--fill', 100 * (value - input.min) / (input.max - input.min) + '%');
    }
  }
  themeButtons.forEach((button, i) => button.setAttribute('aria-pressed', String(p.theme === i)));
  for (const button of sizeButtons) button.setAttribute('aria-pressed', String(p.size === +button.dataset.size));
  $('custom').hidden = p.theme !== 5;
  $('speed-row').hidden = $('paddle').hidden = !manual;
  $('voice-speed-row').hidden = manual;
  $('debug-card').hidden = !p.debug;
  for (const id of ['manual','voice']) pressed(id, p.mode === id);
  for (const id of ['left','center']) pressed(id, p.align === id);
  pressed('flipH', p.flipH);
  pressed('flipV', p.flipV);
  pressed('mirror', p.flipH);
  pressed('mirrorV', p.flipV);
  pressed('diagnostics', p.debug);
  if (lastMode !== p.mode) {
    lastMode = p.mode;
    $('mode').replaceChildren(icon(manual ? 'manual' : 'mic'), manual ? 'Manual' : 'Voice Follow');
  }
  $('px').textContent = p.size + 'px';
  $('pxs').textContent = manual ? p.speed + ' px/s' : p.voiceSpeed.toFixed(1) + '×';
  $('velocity').title = manual ? 'Manual speed (Up/Down)' : 'Voice follow speed (Up/Down)';
  Object.assign(scroll, {mode:p.mode, speed:p.speed, voiceSpeed:p.voiceSpeed, damping:p.damping});
  if (!presenting) alignSample();
  if (!presenting && manual) updateRate();
}

function change(key, value) {
  if (key === 'device' || key === 'mode' || key === 'rawMic') micTest.stop();
  if ($(key)?.type === 'range') {
    const input = $(key);
    input.value = value;
    if (!Number.isFinite(input.valueAsNumber)) return;
    value = input.valueAsNumber;
  }
  prefs[key] = value;
  settings();
  if (presenting && key === 'size') karaoke.scheduleMeasure();
}

async function microphones() {
  if (!navigator.mediaDevices) return;
  const devices = await navigator.mediaDevices.enumerateDevices();
  const select = $('device');
  select.replaceChildren(new Option('Default microphone', ''));
  let count = 0;
  for (const device of devices) {
    if (device.kind !== 'audioinput' || !device.deviceId || device.deviceId === 'default') continue;
    select.add(new Option(device.label || 'Microphone ' + ++count, device.deviceId));
  }
  select.value = prefs.device;
  if (select.selectedIndex < 0) select.value = '';
}

function layout() {
  if (!presenting || !karaoke.offsets?.length) return;
  $('prompter').scrollTop = $('stage').scrollTop = 0;
  eyeY = innerHeight * prefs.eye / 100;
  scroll.min = karaoke.offsets[0] - eyeY;
  scroll.max = karaoke.offsets.at(-1) - eyeY;
  scroll.seek(activeY(), true);
}

function activeY() {
  return (karaoke.offsets[karaoke.active] ?? karaoke.offsets.at(-1)) - eyeY;
}

function continuousY(index) {
  const y = karaoke.continuousOffsets?.[index]
    ?? karaoke.offsets[index]
    ?? karaoke.offsets.at(-1);
  return y - eyeY;
}

function continuousActiveY() {
  return continuousY(karaoke.active);
}

function fontSizeStep(size, dir) {
  if (dir > 0) return size < 60 ? 2 : size < 140 ? 4 : size < 240 ? 8 : 12;
  return size <= 60 ? 2 : size <= 140 ? 4 : size <= 240 ? 8 : 12;
}

function updateMicStatus() {
  const status = $('mic-status');
  status.hidden = !playing || prefs.mode !== 'voice';
  if (status.hidden) {
    status.textContent = '';
    return;
  }
  const {label, state, framesSent} = voice.captureStatus;
  status.textContent = 'Mic: ' + label + ' · ' + state + ' · ' + framesSent + ' frames';
}

function debug() {
  if (!prefs.debug) return;
  const a = lastAlignment;
  const live = Boolean(a?.on_script && scroll.onScript);
  $('badge').textContent = live ? 'On script' : !playing ? 'Paused' : prefs.mode === 'manual' ? 'Manual' : 'Waiting';
  $('badge').classList.toggle('live', live);
  $('segment').textContent = 'ASR segment ' + (a?.segment_id ?? '—');
  $('partial').textContent = a?.partial_text || '—';
  $('cursor').textContent = 'Cursor ' + karaoke.cursor + ' / ' + karaoke.tokens.length + ' · ' +
    (karaoke.tokens[karaoke.active]?.raw ?? 'End');
  $('confidence').textContent = (a?.speaking_rate_sps || 0).toFixed(1) + ' syl/s · ' +
    Math.round(100 * (a?.confidence || 0)) + '% confidence';
  const active = playing && prefs.mode === 'voice';
  $('rms').hidden = !active;
  $('rms').value = active ? a?.rms || 0 : 0;
  if (active) {
    $('vad').textContent = 'RMS ' + (a?.rms || 0).toFixed(3) + (a?.vad_speech ? ' · Speech' : ' · Quiet');
  } else {
    $('vad').textContent = starting && prefs.mode === 'voice' ? 'Starting microphone…' : 'Mic off (press Space)';
  }
}

function nextWordIndex(from) {
  const tokens = karaoke.tokens || [];
  let i = from + 1;
  while (i < tokens.length && tokens[i].is_punctuation) i++;
  return i < tokens.length ? i : null;
}

function alignment(msg) {
  if (!presenting) return;
  lastAlignment = msg;
  lastUpdate = performance.now();
  if (prefs.mode === 'voice' && playing && !msg.ack) {
    const advanced = msg.cursor_index !== confirmedCursor;
    if (advanced) {
      confirmedCursor = msg.cursor_index;
      predictedCursor = confirmedCursor;
      lastConfirmAt = lastUpdate;
    }
    if (!msg.on_script || !msg.vad_speech) {
      predictedCursor = confirmedCursor;
    }
    karaoke.update(predictedCursor);
    scroll.target = continuousActiveY();
    if (advanced || msg.on_script) {
      const confirmedY = continuousY(nextWordIndex(confirmedCursor));
      const clampedConfirmedY = Math.max(scroll.min, Math.min(scroll.max, confirmedY));
      scroll.confirmedTarget = Math.max(scroll.confirmedTarget, clampedConfirmedY);
    }
    scroll.onScript = msg.on_script;
    const line = prefs.size * prefs.line;
    const lines = (scroll.max - scroll.min) / line + 1;
    scroll.feed = msg.speaking_rate_sps * line * lines / Math.max(1, analysis?.stats?.syllable_count || 1);
  }
  if (prefs.debug) debug();
}

function seek(index) {
  confirmedCursor = predictedCursor = index;
  lastConfirmAt = performance.now();
  karaoke.update(index);
  scroll.onScript = false;
  scroll.seek(activeY());
  voice.control('seek_token', {index});
  debug();
}

function updateTimer(ms) {
  const seconds = Math.floor(Math.max(0, ms) / 1000);
  if (seconds === elapsedSeconds) return;
  elapsedSeconds = seconds;
  $('elapsed').textContent = timeLabel(seconds);
}

function resetTimer() {
  playedMs = 0;
  startedAt = performance.now();
  updateTimer(0);
}

function reset() {
  resetTimer();
  confirmedCursor = predictedCursor = -1;
  lastConfirmAt = performance.now();
  karaoke.update(-1);
  scroll.onScript = false;
  scroll.seek(activeY());
  voice.control('reset');
  debug();
}

function showPlay() {
  const busy = playing || starting;
  $('play').replaceChildren(icon(busy ? 'pause' : 'play'));
  $('play').title = busy ? 'Pause (Space)' : 'Play (Space)';
  $('play').setAttribute('aria-label', $('play').title);
  scroll.playing = playing;
  updateMicStatus();
  debug();
  wake(playing ? 0 : 220);
}

function pause() {
  if (playing) {
    playedMs += performance.now() - startedAt;
    updateTimer(playedMs);
  }
  generation++;
  starting = playing = scroll.onScript = false;
  scroll.confirmedTarget = -Infinity;
  if (predictedCursor !== confirmedCursor) {
    predictedCursor = confirmedCursor;
    karaoke.update(confirmedCursor);
  }
  $('countdown').hidden = true;
  voice.release();
  voice.control('pause');
  showPlay();
}

async function play() {
  if (playing || starting) return pause();
  if (!presenting) return;
  const id = ++generation;
  starting = true;
  showPlay();
  try {
    if (prefs.mode === 'voice') {
      if (!voice.ws || voice.ws.readyState >= WebSocket.CLOSING) {
        voice.connect(scriptText);
        if (confirmedCursor >= 0) voice.control('seek_token', {index: confirmedCursor});
      }
      await voice.listen(
        $('device').value,
        () => playing && presenting && prefs.mode === 'voice',
        {rawMic: prefs.rawMic}
      );
      if (id !== generation) return;
      microphones().catch(() => {});
    }
    for (let n = +prefs.delay; n > 0; n--) {
      $('countdown').hidden = false;
      $('countdown').textContent = n;
      await new Promise(resolve => setTimeout(resolve, 1000));
      if (id !== generation) return;
    }
    $('countdown').hidden = true;
    starting = false;
    startedAt = performance.now();
    playing = true;
    if ($('hud').contains(document.activeElement)) document.activeElement.blur();
    showPlay();
  } catch (error) {
    if (id !== generation) return;
    pause();
    notify('Voice Follow unavailable. ' + error.message + ' Try Manual with V.');
  }
}

function toggleMode() {
  const resume = playing || starting;
  pause();
  change('mode', prefs.mode === 'manual' ? 'voice' : 'manual');
  releaseJog();
  seek(karaoke.cursor);
  if (resume) play();
}

function frame(now) {
  if (playing) updateTimer(playedMs + now - startedAt);
  // Capture diagnostics must keep updating even if the server stops responding.
  if (prefs.debug && playing && prefs.mode === 'voice' && now - lastMicUpdate >= 200) {
    updateMicStatus();
    lastMicUpdate = now;
  }
  if (scroll.onScript && now - lastUpdate > 600) {
    scroll.onScript = false;
    debug();
  }
  if (prefs.mode === 'voice') {
    if (!playing || !scroll.onScript || !lastAlignment?.vad_speech) {
      if (predictedCursor !== confirmedCursor) {
        predictedCursor = confirmedCursor;
        karaoke.update(confirmedCursor);
      }
    } else if (predictedCursor === confirmedCursor && (lastAlignment.speaking_rate_sps || 0) >= 0.8) {
      const nextIdx = nextWordIndex(confirmedCursor);
      const anchorIdx = confirmedCursor < 0 ? 0 : confirmedCursor;
      if (nextIdx !== null && karaoke.sameLine(anchorIdx, nextIdx)) {
        const rate = Math.max(2.0, Math.min(7.0, lastAlignment.speaking_rate_sps));
        const syllables = Math.max(1, karaoke.tokens[nextIdx]?.syllable_count || 1);
        const stepMs = Math.max(150, Math.min(420, 1000 / rate)) * syllables;
        if (now - lastConfirmAt >= stepMs) {
          predictedCursor = nextIdx;
          karaoke.update(predictedCursor);
          scroll.target = continuousActiveY();
        }
      }
    }
    return;
  }
  if (prefs.mode !== 'manual' || scroll.seeking) return;
  if (playing || scroll.jog || Math.abs(scroll.velocity) > .5 || Math.abs(scroll.nudgeSpeed) > .5) {
    const line = karaoke.firstOnLine(scroll.virtualScrollY + eyeY - prefs.size * prefs.line / 2);
    if (line - 1 !== karaoke.cursor && line !== karaoke.active) {
      karaoke.update(line - 1);
      if (prefs.debug) debug();
    }
    if (playing && !scroll.jog && scroll.virtualScrollY >= scroll.max) pause();
  }
}

function isInHudZone(clientY) {
  return clientY >= innerHeight - HUD_ZONE_PX;
}

function sinkHud() {
  if (!playing || pointerHeld || inHudZone) return;
  $('hud').classList.add('quiet');
  $('prompter').classList.add('quiet-cursor');
}

function wake(delayMs = 220) {
  $('hud').classList.remove('quiet');
  $('prompter').classList.remove('quiet-cursor');
  clearTimeout(quietTimer);
  if (!playing || pointerHeld || inHudZone) return;
  if (delayMs <= 0) sinkHud();
  else quietTimer = setTimeout(sinkHud, delayMs);
}

function openPrompter() {
  if (!analysis?.stats.word_count) return;
  micTest.stop();
  lastPointer = null;
  pointerHeld = false;
  inHudZone = false;
  document.body.removeAttribute('data-drawer');
  $('studio').hidden = true;
  $('prompter').hidden = false;
  presenting = true;
  resetTimer();
  confirmedCursor = predictedCursor = -1;
  lastConfirmAt = performance.now();
  lastAlignment = null;
  $('rtt').textContent = '— ms';
  karaoke.render(analysis.tokens);
  voice.connect(scriptText);
  scroll.start(frame);
  showPlay();
  enterFullscreen().catch(() => {});
}

function exit() {
  if (!presenting) return;
  pause();
  presenting = false;
  lastPointer = null;
  pointerHeld = false;
  inHudZone = false;
  confirmedCursor = predictedCursor = -1;
  releaseJog();
  voice.close();
  scroll.stop();
  if (fullscreenEl()) leaveFullscreen().catch(() => {});
  $('studio').hidden = false;
  $('prompter').hidden = true;
  $('toast').hidden = true;
  lastAlignment = null;
  $('partial').textContent = '';
  updateRate();
}

function fullscreenEl() {
  return document.fullscreenElement || document.webkitFullscreenElement || null;
}

function enterFullscreen() {
  const fn = root.requestFullscreen || root.webkitRequestFullscreen;
  if (!fn) return Promise.reject(new Error('unavailable'));
  try {
    return Promise.resolve(fn.call(root));
  } catch (err) {
    return Promise.reject(err);
  }
}

function leaveFullscreen() {
  const fn = document.exitFullscreen || document.webkitExitFullscreen;
  if (!fn) return Promise.resolve();
  try {
    return Promise.resolve(fn.call(document));
  } catch (err) {
    return Promise.reject(err);
  }
}

let windowed = false;
function fullscreen() {
  if (fullscreenEl()) {
    windowed = true;
    leaveFullscreen().catch(() => { windowed = false; });
  } else enterFullscreen().catch(() => notify('Fullscreen is unavailable.'));
}
function onFullscreenChange() {
  if (!fullscreenEl() && !windowed) exit();
  windowed = false;
  karaoke.scheduleMeasure();
}
document.addEventListener('fullscreenchange', onFullscreenChange);
document.addEventListener('webkitfullscreenchange', onFullscreenChange);

function releaseJog() {
  scroll.jog = 0;
  $('jog').value = 0;
}

document.querySelectorAll('[data-setting]').forEach(input => {
  input.oninput = () => change(input.id, input.type === 'checkbox' ? input.checked : input.value);
  if (input.type === 'range') {
    const field = $(input.id + '-value');
    field.onchange = () => change(input.id, field.value || prefs[input.id]);
    field.onkeydown = event => { if (event.key === 'Enter') field.blur(); };
  }
});
document.querySelectorAll('[data-theme]').forEach(button =>
  button.onclick = () => change('theme', +button.dataset.theme));
document.querySelectorAll('[data-size]').forEach(button =>
  button.onclick = () => change('size', +button.dataset.size));
for (const id of ['voice','manual']) $(id).onclick = () => change('mode', id);
for (const id of ['left','center']) $(id).onclick = () => change('align', id);
for (const name of ['library','settings']) {
  $('open-' + name).onclick = () => document.body.dataset.drawer = name;
  $('close-' + name).onclick = () => document.body.removeAttribute('data-drawer');
}
$('shade').onclick = () => document.body.removeAttribute('data-drawer');
$('shortcuts').onclick = () => $('help').showModal();
$('dismiss').onclick = () => $('help').close();
$('defaults').onclick = () => {
  micTest.stop();
  Object.assign(prefs, defaults);
  settings();
  notify('Default settings restored');
};
$('start').onclick = openPrompter;
$('exit').onclick = exit;
$('play').onclick = play;
$('reset').onclick = reset;
$('mode').onclick = toggleMode;
$('full').onclick = fullscreen;
$('flipH').onclick = $('mirror').onclick = () => change('flipH', !prefs.flipH);
$('flipV').onclick = $('mirrorV').onclick = () => change('flipV', !prefs.flipV);
$('diagnostics').onclick = () => { change('debug', !prefs.debug); updateMicStatus(); debug(); };
$('faster').onclick = () => prefs.mode === 'manual'
  ? change('speed', prefs.speed + 5)
  : change('voiceSpeed', Math.round(Math.min(2, prefs.voiceSpeed + .1) * 10) / 10);
$('slower').onclick = () => prefs.mode === 'manual'
  ? change('speed', prefs.speed - 5)
  : change('voiceSpeed', Math.round(Math.max(.4, prefs.voiceSpeed - .1) * 10) / 10);
$('larger').onclick = () => change('size', Math.min(400, prefs.size + fontSizeStep(prefs.size, 1)));
$('smaller').onclick = () => change('size', Math.max(18, prefs.size - fontSizeStep(prefs.size, -1)));
$('jog').oninput = event => {
  scroll.seeking = false;
  scroll.jog = +event.target.value;
};
for (const name of ['pointerup','pointercancel','lostpointercapture','keyup','blur']) {
  $('jog').addEventListener(name, releaseJog);
}
window.addEventListener('blur', releaseJog);
$('hud').addEventListener('pointerdown', event => {
  pointerHeld = true;
  inHudZone = isInHudZone(event.clientY);
  wake();
});
$('hud').addEventListener('input', () => wake());
for (const name of ['pointerup','pointercancel','blur']) {
  window.addEventListener(name, () => {
    if (pointerHeld) {
      pointerHeld = false;
      wake();
    }
  });
}
$('prompter').addEventListener('pointermove', event => {
  const nowInZone = isInHudZone(event.clientY);
  const zoneChanged = nowInZone !== inHudZone;
  inHudZone = nowInZone;
  if (nowInZone) {
    lastPointer = {x: event.clientX, y: event.clientY};
    wake();
    return;
  }
  if (zoneChanged) {
    lastPointer = {x: event.clientX, y: event.clientY};
    wake(120);
    return;
  }
  if (lastPointer && Math.hypot(event.clientX - lastPointer.x, event.clientY - lastPointer.y) < 4) return;
  lastPointer = {x: event.clientX, y: event.clientY};
  wake(220);
});
for (const name of ['pointerleave','mouseleave']) {
  document.documentElement.addEventListener(name, () => {
    inHudZone = false;
    sinkHud();
  });
}
$('prompter').addEventListener('pointerdown', event => {
  inHudZone = isInHudZone(event.clientY);
  wake();
});
$('prompter').addEventListener('wheel', event => {
  event.preventDefault();
  const amount = event.deltaY * (event.deltaMode ? 24 : 1);
  scroll.nudge(Math.max(-300, Math.min(300, amount)));
}, {passive:false});

const shortcuts = {
  ' ':'play', v:'mode', arrowup:'faster', arrowdown:'slower', '[':'smaller', ']':'larger',
  m:'mirror', r:'reset', d:'diagnostics', f:'full', escape:'exit'
};
window.addEventListener('keydown', event => {
  const key = event.key.toLowerCase();
  if (!presenting && key === 's' && (event.ctrlKey || event.metaKey)) {
    event.preventDefault();
    $('save').click();
    return;
  }
  if (key === 'escape') {
    micTest.stop();
    document.body.removeAttribute('data-drawer');
  }
  if (!presenting || event.altKey || event.metaKey || event.ctrlKey ||
      event.target?.matches?.('textarea,select,input:not([type=range]),[contenteditable]')) return;
  if (key === 'arrowleft' || key === 'arrowright') {
    event.preventDefault();
    scroll.nudge(prefs.size * prefs.line * (key === 'arrowleft' ? -1 : 1));
  } else if (Object.hasOwn(shortcuts, key)) {
    event.preventDefault();
    if (!event.repeat || ['arrowup','arrowdown','[',']'].includes(key)) $(shortcuts[key]).click();
  }
});
window.addEventListener('resize', () => presenting ? karaoke.scheduleMeasure() : updateRate());
window.addEventListener('pagehide', exit);
document.addEventListener('visibilitychange', () => {
  if (document.hidden && presenting && (playing || starting)) pause();
});
navigator.mediaDevices?.addEventListener('devicechange', () => microphones().catch(() => {}));

settings();
microphones().catch(() => {});
scriptLibrary(edited, notify).catch(error => notify(error.message));
api('health').then(health => {
  $('health').textContent = health.model_loaded ? 'Offline ready' : 'Manual only';
  $('health').classList.toggle('ok', health.model_loaded);
}).catch(() => $('health').textContent = 'Disconnected');
