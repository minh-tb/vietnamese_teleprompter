export class ScrollController {
  constructor(track) {
    this.track = track;
    this.min = this.max = this.virtualScrollY = this.velocity = this.target = 0;
    this.confirmedTarget = -Infinity;
    this.jog = this.nudgeSpeed = this.feed = 0;
    this.voiceSpeed = 1;
    this.damping = 200;
    this.playing = this.seeking = this.onScript = false;
    this._lastTransformY = null;
  }

  seek(y, immediate = false) {
    this.target = Math.max(this.min, Math.min(this.max, y));
    this.confirmedTarget = -Infinity;
    this.seeking = !immediate;
    this.nudgeSpeed = this.velocity = 0;
    if (immediate) {
      this.virtualScrollY = this.target;
      this.paint();
    }
  }

  nudge(pixels) {
    this.seeking = false;
    this.confirmedTarget = -Infinity;
    this.nudgeSpeed += pixels / .1;
  }

  step(seconds) {
    const dt = Math.min(.05, Math.max(0, seconds));
    const tracking = this.playing && this.mode === 'voice' && this.onScript;
    const catchingUp = this.playing && this.mode === 'voice' && !this.jog &&
      this.confirmedTarget > this.virtualScrollY + .05;
    const cruise = this.playing && this.mode === 'manual';
    if (!this.seeking && !tracking && !catchingUp && !this.jog && !cruise &&
        Math.abs(this.velocity) < 1e-4 && Math.abs(this.nudgeSpeed) < 1e-4) {
      this.velocity = this.nudgeSpeed = 0;
      return;
    }
    const dampingSec = Math.max(.05, (this.damping || 200) / 1000);
    const voiceScale = Math.max(.4, Math.min(2, Number.isFinite(this.voiceSpeed) ? this.voiceSpeed : 1));
    let y = this.virtualScrollY;
    if (this.seeking) {
      // Exact critically damped spring step for explicit click-seek / reset.
      const omega = 4.6 / dampingSec;
      const distance = y - this.target;
      const b = this.velocity + omega * distance;
      const decay = Math.exp(-omega * dt);
      y = this.target + (distance + b * dt) * decay;
      this.velocity = (this.velocity - omega * b * dt) * decay;
      if (Math.abs(y - this.target) < .25 && Math.abs(this.velocity) < 2) {
        this.seeking = false;
        y = this.target;
        this.velocity = 0;
      }
    } else if (tracking && !this.jog) {
      // Cinema-smooth monotonic velocity glide for Voice Follow.
      const lead = this.target + this.feed * .04 - y;
      const kp = Math.max(1.4, Math.min(2.6, .44 / dampingSec)) * voiceScale;
      const maxCatchup = Math.max(180, this.feed * 1.6 + 120, Math.max(0, lead) * 2.2) * voiceScale;
      const desiredSpeed = Math.min(maxCatchup, Math.max(0, this.feed * .72 * voiceScale + lead * kp));
      const tau = (desiredSpeed > this.velocity ? .22 : .26) / Math.sqrt(voiceScale);
      const delta = (desiredSpeed - this.velocity) * (1 - Math.exp(-dt / tau));
      y += desiredSpeed * dt - delta * tau;
      this.velocity += delta;
    } else if (catchingUp) {
      const gap = this.confirmedTarget - y;
      const kp = Math.max(1.6, Math.min(2.8, .48 / dampingSec)) * voiceScale;
      const maxCatchup = Math.max(180, gap * 2.2) * voiceScale;
      const desiredSpeed = Math.min(maxCatchup, gap * kp);
      const tau = (desiredSpeed > this.velocity ? .22 : .08) / Math.sqrt(voiceScale);
      const delta = (desiredSpeed - this.velocity) * (1 - Math.exp(-dt / tau));
      y += desiredSpeed * dt - delta * tau;
      this.velocity += delta;
      if (y >= this.confirmedTarget - .1) {
        y = this.confirmedTarget;
        this.velocity = 0;
      }
    } else {
      const speed = this.jog ? this.speed * this.jog : cruise ? this.speed : 0;
      const tau = this.mode === 'voice' && !this.jog ? .24 : dampingSec;
      const delta = (speed - this.velocity) * (1 - Math.exp(-dt / tau));
      y += speed * dt - delta * tau;
      this.velocity += delta;
    }
    const nudge = this.nudgeSpeed * (1 - Math.exp(-dt / .1));
    y += nudge * .1;
    this.nudgeSpeed -= nudge;
    if (y < this.min) {
      this.velocity = 0;
      if (this.nudgeSpeed < 0) this.nudgeSpeed = 0;
    } else if (y > this.max) {
      this.velocity = 0;
      if (this.nudgeSpeed > 0) this.nudgeSpeed = 0;
    }
    this.virtualScrollY = Math.max(this.min, Math.min(y, this.max));
    this.paint();
  }

  paint() {
    const yStr = (-this.virtualScrollY).toFixed(3);
    if (yStr === this._lastTransformY) return;
    this._lastTransformY = yStr;
    this.track.style.transform = 'translate3d(0, ' + yStr + 'px, 0)';
  }

  start(afterStep) {
    this.stop();
    let last = performance.now();
    const tick = now => {
      this.step((now - last) / 1000);
      last = now;
      afterStep(now);
      this.raf = requestAnimationFrame(tick);
    };
    this.raf = requestAnimationFrame(tick);
  }

  stop() {
    cancelAnimationFrame(this.raf);
    this.playing = this.seeking = this.onScript = false;
    this.confirmedTarget = -Infinity;
    this.jog = this.velocity = this.nudgeSpeed = this.feed = 0;
    this._lastTransformY = null;
  }
}
