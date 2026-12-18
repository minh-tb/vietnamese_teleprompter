// Optional developer checks. The installed app itself needs no Node runtime.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { SpeechClient } from '../frontend/js/speech_client.js';

test('studio meter uses signed PCM16 RMS and the same 0.004 VAD threshold as Voice Follow', async () => {
  const { pcmLevel } = await import('../frontend/js/mic_test.js');
  assert.deepEqual(pcmLevel(new ArrayBuffer(0)), {rms:0, speech:false});
  const frame = new Int16Array(512);
  assert.deepEqual(pcmLevel(frame.buffer), {rms:0, speech:false});
  frame.fill(131);
  assert.equal(pcmLevel(frame.buffer).speech, false);
  frame.fill(-132);
  assert.equal(pcmLevel(frame.buffer).speech, true);
  frame.fill(0);
  frame.fill(-32768, 0, 128);
  assert.deepEqual(pcmLevel(frame.buffer), {rms:.5, speech:true});
});

test('extra acknowledgements and control errors cannot block later updates', t => {
  const { WebSocket: originalSocket, window: originalWindow } = globalThis;
  globalThis.window = {location:{protocol:'http:', host:'localhost'}};
  globalThis.WebSocket = class {
    static OPEN = 1;
    readyState = 1;
    send() {}
    close() {}
  };
  const cursors = [], errors = [];
  const client = new SpeechClient(msg => cursors.push(msg.cursor_index), () => {}, e => errors.push(e));
  t.after(() => {
    client.close();
    globalThis.WebSocket = originalSocket;
    globalThis.window = originalWindow;
  });
  client.connect('Xin chào');
  const receive = msg => client.ws.onmessage({data:JSON.stringify(msg)});
  const align = (cursor_index, ack) => receive({type:'alignment', cursor_index, ack});
  client.control('seek_token', {index:0});
  align(-1);
  assert.deepEqual(cursors, []);
  align(0, 'seek_token');
  align(0, 'seek_token');
  align(1);
  assert.equal(cursors.at(-1), 1);
  client.control('reset');
  client.control('seek_token', {index:0});
  receive({type:'error', message:'Rejected control'});
  align(2);
  assert.deepEqual(errors, ['Rejected control']);
  assert.equal(cursors.at(-1), 2);
});

test('worklet downsampling preserves timing, signed amplitude and frame size', async () => {
  let Processor;
  globalThis.AudioWorkletProcessor = class { port = {}; };
  globalThis.registerProcessor = (_, Class) => { Processor = Class; };
  await import('../frontend/js/pcm-processor.js');
  for (const rate of [44100, 48000, 96000]) {
    globalThis.sampleRate = rate;
    const processor = new Processor();
    const frames = [];
    processor.port.postMessage = data => frames.push(data);
    const output = new Float32Array(128);
    for (let i = 0; i < rate; i += 128) {
      processor.process([[new Float32Array(Math.min(128, rate - i)).fill(-.5)]], [[output]]);
      assert.ok(output.every(sample => sample === 0));
    }
    assert.equal(frames.length, 62);
    for (const frame of frames) {
      assert.equal(frame.byteLength, 512);
      assert.ok(new Int16Array(frame).every(s => Math.abs(s + 16384) <= 1));
    }
  }
});

test('manual cruise is frame-rate independent and stops smoothly', async () => {
  const { ScrollController } = await import('../frontend/js/scroll_controller.js');
  for (const fps of [60, 120]) {
    const sc = new ScrollController({style:{}});
    Object.assign(sc, {playing:true, mode:'manual', speed:100, damping:200, max:3000});
    for (let i = 0; i < fps * 2; i++) sc.step(1/fps);
    assert.ok(sc.virtualScrollY > 175 && sc.virtualScrollY < 185);
    sc.playing = false;
    for (let i = 0; i < fps * 2; i++) sc.step(1/fps);
    assert.ok(Math.abs(sc.virtualScrollY - 200) < 1);
    sc.jog = -3;
    sc.step(10);
    assert.ok(sc.virtualScrollY < 200 && sc.virtualScrollY > 185);
  }
});

