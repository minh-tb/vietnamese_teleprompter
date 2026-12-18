const $ = id => document.getElementById(id);

export async function api(path, method = 'GET', data) {
  const init = { method };
  if (data !== undefined) {
    init.headers = {'Content-Type':'application/json'};
    init.body = JSON.stringify(data);
  }
  const res = await fetch('/api/' + path, init);
  if (!res.ok) throw new Error('Local server returned ' + res.status + '. Please retry.');
  return res.status === 204 ? null : res.json();
}

export function timeLabel(seconds) {
  const s = Math.round(seconds);
  return Math.floor(s / 60) + ':' + String(s % 60).padStart(2, '0');
}

export function scriptLibrary(onEdit, notify) {
  const title = $('title'), editor = $('text'), search = $('search');
  const itemMeta = new WeakMap();
  let items = [], current = null, saving = false;
  const dirty = () => title.value !== (current?.title ?? '') || editor.value !== (current?.text ?? '');
  const canLeave = () => !saving && (!dirty() || confirm('Discard unsaved changes to this script?'));

  function metaFor(item) {
    let meta = itemMeta.get(item);
    if (!meta) {
      const count = item.text.match(/\S+/g)?.length || 0;
      meta = {
        searchText: (item.title + ' ' + item.text).toLocaleLowerCase('vi'),
        label: count + ' words · ' + timeLabel(count * .4)
      };
      itemMeta.set(item, meta);
    }
    return meta;
  }

  function status() {
    $('save').disabled = saving || !dirty();
    $('delete').disabled = saving || !current;
    $('state').textContent = saving ? 'Saving…' : dirty() ? 'Unsaved' : current ? 'Saved' : 'Draft';
    $('state').classList.toggle('unsaved', dirty());
  }

  function render() {
    const list = $('scripts');
    const q = search.value.trim().toLocaleLowerCase('vi');
    $('count').textContent = items.length;
    const fragment = document.createDocumentFragment();
    for (const item of items) {
      const meta = metaFor(item);
      if (q && !meta.searchText.includes(q)) continue;
      const button = $('entry').content.firstElementChild.cloneNode(true);
      button.querySelector('strong').textContent = item.title;
      button.title = item.title;
      button.querySelector('small').textContent = meta.label;
      button.classList.toggle('selected', item.id === current?.id);
      button.onclick = () => { if (canLeave()) select(item); };
      fragment.append(button);
    }
    if (fragment.childElementCount) list.replaceChildren(fragment);
    else list.textContent = q ? 'No matching scripts' : 'No saved scripts yet';
  }

  function select(item) {
    current = item;
    editor.value = item?.text ?? '';
    title.value = item?.title ?? '';
    editor.scrollTop = title.scrollLeft = 0;
    document.body.removeAttribute('data-drawer');
    render();
    status();
    onEdit();
  }

  async function save() {
    if (!dirty() || saving) return;
    saving = true;
    status();
    try {
      const draft = {title:title.value, text:editor.value};
      const result = await api(current ? 'scripts/' + current.id : 'scripts', current ? 'PUT' : 'POST', draft);
      items = [result, ...items.filter(item => item.id !== result.id)];
      current = result;
      if (title.value === draft.title) title.value = result.title;
      search.value = '';
      render();
      notify('Script saved locally');
    } catch (error) { notify(error.message); }
    finally { saving = false; status(); }
  }

  $('new').onclick = () => {
    if (!canLeave()) return;
    search.value = '';
    select(null);
    title.focus();
  };
  $('save').onclick = save;
  $('delete').onclick = async () => {
    if (!current || saving || !confirm('Delete “' + current.title + '” from this device?')) return;
    saving = true;
    status();
    try {
      await api('scripts/' + current.id, 'DELETE');
      items = items.filter(item => item !== current);
      select(items[0] ?? null);
    } catch (error) { notify(error.message); }
    finally { saving = false; status(); }
  };
  $('import').onclick = () => $('file').click();
  $('file').onchange = event => {
    const file = event.target.files[0];
    event.target.value = '';
    if (!file || !canLeave()) return;
    const reader = new FileReader();
    reader.onerror = () => notify('Could not read file');
    reader.onload = () => {
      select(null);
      title.value = file.name.replace(/\.(md|txt)$/i, '');
      editor.value = reader.result;
      status();
      onEdit();
    };
    reader.readAsText(file, 'UTF-8');
  };
  $('export').onclick = () => {
    const link = document.createElement('a');
    link.href = URL.createObjectURL(new Blob([editor.value], {type:'text/plain;charset=utf-8'}));
    link.download = (title.value || 'script').replace(/[\\/:*?"<>|]/g, '-') + '.txt';
    link.click();
    setTimeout(() => URL.revokeObjectURL(link.href), 1000);
  };
  editor.oninput = () => { status(); onEdit(); };
  title.oninput = status;
  search.oninput = render;
  window.addEventListener('beforeunload', event => {
    if (dirty()) { event.preventDefault(); event.returnValue = true; }
  });
  return api('scripts').then(data => {
    items = data;
    select(items[0] ?? null);
  });
}
