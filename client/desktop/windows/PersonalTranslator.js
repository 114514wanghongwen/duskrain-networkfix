(() => {
  const root = document.body;
  const native = window.webkit?.messageHandlers?.cage;
  if (window !== window.top || !root || !native || document.getElementById('duskrain-translator')) return;

  const style = document.createElement('style');
  style.textContent = __DUSKRAIN_TRANSLATOR_STYLE__;
  document.head.append(style);

  const maxLength = 600;
  const languages = {
    'zh-ko': ['中文', '韩文', 'zh-Hans', 'ko'],
    'ko-zh': ['韩文', '中文', 'ko', 'zh-Hans'],
  };

  function element(tag, className, text) {
    const node = document.createElement(tag);
    node.className = className;
    if (text) node.textContent = text;
    return node;
  }

  function button(className, text) {
    const node = element('button', className, text);
    node.type = 'button';
    return node;
  }

  const entry = element('div', 'duskrain-translation-entry');
  const trigger = button('duskrain-translation-trigger');
  trigger.title = '中韩翻译';
  trigger.setAttribute('aria-haspopup', 'dialog');
  trigger.setAttribute('aria-controls', 'duskrain-translator');
  const icon = element('span', 'duskrain-translation-icon', '译');
  icon.setAttribute('aria-hidden', 'true');
  trigger.append(icon, element('span', '', '中韩翻译'));
  entry.append(trigger);

  const dialog = element('dialog', 'duskrain-translator');
  dialog.id = 'duskrain-translator';
  dialog.setAttribute('aria-labelledby', 'duskrain-translator-title');
  const header = element('header', 'duskrain-translator-header');
  const title = element('h2', '', '中韩翻译');
  title.id = 'duskrain-translator-title';
  const close = button('duskrain-translator-close', '×');
  close.setAttribute('aria-label', '关闭翻译');
  header.append(title, close);

  const body = element('div', 'duskrain-translator-body');
  const tools = element('div', 'duskrain-translator-tools');
  const choices = element('div', 'duskrain-translator-directions');
  choices.setAttribute('role', 'group');
  choices.setAttribute('aria-label', '翻译方向');
  const zhKo = button('', '中文 → 한국어');
  const koZh = button('', '한국어 → 中文');
  choices.append(zhKo, koZh);
  const liveLabel = element('label', 'duskrain-translator-live');
  const live = element('input', '');
  live.type = 'checkbox';
  live.checked = true;
  liveLabel.append(live, '实时翻译');
  tools.append(choices, liveLabel);

  const imageTools = element('div', 'duskrain-translator-image');
  const chooseImage = button('', '选取截图');
  const imageInput = element('input', '');
  const imageTypes = new Set(['image/png', 'image/jpeg', 'image/webp', 'image/bmp']);
  imageInput.type = 'file';
  imageInput.accept = [...imageTypes].join(',');
  imageInput.hidden = true;
  imageTools.append(chooseImage, imageInput, element('span', '', '也可在韩文原文框粘贴截图。识别在本机完成。'));

  const columns = element('div', 'duskrain-translator-columns');
  const sourceField = element('label', 'duskrain-translator-field');
  const sourceCaption = element('span', 'duskrain-translator-caption');
  const sourceName = element('span', '');
  const count = element('span', 'duskrain-translator-count');
  count.setAttribute('aria-hidden', 'true');
  sourceCaption.append(sourceName, count);
  const source = element('textarea', 'duskrain-translator-text');
  source.maxLength = maxLength;
  source.autofocus = true;
  sourceField.append(sourceCaption, source);

  const targetField = element('label', 'duskrain-translator-field');
  const targetCaption = element('span', 'duskrain-translator-caption');
  const target = element('textarea', 'duskrain-translator-text');
  target.readOnly = true;
  targetField.append(targetCaption, target);
  columns.append(sourceField, targetField);

  const status = element('p', 'duskrain-translator-status');
  status.setAttribute('role', 'status');
  status.setAttribute('aria-atomic', 'true');
  body.append(tools, imageTools, columns, status);

  const footer = element('footer', 'duskrain-translator-footer');
  const hint = element('p', 'duskrain-translator-hint', '文本在本机翻译。复制后，在 Cage 输入框按 Ctrl+V 粘贴。');
  const actions = element('div', 'duskrain-translator-actions');
  const translate = button('', '翻译');
  const copy = button('primary', '复制韩文');
  actions.append(translate, copy);
  footer.append(hint, actions);
  dialog.append(header, body, footer);
  root.append(dialog);

  let direction = 'zh-ko';
  let revision = 0;
  let timer = 0;
  let running = null;
  let queued = null;
  let composing = false;
  let recognitionRevision = null;

  function announce(message, error = false) {
    status.textContent = message;
    status.classList.toggle('error', error);
  }

  function refresh() {
    const [from, to, sourceLang, targetLang] = languages[direction];
    zhKo.setAttribute('aria-pressed', String(direction === 'zh-ko'));
    koZh.setAttribute('aria-pressed', String(direction === 'ko-zh'));
    sourceName.textContent = `${from}原文`;
    source.lang = sourceLang;
    source.placeholder = `输入或粘贴${from}`;
    targetCaption.textContent = `${to}译文`;
    target.lang = targetLang;
    target.placeholder = '译文将在这里显示';
    count.textContent = `${source.value.length} / ${maxLength}`;
    imageTools.hidden = direction !== 'ko-zh';
    chooseImage.disabled = recognitionRevision !== null;
    translate.disabled = recognitionRevision === revision || !source.value.trim();
    copy.textContent = `复制${to}`;
    copy.disabled = recognitionRevision === revision || !target.value;
  }

  async function run(request) {
    if (!dialog.open || request.revision !== revision) return;
    if (running) {
      if (running.revision === request.revision) return;
      queued = request;
      announce('等待翻译…');
      return;
    }
    running = request;
    announce('翻译中…');
    try {
      const result = await native.postMessage({ action: 'translateText', direction: request.direction, text: request.text });
      if (request.revision !== revision) return;
      if (typeof result?.text !== 'string' || !result.text.trim()) throw new Error('No translation');
      target.value = result.text;
      announce('翻译完成。');
    } catch {
      if (request.revision === revision) announce('本地翻译暂不可用，请重试。', true);
    } finally {
      running = null;
      refresh();
      const latest = queued;
      queued = null;
      if (latest) void run(latest);
    }
  }

  function translateNow() {
    clearTimeout(timer);
    const text = source.value.trim();
    if (text && !composing && recognitionRevision !== revision) void run({ text, direction, revision });
  }

  function sourceChanged() {
    revision++;
    clearTimeout(timer);
    queued = null;
    target.value = '';
    announce('');
    refresh();
    if (live.checked && !composing && source.value.trim()) timer = setTimeout(translateNow, 750);
  }

  function setDirection(next) {
    if (direction === next) return;
    direction = next;
    sourceChanged();
    source.focus();
  }

  async function screenshotPng(file) {
    const bitmap = await createImageBitmap(file);
    try {
      const canvas = document.createElement('canvas');
      const paint = canvas.getContext('2d', { alpha: false });
      if (!paint || !bitmap.width || !bitmap.height) throw new Error('Invalid image');
      const longest = Math.max(bitmap.width, bitmap.height);
      const maxBase64 = Math.floor(1024 * 1024 / 3) * 4;
      for (let edge = Math.min(longest, 1600); edge >= Math.min(longest, 480); edge = Math.floor(edge * 0.8)) {
        canvas.width = Math.max(1, Math.round(bitmap.width * edge / longest));
        canvas.height = Math.max(1, Math.round(bitmap.height * edge / longest));
        paint.fillStyle = 'white';
        paint.fillRect(0, 0, canvas.width, canvas.height);
        paint.drawImage(bitmap, 0, 0, canvas.width, canvas.height);
        const png = canvas.toDataURL('image/png').split(',')[1];
        if (png && png.length <= maxBase64) return png;
      }
      return '';
    } finally {
      bitmap.close();
    }
  }

  async function recognize(file) {
    if (direction !== 'ko-zh' || recognitionRevision !== null) return;
    if (!imageTypes.has(file.type) || !file.size || file.size > 16 * 1024 * 1024) {
      announce('请选择 16 MB 以内的 PNG、JPEG、WebP 或 BMP 图片。', true);
      return;
    }
    const stamp = ++revision;
    recognitionRevision = stamp;
    clearTimeout(timer);
    queued = null;
    refresh();
    announce('正在识别截图…');
    try {
      const png = await screenshotPng(file);
      if (!dialog.open || stamp !== revision) return;
      if (!png) { announce('截图过于复杂，请裁出包含文字的区域后重试。', true); return; }
      const result = await native.postMessage({ action: 'recognizeKorean', png });
      if (!dialog.open || stamp !== revision) return;
      const text = typeof result?.text === 'string' ? result.text.trim() : '';
      if (!text) { announce('未识别到文字，请选一张更清晰的截图。'); return; }
      if (text.length > maxLength) { announce('识别结果超过 600 字，请分成较小的截图。', true); return; }
      source.value = text;
      sourceChanged();
      announce('截图文字已填入，可在原文框编辑。');
      source.focus();
    } catch {
      if (stamp === revision) announce('截图识别失败，请检查图片后重试。', true);
    } finally {
      recognitionRevision = null;
      refresh();
    }
  }

  trigger.addEventListener('click', () => {
    if (dialog.open) return;
    dialog.showModal();
    source.focus();
  });
  function dismiss() {
    dialog.close();
    revision++;
    clearTimeout(timer);
    queued = null;
    composing = false;
    announce('');
    if (trigger.isConnected) trigger.focus();
  }
  close.addEventListener('click', dismiss);
  dialog.addEventListener('cancel', event => {
    event.preventDefault();
    if (!composing) dismiss();
  });
  zhKo.addEventListener('click', () => setDirection('zh-ko'));
  koZh.addEventListener('click', () => setDirection('ko-zh'));
  source.addEventListener('compositionstart', () => { composing = true; clearTimeout(timer); });
  source.addEventListener('compositionend', () => { composing = false; sourceChanged(); });
  source.addEventListener('input', sourceChanged);
  source.addEventListener('paste', event => {
    if (direction !== 'ko-zh' || !event.isTrusted) return;
    const clipboard = event.clipboardData;
    const image = Array.from(clipboard?.files ?? []).find(file => imageTypes.has(file.type)) ??
      Array.from(clipboard?.items ?? []).find(item => item.kind === 'file' && imageTypes.has(item.type))?.getAsFile();
    if (!image) return;
    event.preventDefault();
    if (recognitionRevision !== null) return;
    void recognize(image);
  });
  chooseImage.addEventListener('click', event => { if (event.isTrusted) imageInput.click(); });
  imageInput.addEventListener('change', () => {
    const file = imageInput.files[0];
    imageInput.value = '';
    if (file && dialog.open) void recognize(file);
  });
  source.addEventListener('keydown', event => {
    if (event.key !== 'Enter' || !event.ctrlKey || event.isComposing) return;
    event.preventDefault();
    translateNow();
  });
  live.addEventListener('change', () => {
    clearTimeout(timer);
    if (live.checked && !target.value) translateNow();
  });
  translate.addEventListener('click', translateNow);
  copy.addEventListener('click', async event => {
    if (!event.isTrusted || !target.value) return;
    try {
      if (await native.postMessage({ action: 'clipboardWrite', text: target.value }) !== true) throw new Error('Clipboard unavailable');
      announce('已复制译文。');
    } catch {
      announce('无法复制。可在译文框内选中文字后按 Ctrl+C。', true);
    }
  });

  const sidebar = '.workspace-sidebar > .sidebar-bottom';
  const footerArea = '.workbench-main > .status-bar';
  const placementChanges = `${sidebar}, ${footerArea}, .duskrain-host-network`;
  function placeEntry() {
    const expanded = root.querySelector(sidebar);
    const useSidebar = expanded && !expanded.closest('aside[inert]');
    const destination = useSidebar ? expanded : root.querySelector(footerArea);
    if (!destination) { entry.remove(); return; }
    const network = destination.querySelector(':scope > .duskrain-host-network');
    entry.dataset.placement = useSidebar ? 'sidebar' : 'footer';
    if (useSidebar && network) {
      if (network.previousElementSibling !== entry) network.before(entry);
    } else if (network) {
      if (network.nextElementSibling !== entry) network.after(entry);
    } else if (destination.firstElementChild !== entry) destination.prepend(entry);
  }

  refresh();
  placeEntry();
  const observer = new MutationObserver(records => {
    const affectsPlacement = node => node.nodeType === Node.ELEMENT_NODE && node !== entry &&
      (node.matches(placementChanges) || node.querySelector(placementChanges));
    if (records.some(record => record.attributeName === 'inert'
      ? affectsPlacement(record.target)
      : Array.from(record.addedNodes).some(affectsPlacement) || Array.from(record.removedNodes).some(affectsPlacement))) placeEntry();
  });
  observer.observe(root, { childList: true, subtree: true, attributeFilter: ['inert'] });
})();
