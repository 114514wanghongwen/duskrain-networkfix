(() => {
  const root = document.body;
  if (window.top !== window || !root || document.getElementById('duskrain-workbench-style')) return;

  const style = document.createElement('style');
  style.id = 'duskrain-workbench-style';
  style.textContent = __DUSKRAIN_STYLE__;
  document.head.append(style);

  const artwork = __DUSKRAIN_ARTWORK__;
  document.documentElement.style.setProperty('--duskrain-portrait', 'url("' + __DUSKRAIN_PORTRAIT__ + '")');
  document.documentElement.style.setProperty('--duskrain-assembly-hall', 'url("' + __DUSKRAIN_ASSEMBLY_HALL__ + '")');
  const emblem = new Image(500, 600);
  emblem.className = 'duskrain-state-emblem';
  emblem.alt = '';
  emblem.draggable = false;
  emblem.src = __DUSKRAIN_STATE_EMBLEM__;
  const name = 'DuskRain';
  const brand = '.workspace-sidebar .sidebar-top > .sidebar-brand';
  const labels = `${brand} > span, .welcome-content > h1, .welcome .environment-summary-copy > strong`;
  const images = `${brand} > .brand-logo, .sidebar-expand > .sidebar-expand-logo, .welcome-content > .welcome-logo`;
  const sidebar = '.workspace-sidebar > .sidebar-bottom';
  const footer = '.workbench-main > .status-bar';
  const watched = `${labels}, ${images}, ${sidebar}, ${footer}`;
  const modes = { clash: 'Clash', direct: '直连', wireguard: 'WireGuard VPN', unknown: '待确认' };
  const native = window.webkit?.messageHandlers?.cage;

  function brandWindowTitle() {
    const title = document.title;
    if (title === 'Cage' || title.endsWith(' · Cage'))
      document.title = title.slice(0, -4) + name;
  }
  const titleElement = document.querySelector('title');
  if (titleElement) {
    brandWindowTitle();
    new MutationObserver(brandWindowTitle).observe(titleElement, { childList: true, characterData: true, subtree: true });
  }

  const bilingual = document.createElement('hgroup');
  bilingual.className = 'duskrain-ready-title';
  const headline = document.createElement('h1');
  headline.lang = 'zh-CN';
  headline.textContent = '朝鲜国防部武装环境已就绪';
  const korean = document.createElement('p');
  korean.lang = 'ko-KP';
  korean.textContent = '조선민주주의인민공화국 국방성 무장 환경 준비 완료';
  bilingual.append(headline,korean);
  const koreanCard = element('span', 'duskrain-card-korean', '조선민주주의인민공화국 국방성 무장 격리 환경');
  koreanCard.lang = 'ko-KP';
  const readyTitles = new Set([__DUSKRAIN_READY_STRING__, 'DuskRain 环境已就绪', 'DuskRain 環境已就緒', 'DuskRain environment is ready']);
  const brandText = text => text.replace(/(?<![A-Za-z0-9_./\\-])(?:Claude )?Cage(?![A-Za-z0-9_./\\-])/g,'DuskRain');
  const chromeRegion = '.sidebar-brand,.sidebar-expand,.welcome,.settings-dialog,.settings-content,.settings-modal,.settings-page,.about-settings,.initialization,.client-loading,.client-onboarding,.workbench-status,.settings-panel,.section-title,.modal h2,.modal h3,.field-help,.footnote';
  const protectedText = 'pre,code,kbd,textarea,input,select,[contenteditable],a[href],.terminal-view,.duskrain-about-content,.duskrain-ready-title,[data-browser-tab],.claude-desktop-view,.workspace-path';
  function brandChrome(node) {
    if (!(node instanceof Element) || !node.closest(chromeRegion) || node.closest(protectedText)) return;
    const walker = document.createTreeWalker(node,NodeFilter.SHOW_ELEMENT | NodeFilter.SHOW_TEXT,{
      acceptNode(item) {
        if (item.nodeType === Node.ELEMENT_NODE) return item.matches(protectedText) ? NodeFilter.FILTER_REJECT : NodeFilter.FILTER_SKIP;
        return item.data.includes('Cage') && !/(?:https?:|[A-Z]:\\|~\/|github\.com|\.exe\b)/i.test(item.data) ? NodeFilter.FILTER_ACCEPT : NodeFilter.FILTER_SKIP;
      }
    });
    while (walker.nextNode()) {
      const item = walker.currentNode, next = brandText(item.data);
      if (next !== item.data) item.data = next;
    }
    for (const item of [node,...node.querySelectorAll('[aria-label*="Cage"],[title*="Cage"],[placeholder*="Cage"]')]) {
      if (item.closest(protectedText)) continue;
      for(const attr of ['aria-label','title','placeholder']) {
        const value=item.getAttribute(attr);
        if (value?.includes('Cage') && !/[\\/]/.test(value)) item.setAttribute(attr,brandText(value));
      }
    }
  }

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

  const tools = element('div','duskrain-app-tools');
  const site = button('duskrain-tool','网站 SSH');
  const versionButton = button('duskrain-tool','版本与更新');
  versionButton.addEventListener('click', async event => {
    if (event.isTrusted) try { await invoke('openVersions'); } catch (error) { notice(error.message); }
  });
  window.addEventListener('duskrain-release', event => {
    if (typeof event.detail === 'string') versionButton.textContent = '版本与更新 · ' + event.detail;
  });
  tools.append(site, versionButton);
  const pop = element('dialog','duskrain-about-dialog');
  pop.setAttribute('aria-label','关于 DuskRain');
  const close = button('duskrain-tool','关闭');
  close.addEventListener('click',()=>pop.close());
  const feedbackLine = element('div','duskrain-operation');
  feedbackLine.setAttribute('role','status');
  function notice(text) {
    feedbackLine.textContent=text;
    clearTimeout(notice.timer);
    notice.timer=setTimeout(()=>{feedbackLine.textContent='';},9000);
  }
  async function invoke(action) {
    if (!native) throw Error('原生工作台尚未连接。');
    return native.postMessage({action});
  }
  function makeAbout() {
    const pane = element('section', 'duskrain-about-content');
    const project = button('duskrain-source-link', 'github.com/ETO-ze/DuskRain');
    project.addEventListener('click', async event => {
      if (event.isTrusted) try { await invoke('openProjectSource'); } catch (error) { notice(error.message); }
    });
    const versions = button('duskrain-tool', '选择版本与更新');
    versions.addEventListener('click', async event => {
      if (event.isTrusted) try { await invoke('openVersions'); } catch (error) { notice(error.message); }
    });
    const upstream = button('duskrain-source-link', 'github.com/Lee-xeo/Claude-Cage');
    upstream.addEventListener('click', async event => {
      if (!event.isTrusted) return;
      try { await invoke('openUpstreamSource'); } catch (error) { notice(error.message); }
    });
    pane.append(element('h3', '', '关于 DuskRain'),
      element('p', '', 'Windows 版 ' + __DUSKRAIN_VERSION__ + ' · 随附内核 v0.2.5'),
      versions, element('small', '', '本项目源码'), project,
      element('small', '', '上游开源项目'), upstream);
    return pane;
  }
  window.addEventListener('duskrain-about', () => {
    if (!pop.isConnected) { pop.append(makeAbout(), close); root.append(pop); }
    if (!pop.open) pop.showModal();
  });
  const edits=element('div','duskrain-clipboard-tools');
  edits.setAttribute('aria-label','隔离环境剪贴板');
  const visible = node => !!node?.isConnected && node.getClientRects().length>0 && !node.closest('[inert],[hidden],.concealed');
  const liveTerminal=()=>[...root.querySelectorAll('.terminal-view')].find(visible);
  for (const [cmd,text] of [['cut','剪切'],['copy','复制'],['paste','粘贴']]) {
    const b=button('duskrain-tool',text);b.dataset.edit=cmd;
    b.addEventListener('mousedown',e=>e.preventDefault());
    b.addEventListener('click',e=>{
      if(!e.isTrusted) return;
      const tty=liveTerminal();
      if(tty) tty.querySelector('.xterm-helper-textarea')?.focus({preventScroll:true});
      if(!window.cageEditAction?.(cmd)) notice('请先选中隔离桌面或终端内要操作的内容。');
    });
    edits.append(b);
  }
  // Operate only on a newly created ordinary shell. Insert a draft, never Enter.
  async function waitFor(find,timeout=8000) {
    const end=performance.now()+timeout;
    while(performance.now()<end) { const value=find(); if(value)return value; await new Promise(resolve=>setTimeout(resolve,100)); }
    throw Error('未能定位新的普通终端。请先打开项目并检查环境状态。');
  }
  site.addEventListener('click',async e=>{
    if(!e.isTrusted || site.disabled)return;
    site.disabled=true;
    try {
      const setup=await invoke('websiteSsh');
      if(setup?.canceled)return;
      if(!/^[a-f0-9]{24}$/.test(setup?.profile) || !['connect','publicKey'].includes(setup.mode)) throw Error('网站配置无效。');
      const old=new Set(root.querySelectorAll('.terminal-view'));
      if (root.querySelector('#terminal-create-menu')) throw Error('请先关闭当前的新建终端菜单。');
      const project = root.querySelector('.project-heading.current-project button[data-terminal-location]:not(:disabled)');
      const available = [...root.querySelectorAll('.project-heading button[data-terminal-location]:not(:disabled)')].filter(visible);
      const trigger = project || (available.length === 1 ? available[0] : null);
      if (trigger) trigger.click();
      else await window.cageWorkbenchAction?.('newTerminal');
      const item=await waitFor(()=>root.querySelector('#terminal-create-menu[role="menu"] button[role="menuitem"]:first-of-type:not(:disabled)'));
      item.click();
      const tty=await waitFor(()=>{const t=liveTerminal(); return t && !old.has(t) && !t.querySelector('.terminal-note,.terminal-startup') && t.querySelector('.xterm-helper-textarea') && t;},20000);
      const base='~/.ssh/duskrain-sites/'+setup.profile;
      const key=base+'/id_ed25519';
      const command=setup.mode==='connect'?'ssh -F '+base+'/config website':
        'if test -s '+key+'.pub; then cat '+key+'.pub; elif test -e '+key+'; then ssh-keygen -y -f '+key+'; else ssh-keygen -t ed25519 -f '+key+' && cat '+key+'.pub; fi';
      const input=tty.querySelector('.xterm-helper-textarea');input.focus({preventScroll:true});
      if(document.activeElement!==input)throw Error('终端焦点已改变，请重试。');
      const payload=new DataTransfer(); payload.setData('text/plain',command);
      input.dispatchEvent(new ClipboardEvent('paste',{bubbles:true,cancelable:true,clipboardData:payload}));
      notice('命令已填入新终端。按 Enter 执行。');
    } catch(error){notice(error.message);}
    finally{site.disabled=false;}
  });

  const host = element('div', 'duskrain-host-network');
  const networkRow = element('div', 'duskrain-host-row');
  const trigger = button('duskrain-host-trigger');
  const modeText = element('span', 'duskrain-host-mode');
  trigger.title = 'Windows 网络';
  trigger.setAttribute('aria-expanded', 'false');
  trigger.setAttribute('aria-controls', 'duskrain-host-controls');
  trigger.append(element('span', 'duskrain-host-device'), element('span', 'duskrain-host-label', 'Windows 网络'), modeText, element('span', 'duskrain-host-chevron'));
  const vpn = button('duskrain-host-vpn');
  vpn.setAttribute('role', 'switch');
  vpn.setAttribute('aria-label', 'WireGuard VPN');
  const vpnTrack = element('span', 'duskrain-host-vpn-track');
  vpnTrack.setAttribute('aria-hidden', 'true');
  vpn.append(element('span', 'duskrain-host-vpn-label', 'VPN'), vpnTrack);
  networkRow.append(trigger, vpn);

  const panel = element('section', 'duskrain-host-panel');
  panel.id = 'duskrain-host-controls';
  panel.hidden = true;
  panel.setAttribute('aria-label', 'Windows 网络模式');
  const choices = element('div', 'duskrain-host-choices');
  const clash = button('duskrain-host-choice', modes.clash);
  const direct = button('duskrain-host-choice', modes.direct);
  choices.append(clash, direct);
  const configure = button('duskrain-host-choice', '连接设置');
  configure.addEventListener('click', async event => {
    if (event.isTrusted) try { await invoke('networkPreferences'); } catch (error) { notice(error.message); }
  });
  choices.append(configure);
  const feedback = element('p', 'duskrain-host-feedback');
  feedback.setAttribute('role', 'status');
  panel.append(element('h2', 'duskrain-host-heading', 'Windows 网络模式'),
    element('p', 'duskrain-host-detail', '直连使用 Windows 当前的本地网络。开启 VPN 后，Windows 使用已配置的 WireGuard 隧道。'), choices, feedback);
  host.append(networkRow, panel);

  let network = { mode: 'unknown', state: native ? 'ready' : 'error', busy: false, target: null, vpnEnabled: null };
  let requestVersion = 0;

  function paintState() {
    const mode = modes[network.mode] ?? modes.unknown;
    const target = modes[network.target];
    host.dataset.mode = network.mode;
    host.dataset.state = network.state;
    const caption = network.busy ? '切换中…' : mode;
    trigger.setAttribute('aria-label', `Windows 网络，当前${caption}`);
    modeText.textContent = caption;
    clash.setAttribute('aria-pressed', String(network.mode === 'clash'));
    direct.setAttribute('aria-pressed', String(network.mode === 'direct'));
    clash.disabled = direct.disabled = network.busy || !native;
    const vpnKnown = typeof network.vpnEnabled === 'boolean';
    vpn.disabled = network.busy || !native || !vpnKnown;
    vpn.dataset.status = vpnKnown ? network.vpnEnabled ? 'on' : 'off' : 'unknown';
    vpn.title = !vpnKnown ? 'WireGuard VPN 状态待确认' : network.vpnEnabled ? '关闭 WireGuard VPN' : '开启 WireGuard VPN';
    vpn.setAttribute('aria-checked', String(network.vpnEnabled === true));
    const messages = {
      canceled: '已取消切换。',
      timeout: '切换超时，请确认当前模式。',
      error: '无法确认切换结果，请检查当前模式。',
    };
    feedback.textContent = network.busy && target ? `正在切换至 ${target}…`
      : network.state === 'success' && target ? `当前已使用 ${target}。`
      : messages[network.state] ?? '';
    if (!panel.hidden) placePanel();
  }

  async function request(message) {
    if (!native) return;
    const version = ++requestVersion;
    try {
      const state = await native.postMessage(message);
      if (version !== requestVersion || !state) return;
      network = state;
    } catch {
      if (version !== requestVersion) return;
      network = { ...network, state: 'error', busy: false };
    }
    paintState();
  }

  function placePanel() {
    const { left, right, top } = trigger.getBoundingClientRect();
    const width = panel.offsetWidth;
    const edge = getComputedStyle(trigger).direction === 'rtl' ? right - width : left;
    panel.style.left = `${Math.max(10, Math.min(edge, window.innerWidth - width - 10))}px`;
    panel.style.bottom = `${window.innerHeight - top + 8}px`;
  }

  function setOpen(open, restoreFocus = false, refresh = true) {
    panel.hidden = !open;
    trigger.setAttribute('aria-expanded', String(open));
    if (open) {
      placePanel();
      if (refresh && !network.busy) request({ action: 'hostNetworkStatus' });
    } else if (restoreFocus) {
      trigger.focus();
    }
  }

  trigger.addEventListener('click', () => setOpen(panel.hidden));
  clash.addEventListener('click', event => {
    if (event.isTrusted && !network.busy) request({ action: 'hostNetworkSwitch', mode: 'clash' });
  });
  direct.addEventListener('click', event => {
    if (event.isTrusted && !network.busy) request({ action: 'hostNetworkSwitch', mode: 'direct' });
  });
  vpn.addEventListener('click', event => {
    if (!event.isTrusted || vpn.disabled) return;
    setOpen(true, false, false);
    request({ action: 'hostNetworkVpn', enabled: !network.vpnEnabled });
  });
  document.addEventListener('pointerdown', event => {
    if (!panel.hidden && !host.contains(event.target)) setOpen(false);
  }, true);
  host.addEventListener('keydown', event => {
    if (event.key !== 'Escape' || panel.hidden) return;
    event.stopPropagation();
    setOpen(false, true);
  });
  host.addEventListener('focusout', event => {
    if (event.relatedTarget && !host.contains(event.relatedTarget)) setOpen(false);
  });
  window.addEventListener('resize', () => { if (!panel.hidden) placePanel(); });
  window.addEventListener('focus', () => { if (!network.busy) request({ action: 'hostNetworkStatus' }); });
  window.addEventListener('duskrain-host-network', event => {
    if (!event.detail) return;
    network = event.detail;
    paintState();
  });

  function render() {
    const h=root.querySelector('.welcome-content > h1');
    const ready=!!h && readyTitles.has(brandText(h.textContent.trim()));
    const welcome = h?.closest('.welcome');
    if (h) {
      h.classList.toggle('duskrain-original-ready',ready);
      welcome?.classList.toggle('duskrain-ready',ready);
    }
    if (ready && welcome && emblem.parentElement !== welcome) welcome.append(emblem);
    if (!ready && emblem.isConnected) emblem.remove();
    const card = root.querySelector('.welcome .environment-summary-copy > strong');
    if (card) {
      if (card.textContent !== '朝鲜国防部武装隔离环境') card.textContent = '朝鲜国防部武装隔离环境';
      if (card.nextElementSibling !== koreanCard) card.after(koreanCard);
    }
    if (ready && bilingual.previousElementSibling!==h) h.after(bilingual);
    if (!ready && bilingual.isConnected) bilingual.remove();
    for (const label of root.querySelectorAll(labels)) {
      for (const node of label.childNodes) {
        if (node.nodeType === Node.TEXT_NODE && /\bCage\b/.test(node.data)) {
          node.data = node.data.replace(/\b(?:Claude )?Cage\b/g, name);
        }
      }
    }
    for (const image of root.querySelectorAll(images)) {
      if (image.getAttribute('src') !== artwork) image.setAttribute('src', artwork);
      if (image.alt === 'Cage') image.alt = name;
      if (!image.classList.contains('duskrain-brand-icon')) image.classList.add('duskrain-brand-icon');
    }
    const sidebarTarget = root.querySelector(sidebar);
    const footerTarget = root.querySelector(footer);
    const useSidebar = Boolean(sidebarTarget && !sidebarTarget.closest('aside[inert]'));
    const target = useSidebar ? sidebarTarget : footerTarget;
    if (host.parentElement !== target) {
      setOpen(false);
      if (target) {
        host.dataset.placement = useSidebar ? 'sidebar' : 'footer';
        target.prepend(host);
      } else host.remove();
    }
    if (target && tools.parentElement!==target) target.insertBefore(tools,host);
    if (!target && tools.isConnected) tools.remove();
    if (!feedbackLine.isConnected) root.append(feedbackLine);
    const tty=liveTerminal();
    const remoteView=[...root.querySelectorAll('.claude-desktop-view,.remote-view,.browser-view,[data-browser-tab] canvas')].some(visible);
    if (footerTarget && (tty || remoteView)) {
      if(edits.parentElement!==footerTarget)footerTarget.append(edits);
      const cut=edits.querySelector('[data-edit="cut"]');cut.disabled=!!tty;cut.title=tty?'终端输出仅可复制':'剪切所选内容';
    } else if(edits.isConnected)edits.remove();
    const aboutSettings=root.querySelector('.about-settings');
    if(aboutSettings && !aboutSettings.querySelector('.duskrain-about-content')){
      aboutSettings.prepend(makeAbout());
    }
    if (!panel.hidden) {
      if (host.closest('[inert]')) setOpen(false);
      else placePanel();
    }
  }

  let frame = 0;
  const extra=chromeRegion+',.terminal-view,.claude-desktop-view,.browser-view,.remote-view,[data-browser-tab]';
  const observer = new MutationObserver(records => {
    for (const record of records) {
      if (record.type==='characterData') brandChrome(record.target.parentElement);
      else if(record.type==='childList')for(const added of record.addedNodes) {
        if(added.nodeType!==Node.ELEMENT_NODE)continue;
        if(added.closest(chromeRegion))brandChrome(added);
        else if(!added.closest(protectedText))added.querySelectorAll(chromeRegion).forEach(brandChrome);
      }
    }
    if (frame || !records.some(record => {
      const target = record.target.nodeType === Node.ELEMENT_NODE ? record.target : record.target.parentElement;
      if(record.attributeName==='class')return target?.matches('.terminal-view,.claude-desktop-view,.browser-view,.remote-view,[data-browser-tab]');
      if (target?.closest(watched) && !host.contains(target)) return true;
      const containsWorkbench = node => node.nodeType === Node.ELEMENT_NODE && node !== host &&
        (node.matches(watched+','+extra) || node.querySelector(watched+','+extra));
      if (record.attributeName === 'inert') return target && containsWorkbench(target);
      return Array.from(record.addedNodes).some(containsWorkbench) || Array.from(record.removedNodes).some(containsWorkbench);
    })) return;
    frame = requestAnimationFrame(() => { frame = 0; render(); });
  });
  paintState();
  root.querySelectorAll(chromeRegion).forEach(brandChrome);
  render();
  observer.observe(root, { childList: true, subtree: true, characterData: true, attributeFilter: ['src','inert','class'] });
  request({ action: 'hostNetworkStatus' });
})();