test('voice glide moves forward smoothly, ignores tiny backward jitter, brakes softly and seeks cleanly', async () => {
  const { ScrollController } = await import('../frontend/js/scroll_controller.js');
  const sc = new ScrollController({style:{}});
  Object.assign(sc, {playing:true, mode:'voice', damping:220, max:2000, target:400, feed:180, onScript:true});
  for (let i = 0; i < 15; i++) sc.step(1/60);
  const moved = sc.virtualScrollY;
  assert.ok(moved > 40 && moved < 350);
  // Small backward target jitter during active voice tracking must not jerk scroll backward.
  sc.target = moved - 40;
  sc.step(1/60);
  assert.ok(sc.virtualScrollY >= moved);
  // Off-script pause brakes gently (~240ms tau) and settles cleanly.
  sc.onScript = false;
  sc.target = 900;
  for (let i = 0; i < 6; i++) sc.step(1/60);
  const coasting = sc.velocity;
  assert.ok(coasting > 10);
  for (let i = 0; i < 90; i++) sc.step(1/60);
  assert.ok(sc.virtualScrollY < 600 && Math.abs(sc.velocity) < 2);
  // Explicit click-seek still moves sharply to any target (including upward).
  sc.playing = false;
  sc.seek(200);
  for (let i = 0; i < 90; i++) sc.step(1/60);
  assert.ok(Math.abs(sc.virtualScrollY - 200) < 1);
});

test('SpeechClient capture toggles noiseSuppression and autoGainControl for rawMic', async t => {
  const seen = [];
  const origNav = globalThis.navigator;
  const origWin = globalThis.window;
  const origCtx = globalThis.AudioContext;
  const origWorklet = globalThis.AudioWorkletNode;
  const sink = { gain: { value: 1 }, connect() {}, disconnect() {} };
  const source = { connect() {}, disconnect() {} };
  const track = { label: 'Studio Mic', stop() {}, onended: null };
  const stream = { getAudioTracks: () => [track], getTracks: () => [track] };
  Object.defineProperty(globalThis, 'navigator', {
    configurable: true,
    value: { mediaDevices: { getUserMedia: async c => { seen.push(c); return stream; } } }
  });
  globalThis.AudioContext = class {
    state = 'running';
    destination = {};
    audioWorklet = { addModule: async () => {} };
    async resume() {}
    async close() {}
    createMediaStreamSource() { return source; }
    createGain() { return sink; }
  };
  globalThis.AudioWorkletNode = class {
    port = { onmessage: null, close() {} };
    connect() {}
    disconnect() {}
  };
  globalThis.window = { AudioWorkletNode: globalThis.AudioWorkletNode };
  const client = new SpeechClient(() => {}, () => {}, () => {});
  t.after(() => {
    client.close();
    Object.defineProperty(globalThis, 'navigator', { configurable: true, value: origNav });
    globalThis.window = origWin;
    globalThis.AudioContext = origCtx;
    globalThis.AudioWorkletNode = origWorklet;
  });
  await client.capture('', () => {});
  await client.capture('', () => {}, { rawMic: true });
  assert.deepEqual(seen[0], {
    audio: { channelCount: 1, echoCancellation: false, noiseSuppression: true, autoGainControl: true },
    video: false
  });
  assert.deepEqual(seen[1], {
    audio: { channelCount: 1, echoCancellation: false, noiseSuppression: false, autoGainControl: false },
    video: false
  });
});

