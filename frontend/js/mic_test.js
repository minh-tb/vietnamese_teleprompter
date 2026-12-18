// Match the server's RMS calculation and speech threshold on the worklet PCM.
export function pcmLevel(buffer) {
  const samples = new Int16Array(buffer);
  const n = samples.length;
  if (!n) return {rms: 0, speech: false};
  let energy = 0;
  for (let i = 0; i < n; i++) energy += samples[i] * samples[i];
  const rms = Math.sqrt(energy / n) / 32768;
  return {rms, speech: rms >= .004};
}

const $ = id => document.getElementById(id);

export function studioMicTest(client, refreshDevices) {
  const button = $('test-mic');
  let run = null;

  function toggle(active) {
    button.setAttribute('aria-expanded', String(active));
    button.querySelector('span').textContent = active ? 'Stop Test' : 'Test Microphone';
    $('test-results').hidden = !active;
  }

  function stop(error = '') {
    if (run) {
      clearInterval(run.timer);
      run = null;
      client.release();
      toggle(false);
    }
    $('test-error').textContent = error;
    $('test-error').hidden = !error;
  }

  function render() {
    const {label, state} = client.captureStatus;
    const stalled = performance.now() - run.lastFrame > 1000;
    const level = !stalled && run.level;
    $('test-label').textContent = run.ready ? label : 'Opening microphone…';
    $('test-state').textContent = state;
    $('test-frames').textContent = run.frames;
    $('test-level').value = level ? level.rms : 0;
    $('test-rms').textContent = level ? level.rms.toFixed(4) : '—';
    $('test-vad').textContent = !level ? 'Waiting' : level.speech ? 'Speech' : 'Quiet';
    $('test-vad').classList.toggle('live', Boolean(level?.speech));
    let hint = 'Speak normally. Audio stays in this tab.';
    if (!run.ready) hint = 'Allow microphone access if prompted.';
    else if (stalled) hint = 'No PCM frames arriving. Check the input device and retry.';
    else if (performance.now() - run.lastSignal > 2000) hint = 'No input signal. Check mute and system microphone settings.';
    $('test-hint').textContent = hint;
  }

  async function start() {
    stop();
    const now = performance.now();
    const current = run = {frames:0, ready:false, lastFrame:now, lastSignal:now};
    toggle(true);
    current.timer = setInterval(render, 100);
    try {
      const open = client.capture($('device').value, buffer => {
        current.frames++;
        current.level = pcmLevel(buffer);
        current.lastFrame = performance.now();
        if (current.level.rms > 0) current.lastSignal = current.lastFrame;
      }, {rawMic: Boolean($('rawMic')?.checked)});
      render();
      await open;
      if (run !== current) return;
      current.ready = true;
      current.lastFrame = current.lastSignal = performance.now();
      render();
      refreshDevices().catch(() => {});
    } catch (error) {
      if (run !== current) return;
      const messages = {
        NotAllowedError:'Microphone permission denied. Check browser and system microphone permissions.',
        NotFoundError:'No microphone found. Connect an input device and try again.',
        OverconstrainedError:'That microphone is unavailable. Select another device.',
        NotReadableError:'Cannot open the microphone. Check whether another app is using it.'
      };
      stop(messages[error.name] || error.message);
    }
  }

  button.onclick = () => run ? stop() : start();
  // Also release the device if a narrow screen hides the settings drawer.
  new ResizeObserver(() => {
    if (run && !button.getClientRects().length) stop();
  }).observe(button);
  window.addEventListener('pagehide', () => stop());
  document.addEventListener('visibilitychange', () => {
    if (document.hidden) stop();
  });
  return {stop, get active() { return Boolean(run); }};
}
