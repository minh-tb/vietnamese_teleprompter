"""Optional live checks. Run with Playwright and Chrome against start.bat --no-browser."""

import os
import re

from playwright.sync_api import expect, sync_playwright


# Replace the input device with an oscillator in a disposable browser context.
# This exercises the actual AudioWorklet, WebSocket, ASR, VAD and teardown.
SYNTHETIC_MIC = """
// Observe real Web Audio connections without keeping the input source alive.
const connect = AudioNode.prototype.connect;
const disconnect = AudioNode.prototype.disconnect;
const resume = AudioContext.prototype.resume;
const edges = new WeakMap();
const disconnected = new WeakSet();
AudioNode.prototype.connect = function(target, ...args) {
    const result = connect.call(this, target, ...args);
    edges.set(this, target);
    if (target === this.context.destination) {
        const meter = this.context.createAnalyser();
        connect.call(this, meter);
        window.outputProbe = {sink: this, meter};
    }
    return result;
};
AudioNode.prototype.disconnect = function(...args) {
    disconnected.add(this);
    return disconnect.apply(this, args);
};
AudioContext.prototype.resume = function() {
    if (window.outputProbe?.sink.context === this) window.outputProbe.resumed = true;
    return resume.call(this);
};
const source = AudioContext.prototype.createMediaStreamSource;
AudioContext.prototype.createMediaStreamSource = function(stream) {
    const node = source.call(this, stream);
    window.inputNode = new WeakRef(node);
    return node;
};
window.checkOutput = () => {
    const input = window.inputNode.deref();
    const processor = edges.get(input);
    const {sink, meter, resumed} = window.outputProbe;
    const samples = new Float32Array(meter.fftSize);
    meter.getFloatTimeDomainData(samples);
    return processor instanceof AudioWorkletNode && processor.numberOfInputs === 1 &&
        processor.numberOfOutputs === 1 && edges.get(processor) === sink &&
        sink instanceof GainNode && sink.gain.value === 0 && resumed &&
        sink.context.state === 'running' && samples.every(value => value === 0);
};
window.released = () => {
    const input = window.inputNode.deref();
    const {sink} = window.outputProbe;
    return window.testTrack.readyState === 'ended' && sink.context.state === 'closed' &&
        disconnected.has(sink) && (!input || (disconnected.has(input) && disconnected.has(edges.get(input))));
};
Object.defineProperty(navigator.mediaDevices, 'enumerateDevices', {value: async () => [
    {kind:'audioinput', deviceId:'usb-test', label:'Test USB microphone'}
]});
Object.defineProperty(navigator.mediaDevices, 'getUserMedia', {value: async constraints => {
    window.requested = constraints;
    if (window.denyMic) throw new DOMException('Permission denied', 'NotAllowedError');
    const ctx = new AudioContext();
    const tone = ctx.createOscillator();
    const gain = window.testGain = ctx.createGain();
    gain.gain.value = .008;  // Sine wave RMS ~0.0057, representative of a quiet mic.
    const dest = ctx.createMediaStreamDestination();
    tone.connect(gain).connect(dest);
    tone.start();
    window.testTrack = dest.stream.getAudioTracks()[0];
    Object.defineProperty(window.testTrack, 'label', {value:'Test USB microphone'});
    return dest.stream;
}});
"""


def midpoint(locator):
    box = locator.bounding_box()
    return box["y"] + box["height"] / 2


