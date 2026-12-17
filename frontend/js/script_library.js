const $ = id => document.getElementById(id);

export async function api(path, method = 'GET', data) {
  const res = await fetch('/api/' + path, {
    method, headers:{'Content-Type':'application/json'}, body:JSON.stringify(data)
  });
  if (!res.ok) throw new Error('Local server returned ' + res.status + '. Please retry.');
  return res.status === 204 ? null : res.json();
}

export function timeLabel(seconds) {
  const s = Math.round(seconds);
  return Math.floor(s / 60) + ':' + String(s % 60).padStart(2, '0');
}

export function scriptLibrary(onEdit, notify) {
  const title = $('title'), editor = $('text'), search = $('search');
  let items = [], current = null, saving = false;
  const dirty = () => title.value !== (current?.title ?? '') || editor.value !== (current?.text ?? '');
  const canLeave = () => !saving && (!dirty() || confirm('Discard unsaved changes to this script?'));

  function status() {
    $('save').disabled = saving || !dirty();
    $('delete').disabled = saving || !current;
    $('state').textContent = saving ? 'Saving…' : dirty() ? 'Unsaved' : current ? 'Saved' : 'Draft';
    $('state').classList.toggle('unsaved', dirty());
  }

  function render() {
    const list = $('scripts');
    list.replaceChildren();
    const q = search.value.trim().toLocaleLowerCase('vi');
    $('count').textContent = items.length;
    for (const item of items) {
      if (!(item.title + ' ' + item.text).toLocaleLowerCase('vi').includes(q)) continue;
      const button = $('entry').content.firstElementChild.cloneNode(true);
      button.querySelector('strong').textContent = item.title;
      button.title = item.title;
      const count = item.text.match(/\S+/g)?.length || 0;
      button.querySelector('small').textContent = count + ' words · ' + timeLabel(count * .4);
      button.classList.toggle('selected', item.id === current?.id);
      button.onclick = () => { if (canLeave()) select(item); };
      list.append(button);
    }
    if (!list.childElementCount) list.textContent = q ? 'No matching scripts' : 'No saved scripts yet';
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
    try {
      await api('scripts/' + current.id, 'DELETE');
      items = items.filter(item => item !== current);
      select(items[0] ?? null);
    } catch (error) { notify(error.message); }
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
