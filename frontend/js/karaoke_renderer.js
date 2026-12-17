export class KaraokeRenderer {
  constructor(track, onSeek, onLayout) {
    this.track = track;
    this.tokens = [];
    this.nodes = [];
    this.cursor = -1;
    this.active = null;
    this.onLayout = onLayout;
    this.observer = new ResizeObserver(() => this.measure());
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
    const fragment = document.createDocumentFragment();
    this.nodes = tokens.map((token, index) => {
      const node = document.createElement('span');
      node.textContent = token.raw;
      node.dataset.index = index;
      fragment.append(token.space, node);
      return node;
    });
    this.track.replaceChildren(fragment);
    this.update(-1);
    this.measure();
  }

  update(cursor) {
    if (this.cursor === cursor && this.active !== null) return;
    const start = Math.min(this.cursor, cursor) + 1;
    const end = Math.max(this.cursor, cursor);
    for (let i = start; i <= end; i++) {
      this.nodes[i].classList.toggle('is-spoken', i <= cursor);
    }
    this.nodes[this.active]?.classList.remove('is-active');
    this.cursor = cursor;
    let next = cursor + 1;
    while (this.tokens[next]?.is_punctuation) next++;
    this.active = this.nodes[next] ? next : null;
    this.nodes[this.active]?.classList.add('is-active');
  }

  measure() {
    if (!this.nodes.length || !this.track.offsetWidth) return;
    // Offsets are relative to the track, independent of its GPU transforms.
    this.offsets = this.nodes.map(node => node.offsetTop + node.offsetHeight / 2);
    this.onLayout();
  }

  firstOnLine(y) {
    let lo = 0, hi = this.offsets.length - 1;
    while (lo < hi) {
      const mid = (lo + hi) >> 1;
      if (this.offsets[mid] < y) lo = mid + 1;
      else hi = mid;
    }
    return lo;
  }
}
