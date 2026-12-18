export class ScrollController {
  constructor(track) {
    this.track = track;
    this.min = this.max = this.virtualScrollY = this.velocity = this.target = 0;
    this.jog = this.nudgeSpeed = this.feed = 0;
    this.damping = 200;
    this.playing = this.seeking = this.onScript = false;
  }

  seek(y, immediate = false) {
    this.target = Math.max(this.min, Math.min(this.max, y));
    this.seeking = !immediate;
    this.nudgeSpeed = this.velocity = 0;
    if (immediate) {
      this.virtualScrollY = this.target;
      this.paint();
    }
  }

  nudge(pixels) {
    this.seeking = false;
    this.nudgeSpeed += pixels / .1;
  }

  step(seconds) {
    const dt = Math.min(.05, Math.max(0, seconds));
    const tracking = this.playing && this.mode === 'voice' && this.onScript;
    let y = this.virtualScrollY;
    if (this.seeking) {
      // Exact critically damped spring step for explicit click-seek / reset.
      const omega = 4.6 / (this.damping / 1000);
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
      const target = Math.max(y, this.target + this.feed * .18);
      const kp = Math.max(2.2, Math.min(4.2, 0.7 / (this.damping / 1000)));
      const maxCatchup = Math.max(240, this.feed * 2.4 + 180);
      const desiredSpeed = Math.min(maxCatchup, Math.max(0, this.feed * 0.85 + (target - y) * kp));
      const tau = desiredSpeed > this.velocity ? .16 : .22;
      const delta = (desiredSpeed - this.velocity) * (1 - Math.exp(-dt / tau));
      y += desiredSpeed * dt - delta * tau;
      this.velocity += delta;
    } else {
      const cruise = this.playing && this.mode === 'manual';
      const speed = this.jog ? this.speed * this.jog : cruise ? this.speed : 0;
      const tau = this.mode === 'voice' && !this.jog ? .24 : this.damping / 1000;
      const delta = (speed - this.velocity) * (1 - Math.exp(-dt / tau));
      y += speed * dt - delta * tau;
      this.velocity += delta;
    }
    const nudge = this.nudgeSpeed * (1 - Math.exp(-dt / .1));
    y += nudge * .1;
    this.nudgeSpeed -= nudge;
    if (y < this.min || y > this.max) this.velocity = 0;
    this.virtualScrollY = Math.max(this.min, Math.min(y, this.max));
    this.paint();
  }

  paint() {
    this.track.style.transform = 'translate3d(0, ' + (-this.virtualScrollY).toFixed(3) + 'px, 0)';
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
    this.playing = this.onScript = false;
    this.jog = 0;
  }
}