def check_studio_mic(page):
    button = page.get_by_role("button", name="Test Microphone", exact=True)
    stop = page.get_by_role("button", name="Stop Test", exact=True)
    expect(button).to_be_visible()
    assert page.evaluate("!window.requested")
    page.click("#new")
    expect(page.locator("#start")).to_be_disabled()
    page.select_option("#device", "usb-test")
    button.click()
    expect(stop).to_be_visible()
    expect(page.locator("#test-label")).to_have_text("Test USB microphone")
    expect(page.locator("#test-state")).to_have_text("running")
    vad = page.locator("#test-vad")
    expect(vad).to_have_text("Speech")
    assert page.evaluate("requested.audio.deviceId.exact === 'usb-test' && requested.video === false")
    assert page.evaluate("window.checkOutput()")
    count = int(page.locator("#test-frames").inner_text())
    assert count > 0
    assert .004 < float(page.locator("#test-rms").inner_text()) < .007
    page.evaluate("window.testGain.gain.value = 0")
    expect(vad).to_have_text("Quiet")
    expect(page.locator("#test-rms")).to_have_text("0.0000")
    expect(page.locator("#test-hint")).to_contain_text("No input signal")
    assert int(page.locator("#test-frames").inner_text()) > count
    page.evaluate("window.testGain.gain.value = .008")
    expect(vad).to_have_text("Speech")
    expect(page.locator("#test-hint")).to_contain_text("Audio stays in this tab")
    stop.click()
    page.wait_for_function("window.released()", timeout=3000)
    expect(page.locator("#test-results")).to_be_hidden()

    page.evaluate("window.denyMic = true")
    button.click()
    expect(page.locator("#test-error")).to_contain_text("permission")
    expect(button).to_be_enabled()
    page.evaluate("window.denyMic = false")
    button.click()
    expect(vad).to_have_text("Speech")
    expect(page.locator("#test-error")).to_be_hidden()
    page.select_option("#device", "")
    page.wait_for_function("window.released()", timeout=3000)
    expect(button).to_be_visible()