test('ScrollController deduplicates idle paints, resets momentum on stop, clamps boundaries and guards zero damping', async () => {
  const { ScrollController } = await import('../frontend/js/scroll_controller.js');
  let writes = 0;
  const track = { style: { set transform(v) { writes++; this._t = v; }, get transform() { return this._t; } } };
  const sc = new ScrollController(track);
  sc.max = 500;
  sc.damping = 0;
  sc.seek(100, true);
  assert.equal(writes, 1);
  // Idle steps should neither mutate DOM style nor divide by zero.
  for (let i = 0; i < 10; i++) sc.step(1 / 60);
  assert.equal(writes, 1);
  assert.ok(Number.isFinite(sc.virtualScrollY));
  // Boundary nudge clamping prevents residual outward nudgeSpeed.
  sc.seek(0, true);
  sc.nudge(-200);
  sc.step(1 / 60);
  assert.equal(sc.virtualScrollY, 0);
  assert.equal(sc.nudgeSpeed, 0);
  // stop() resets momentum and transform cache.
  globalThis.cancelAnimationFrame = () => {};
  sc.velocity = 120;
  sc.nudgeSpeed = 50;
  sc.seeking = true;
  sc.stop();
  assert.equal(sc.velocity, 0);
  assert.equal(sc.nudgeSpeed, 0);
  assert.equal(sc.seeking, false);
  assert.equal(sc._lastTransformY, null);
});

test('KaraokeRenderer clamps cursor, avoids no-op updates, and uses font-scaled line tolerance', async () => {
  const origResizeObserver = globalThis.ResizeObserver;
  globalThis.ResizeObserver = class { observe() {} disconnect() {} };
  try {
    const { KaraokeRenderer } = await import('../frontend/js/karaoke_renderer.js');
    const makeClassList = () => {
      const set = new Set();
      return {
        add: c => set.add(c),
        remove: c => set.delete(c),
        toggle: (c, force) => (force ? set.add(c) : set.delete(c)),
        has: c => set.has(c)
      };
    };
    const track = { offsetWidth: 800, addEventListener() {} };
    let layouts = 0;
    const kr = new KaraokeRenderer(track, () => {}, () => layouts++);
    kr.tokens = [{ is_punctuation: false }, { is_punctuation: false }];
    kr.nodes = [
      { classList: makeClassList(), offsetTop: 0, offsetHeight: 200 },
      { classList: makeClassList(), offsetTop: 12, offsetHeight: 200 }
    ];
    kr.update(99);
    assert.equal(kr.cursor, 1);
    assert.equal(kr.active, null);
    // Repeated update to end-of-script is a no-op.
    kr.update(99);
    assert.equal(kr.cursor, 1);
    // 12px vertical baseline difference at 200px height stays on the same line (lineTol=70).
    kr.measure();
    assert.equal(layouts, 1);
    assert.equal(kr.sameLine(0, 1), true);
    assert.equal(kr.firstOnLine(50), 0);
  } finally {
    globalThis.ResizeObserver = origResizeObserver;
  }
});

test('SpeechClient closes leaked AudioContext on capture failure and suppresses 1011 duplicate error', async t => {
  const origNav = globalThis.navigator;
  const origWin = globalThis.window;
  const origCtx = globalThis.AudioContext;
  const origWs = globalThis.WebSocket;
  let closedContexts = 0;
  Object.defineProperty(globalThis, 'navigator', {
    configurable: true,
    value: { mediaDevices: { getUserMedia: async () => { throw new DOMException('Denied', 'NotAllowedError'); } } }
  });
  globalThis.AudioContext = class {
    async resume() {}
    async close() { closedContexts++; }
  };
  globalThis.window = { location: { protocol: 'http:', host: 'localhost' }, AudioWorkletNode: class {} };
  globalThis.WebSocket = class {
    static OPEN = 1;
    static CLOSING = 2;
    readyState = 1;
    send() {}
    close() {}
  };
  const errors = [];
  const client = new SpeechClient(() => {}, () => {}, e => errors.push(e));
  t.after(() => {
    client.close();
    Object.defineProperty(globalThis, 'navigator', { configurable: true, value: origNav });
    globalThis.window = origWin;
    globalThis.AudioContext = origCtx;
    globalThis.WebSocket = origWs;
  });
  await assert.rejects(() => client.capture('', () => {}), { name: 'NotAllowedError' });
  assert.equal(closedContexts, 1);

  client.connect('Xin chào');
  client.ws.onmessage({ data: JSON.stringify({ type: 'error', message: 'Model unavailable' }) });
  client.ws.onclose({ code: 1011 });
  assert.deepEqual(errors, ['Model unavailable']);
});

