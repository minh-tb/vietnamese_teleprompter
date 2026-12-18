export class KaraokeRenderer {
  constructor(track, onSeek, onLayout) {
    this.track = track;
    this.tokens = [];
    this.nodes = [];
    this.cursor = -1;
    this.active = null;
    this.onLayout = onLayout;
    this._measureRaf = 0;
    this.observer = new ResizeObserver(() => this.scheduleMeasure());
    this.observer.observe(track);
    track.addEventListener('click', event => {
      const word = event.target.closest('[data-index]');
      if (word) onSeek(Number(word.dataset.index) - 1);
    });
  }

  render(tokens) {
    this.tokens = tokens;
    this.cursor = -1;
    this.active = null;
    if (this._measureRaf && typeof cancelAnimationFrame === 'function') {
      cancelAnimationFrame(this._measureRaf);
    }
    this._measureRaf = 0;
    const fragment = document.createDocumentFragment();
    this.nodes = tokens.map((token, index) => {
      const node = document.createElement('span');
      node.textContent = token.raw;
      node.dataset.index = index;
      fragment.append(token.space, node);
      return node;
    });
    this.track.replaceChildren(fragment);
    this.update(-1, true);
    this.measure();
  }

  update(cursor, force = false) {
    const clamped = Math.max(-1, Math.min(cursor, this.nodes.length - 1));
    if (!force && this.cursor === clamped) return;
    const start = Math.min(this.cursor, clamped) + 1;
    const end = Math.max(this.cursor, clamped);
    for (let i = start; i <= end; i++) {
      this.nodes[i]?.classList.toggle('is-spoken', i <= clamped);
    }
    this.nodes[this.active]?.classList.remove('is-active');
    this.cursor = clamped;
    let next = clamped + 1;
    while (this.tokens[next]?.is_punctuation) next++;
    this.active = this.nodes[next] ? next : null;
    this.nodes[this.active]?.classList.add('is-active');
  }

  scheduleMeasure() {
    if (typeof requestAnimationFrame !== 'function') return this.measure();
    if (this._measureRaf) return;
    this._measureRaf = requestAnimationFrame(() => {
      this._measureRaf = 0;
      this.measure();
    });
  }

  measure() {
    if (this._measureRaf && typeof cancelAnimationFrame === 'function') {
      cancelAnimationFrame(this._measureRaf);
      this._measureRaf = 0;
    }
    if (!this.nodes.length || !this.track.offsetWidth) return;
    // Offsets are relative to the track, independent of its GPU transforms.
    this.offsets = this.nodes.map(node => node.offsetTop + node.offsetHeight / 2);
    this.lineIndex = new Int32Array(this.nodes.length);
    this.continuousOffsets = new Array(this.nodes.length);
    const fontPx = parseFloat(typeof getComputedStyle === 'function' ? getComputedStyle(this.track).fontSize : '')
      || this.nodes[0]?.offsetHeight || 16;
    const lineTol = Math.max(4, fontPx * 0.35);
    const lines = [];
    for (let i = 0; i < this.offsets.length; i++) {
      const y = this.offsets[i];
      if (!lines.length || Math.abs(y - lines[lines.length - 1].y) > lineTol) {
        lines.push({ y, start: i, end: i });
      } else {
        lines[lines.length - 1].end = i;
      }
    }
    for (let l = 0; l < lines.length; l++) {
      const { y, start, end } = lines[l];
      const nextY = l + 1 < lines.length ? lines[l + 1].y : y;
      const count = end - start + 1;
      for (let i = start; i <= end; i++) {
        this.lineIndex[i] = l;
        this.continuousOffsets[i] = y + ((i - start) / count) * (nextY - y);
      }
    }
    this.onLayout();
  }

  sameLine(a, b) {
    return a != null && b != null && this.lineIndex?.[a] === this.lineIndex?.[b];
  }

  firstOnLine(y) {
    if (!this.offsets?.length) return 0;
    let lo = 0, hi = this.offsets.length - 1;
    while (lo < hi) {
      const mid = (lo + hi) >> 1;
      if (this.offsets[mid] < y) lo = mid + 1;
      else hi = mid;
    }
    return lo;
  }
}