def check(page):
    sizes = []
    connections = []

    def observe_frame(data):
        if isinstance(data, bytes):
            sizes.append(len(data))

    def observe_socket(socket):
        connections.append(socket.url)
        socket.on("framesent", observe_frame)

    page.on("websocket", observe_socket)
    page.add_init_script(SYNTHETIC_MIC)
    page.goto(os.getenv("CUE_TEST_URL", "http://127.0.0.1:8765/"))
    button = page.locator
    expect(button("#health")).to_contain_text("Offline ready")
    page.wait_for_timeout(300)
    assert page.evaluate("""getComputedStyle(document.querySelector('#voice')).backgroundColor !==
        getComputedStyle(document.querySelector('#manual')).backgroundColor""")
    check_studio_mic(page)
    assert not connections and not sizes
    page.click("#manual")
    for field, values in [("size", [18, 400, 64]), ("speed", [5, 650, 120])]:
        for value in values:
            page.fill("#" + field + "-value", str(value))
            page.keyboard.press("Enter")
            expect(button("#" + field)).to_have_value(str(value))
    page.reload()
    expect(button("#manual")).to_have_attribute("aria-pressed", "true")
    expect(button("#speed")).to_have_value("120")
    expect(button("#words")).to_contain_text("words")
    page.click("#new")
    page.fill("#text", "Xin chào các bạn, chào mừng đến với phòng thu của chúng tôi!\n\n"
                       "Hôm nay, chúng ta sẽ cùng khám phá cách kể một câu chuyện thật tự nhiên. " * 4)
    expect(button("#start")).to_be_enabled()
    assert abs(midpoint(button("#sample .markers")) - midpoint(button("#excerpt .is-active"))) < 4
    page.click("#start")
    timer = button("#hud #elapsed")
    expect(timer).to_have_text("0:00")
    expect(button("#debug-card")).to_be_hidden()
    page.keyboard.press("d")
    expect(button("#vad")).to_have_text("Mic off (press Space)")
    expect(button("#rms")).to_be_hidden()
    expect(button("#segment")).to_contain_text("segment 1")
    expect(button("#rtt")).not_to_contain_text("—")
    page.click('[data-index="15"]')
    page.wait_for_timeout(720)
    expect(button(".copy#track .is-active")).to_have_attribute("data-index", "15")
    assert button("#track .is-spoken").count() == 15
    page.keyboard.press("m")
    page.click("#mirrorV")
    assert page.evaluate("getComputedStyle(document.querySelector('#stage')).transform") == "matrix(-1, 0, 0, -1, 0, 0)"
    for selector in ["#hud", "#countdown", "#debug-card", "#prompter .markers"]:
        assert button(selector).evaluate("e => new DOMMatrix(getComputedStyle(e).transform === 'none' ? '' : getComputedStyle(e).transform).a === 1")
    assert abs(midpoint(button("#prompter .markers")) - midpoint(button("#track .is-active"))) < 4
    page.click("#mirrorV")
    page.keyboard.press("m")
    page.keyboard.press("r")
    page.wait_for_timeout(700)
    page.keyboard.press("Space")
    page.wait_for_timeout(1100)
    expect(button("#vad")).to_have_text("Mic off (press Space)")
    assert button("#track .is-spoken").count() > 0
    page.keyboard.press("Space")
    expect(timer).to_have_text("0:01")
    page.wait_for_timeout(1050)
    assert timer.inner_text() == "0:01"
    page.keyboard.press("Space")
    expect(timer).to_have_text("0:02")
    assert button("#hud").evaluate("e => !e.classList.contains('quiet')")
    page.mouse.move(400, 300)
    page.wait_for_timeout(350)
    assert button("#hud").evaluate("e => e.classList.contains('quiet')")
    page.mouse.move(400, 860)
    assert button("#hud").evaluate("e => !e.classList.contains('quiet')")
    page.keyboard.press("r")
    expect(timer).to_have_text("0:00")
    page.keyboard.press("Space")
    assert page.evaluate("!window.requested")
    assert not sizes
    jog = button("#jog").bounding_box()
    page.mouse.move(jog["x"] + 3, jog["y"] + jog["height"] / 2)
    page.mouse.down()
    assert float(button("#jog").input_value()) < -2
    page.mouse.up()
    expect(button("#jog")).to_have_value("0")
    page.keyboard.press("v")
    page.keyboard.press("Space")
    expect(button("#vad")).to_contain_text("Speech")
    mic = button("#mic-status")
    expect(mic).to_have_text(re.compile(r"Mic: Test USB microphone · running · [1-9]\d* frames"))
    first_count = int(mic.inner_text().split()[-2])
    page.request_gc()
    page.wait_for_function("""n => Number(document.querySelector('#mic-status').textContent
        .split(' ').at(-2)) > n + 3""", arg=first_count, timeout=3000)
    assert page.evaluate("window.checkOutput()"), "Expected running, muted worklet graph"
    assert page.evaluate("document.querySelector('#rms').value > 0.004")
    assert page.evaluate("window.requested.video === false && window.testTrack.readyState === 'live'")
    assert sizes and set(sizes) == {512}
    page.keyboard.press("Space")
    expect(button("#vad")).to_have_text("Mic off (press Space)")
    expect(mic).to_be_hidden()
    expect(button("#rms")).to_be_hidden()
    page.wait_for_function("window.released()", timeout=3000)
    page.wait_for_timeout(100)
    paused_count = len(sizes)
    page.wait_for_timeout(260)
    assert len(sizes) == paused_count
    page.keyboard.press("Space")
    expect(button("#vad")).to_contain_text("Speech")
    expect(timer).to_have_text("0:01")
    page.keyboard.press("Escape")
    expect(button("#studio")).to_be_visible()
    page.wait_for_function("window.released()", timeout=3000)
    page.select_option("#delay", "3")
    page.click("#test-mic")
    expect(button("#test-vad")).to_have_text("Speech")
    page.click("#start")
    page.wait_for_function("window.released()", timeout=3000)
    expect(timer).to_have_text("0:00")
    page.keyboard.press("Space")
    expect(button("#countdown")).to_have_text("3")
    waiting_count = len(sizes)
    page.wait_for_timeout(1100)
    assert timer.inner_text() == "0:00"
    assert len(sizes) == waiting_count
    page.keyboard.press("Escape")
    expect(button("#studio")).to_be_visible()
    page.wait_for_function("window.released()", timeout=3000)
    page.set_viewport_size({"width": 390, "height": 844})
    page.click("#open-settings")
    expect(button("#settings")).to_be_visible()
    page.click("#test-mic")
    expect(button("#test-vad")).to_have_text("Speech")
    page.click("#close-settings")
    page.wait_for_function("window.released()", timeout=3000)
    page.click("#open-library")
    expect(button("#library")).to_be_visible()
    # Accept the prompt to replace our own in-memory test draft.
    page.once("dialog", lambda dialog: dialog.accept())
    page.set_input_files("#file", {"name": "Đọc.md", "mimeType": "text/markdown",
                                  "buffer": "Xin chào 2026".encode()})
    expect(button("#title")).to_have_value("Đọc")
    expect(button("#words")).to_have_text("3 words")
    page.click("#open-library")
    with page.expect_download() as download:
        page.click("#export")
    assert download.value.suggested_filename == "Đọc.txt"
    assert download.value.path().read_text(encoding="utf-8") == "Xin chào 2026"


if __name__ == "__main__":
    with sync_playwright() as runner:
        browser = runner.chromium.launch(channel="chrome", headless=True)
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        errors = []
        page.on("pageerror", lambda exc: errors.append(str(exc)))
        check(page)
        assert not errors, errors
        browser.close()
        print("Live studio and prompter checks passed")