test('ScrollController glides to confirmedTarget during brief onScript=false dips without overshooting', async () => {
  const { ScrollController } = await import('../frontend/js/scroll_controller.js');
  const sc = new ScrollController({style:{}});
  Object.assign(sc, {playing:true, mode:'voice', damping:220, max:5000, target:1305, confirmedTarget:1305, onScript:false});
  // Simulate 1.5s of frames with onScript=false at giant 300px font (3 lines = 1305px).
  for (let i = 0; i < 90; i++) sc.step(1/60);
  assert.ok(sc.virtualScrollY > 1200 && sc.virtualScrollY <= 1305);
  // Nudge cancels confirmedTarget immediately.
  sc.nudge(-100);
  assert.equal(sc.confirmedTarget, -Infinity);
  // Stop resets confirmedTarget.
  globalThis.cancelAnimationFrame = () => {};
  sc.confirmedTarget = 2000;
  sc.stop();
  assert.equal(sc.confirmedTarget, -Infinity);
});

test('SpeechClient attaches onstatechange to auto-resume suspended AudioContext and clears it on release', async t => {
  const origNav = globalThis.navigator;
  const origWin = globalThis.window;
  const origCtx = globalThis.AudioContext;
  const origWorklet = globalThis.AudioWorkletNode;
  const sink = { gain: { value: 1 }, connect() {}, disconnect() {} };
  const source = { connect() {}, disconnect() {} };
  const track = { label: 'Edge Mic', stop() {}, onended: null };
  const stream = { getAudioTracks: () => [track], getTracks: () => [track] };
  let lastCtx = null;
  let resumeCalls = 0;
  Object.defineProperty(globalThis, 'navigator', {
    configurable: true,
    value: { mediaDevices: { getUserMedia: async () => stream } }
  });
  globalThis.AudioContext = class {
    state = 'running';
    destination = {};
    onstatechange = null;
    audioWorklet = { addModule: async () => {} };
    constructor() { lastCtx = this; }
    async resume() { resumeCalls++; this.state = 'running'; }
    async close() { this.state = 'closed'; }
    createMediaStreamSource() { return source; }
    createGain() { return sink; }
  };
  globalThis.AudioWorkletNode = class {
    port = { onmessage: null, close() {} };
    connect() {}
    disconnect() {}
  };
  globalThis.window = { AudioWorkletNode: globalThis.AudioWorkletNode };
  const client = new SpeechClient(() => {}, () => {}, () => {});
  t.after(() => {
    client.close();
    Object.defineProperty(globalThis, 'navigator', { configurable: true, value: origNav });
    globalThis.window = origWin;
    globalThis.AudioContext = origCtx;
    globalThis.AudioWorkletNode = origWorklet;
  });
  await client.capture('', () => {});
  assert.equal(typeof lastCtx.onstatechange, 'function');
  const before = resumeCalls;
  lastCtx.state = 'suspended';
  lastCtx.onstatechange();
  assert.equal(resumeCalls, before + 1);
  client.release();
  assert.equal(lastCtx.onstatechange, null);
});

test('ScrollController voiceSpeed scales Voice Follow speed without overshooting confirmedTarget', async () => {
  const { ScrollController } = await import('../frontend/js/scroll_controller.js');
  const run = voiceSpeed => {
    const sc = new ScrollController({style:{}});
    Object.assign(sc, {playing:true, mode:'voice', voiceSpeed, damping:220, max:5000, target:800, confirmedTarget:800, onScript:true, feed:120});
    for (let i = 0; i < 30; i++) sc.step(1/60);
    return sc.virtualScrollY;
  };
  const slow = run(0.5), normal = run(1.0), fast = run(1.5);
  assert.ok(slow < normal && normal < fast);
  const scCatch = new ScrollController({style:{}});
  Object.assign(scCatch, {playing:true, mode:'voice', voiceSpeed:2.0, damping:220, max:5000, target:600, confirmedTarget:600, onScript:false});
  for (let i = 0; i < 120; i++) scCatch.step(1/60);
  assert.ok(scCatch.virtualScrollY <= 600);
});
