// Optional developer checks. The installed app itself needs no Node runtime.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { SpeechClient } from '../frontend/js/speech_client.js';

test('studio meter uses signed PCM16 RMS and the same 0.004 VAD threshold as Voice Follow', async () => {
  const { pcmLevel } = await import('../frontend/js/mic_test.js');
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
