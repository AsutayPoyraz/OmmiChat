/**
 * OmniChat Frontend Application (ES6+)
 * Supports SSE chat, pre-token fallback, Arena comparison, multimodal attachments,
 * chat search, message editing/regeneration, model parameters, and 429 cooldowns.
 */

const DEFAULT_SYSTEM_PROMPT =
  'Sen yardımsever, net ve teknik açıdan güçlü bir yapay zeka asistanısın.';

const IMAGE_MIMES = new Set(['image/png', 'image/jpeg', 'image/webp', 'image/gif']);

const state = {
  models: [],
  presets: [],
  chats: [],
  promptTemplates: [],
  activeChatId: null,
  activeMessages: [],
  workspaceMode: 'chat', // 'chat' | 'arena'
  arenaSelectedModelIds: [],
  pendingAttachments: [],
  systemPrompt: DEFAULT_SYSTEM_PROMPT,
  overrideParams: false,
  genParams: { temperature: 0.7, max_tokens: 4096, top_p: 1.0 },
  routingMode: 'priority',
  pinnedModelId: null,
  isStreaming: false,
  abortController: null,
  draggedModelId: null,
  searchQuery: '',
  lastTestResults: new Map(),
};

const dom = {
  appShell: document.getElementById('appShell'),
  backupBtn: document.getElementById('backupBtn'),
  restoreBtn: document.getElementById('restoreBtn'),
  restoreFileInput: document.getElementById('restoreFileInput'),
  promptTemplateSelect: document.getElementById('promptTemplateSelect'),
  savePromptTemplateBtn: document.getElementById('savePromptTemplateBtn'),
  deletePromptTemplateBtn: document.getElementById('deletePromptTemplateBtn'),
  usageBtn: document.getElementById('usageBtn'),
  usageModal: document.getElementById('usageModal'),
  closeUsageBtn: document.getElementById('closeUsageBtn'),
  usageSummary: document.getElementById('usageSummary'),
  usageModelList: document.getElementById('usageModelList'),
  sidebar: document.getElementById('sidebar'),
  sidebarBackdrop: document.getElementById('sidebarBackdrop'),
  toggleSidebarBtn: document.getElementById('toggleSidebarBtn'),
  closeSidebarMobileBtn: document.getElementById('closeSidebarMobileBtn'),
  newChatBtn: document.getElementById('newChatBtn'),
  chatSearchInput: document.getElementById('chatSearchInput'),
  chatList: document.getElementById('chatList'),
  chatCountBadge: document.getElementById('chatCountBadge'),
  openModelsModalBtn: document.getElementById('openModelsModalBtn'),
  enabledModelCounter: document.getElementById('enabledModelCounter'),
  modeChatBtn: document.getElementById('modeChatBtn'),
  modeArenaBtn: document.getElementById('modeArenaBtn'),
  routingSelectWrap: document.getElementById('routingSelectWrap'),
  routingSelect: document.getElementById('routingSelect'),
  systemPromptBtn: document.getElementById('systemPromptBtn'),
  exportActiveMdBtn: document.getElementById('exportActiveMdBtn'),
  chatViewport: document.getElementById('chatViewport'),
  welcomeScreen: document.getElementById('welcomeScreen'),
  messagesContainer: document.getElementById('messagesContainer'),
  arenaScreen: document.getElementById('arenaScreen'),
  arenaSelectionCount: document.getElementById('arenaSelectionCount'),
  arenaModelPicker: document.getElementById('arenaModelPicker'),
  arenaResultsWrap: document.getElementById('arenaResultsWrap'),
  arenaPromptEcho: document.getElementById('arenaPromptEcho'),
  arenaGrid: document.getElementById('arenaGrid'),
  attachmentPreviewBar: document.getElementById('attachmentPreviewBar'),
  fileAttachmentInput: document.getElementById('fileAttachmentInput'),
  attachFileBtn: document.getElementById('attachFileBtn'),
  chatForm: document.getElementById('chatForm'),
  messageInput: document.getElementById('messageInput'),
  sendOrStopBtn: document.getElementById('sendOrStopBtn'),
  modelsModal: document.getElementById('modelsModal'),
  closeModelsModalBtn: document.getElementById('closeModelsModalBtn'),
  proxyUrlText: document.getElementById('proxyUrlText'),
  copyProxyUrlBtn: document.getElementById('copyProxyUrlBtn'),
  tabListModels: document.getElementById('tabListModels'),
  tabAddModel: document.getElementById('tabAddModel'),
  panelListModels: document.getElementById('panelListModels'),
  panelAddModel: document.getElementById('panelAddModel'),
  presetsGrid: document.getElementById('presetsGrid'),
  presetPopularModelsWrap: document.getElementById('presetPopularModelsWrap'),
  presetPopularModels: document.getElementById('presetPopularModels'),
  presetDocsLink: document.getElementById('presetDocsLink'),
  addModelForm: document.getElementById('addModelForm'),
  addDisplayName: document.getElementById('addDisplayName'),
  addProviderType: document.getElementById('addProviderType'),
  addModelId: document.getElementById('addModelId'),
  addTier: document.getElementById('addTier'),
  addBaseUrl: document.getElementById('addBaseUrl'),
  addApiKey: document.getElementById('addApiKey'),
  addIsEnabled: document.getElementById('addIsEnabled'),
  addModelFeedback: document.getElementById('addModelFeedback'),
  systemPromptModal: document.getElementById('systemPromptModal'),
  closeSystemPromptBtn: document.getElementById('closeSystemPromptBtn'),
  cancelSystemPromptBtn: document.getElementById('cancelSystemPromptBtn'),
  resetSystemPromptBtn: document.getElementById('resetSystemPromptBtn'),
  systemPromptForm: document.getElementById('systemPromptForm'),
  systemPromptTextarea: document.getElementById('systemPromptTextarea'),
  overrideParamsCheck: document.getElementById('overrideParamsCheck'),
  genParamsFields: document.getElementById('genParamsFields'),
  paramTemperature: document.getElementById('paramTemperature'),
  paramMaxTokens: document.getElementById('paramMaxTokens'),
  paramTopP: document.getElementById('paramTopP'),
  toastBanner: document.getElementById('toastBanner'),
};

let toastTimer = null;
let searchTimer = null;

function showToast(message) {
  dom.toastBanner.textContent = message;
  dom.toastBanner.classList.remove('hidden');
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => {
    dom.toastBanner.classList.add('hidden');
  }, 2800);
}

function escapeHtml(text) {
  return String(text)
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}

function sanitizeHref(href) {
  if (!href) return '#';
  const trimmed = String(href).trim();
  if (/^(https?:|mailto:)/i.test(trimmed)) {
    return trimmed;
  }
  return '#';
}

function configureMarkdown() {
  if (!window.marked) return;
  const renderer = new window.marked.Renderer();

  renderer.html = (token) => {
    const raw = typeof token === 'string' ? token : (token?.raw || token?.text || '');
    return escapeHtml(raw);
  };

  renderer.link = (token) => {
    const href = typeof token === 'object' ? sanitizeHref(token.href) : '#';
    const text = typeof token === 'object' ? (token.text || href) : '';
    const titleAttr = typeof token === 'object' && token.title
      ? ` title="${escapeHtml(token.title)}"`
      : '';
    return `<a href="${escapeHtml(href)}"${titleAttr} target="_blank" rel="noopener noreferrer">${escapeHtml(text)}</a>`;
  };

  renderer.code = (token) => {
    const rawCode = typeof token === 'string' ? token : (token?.text || '');
    const langRaw = (typeof token === 'object' ? token?.lang : '') || 'kod';
    const lang = langRaw.trim().split(/\s+/)[0] || 'kod';

    let highlighted = escapeHtml(rawCode);
    if (window.hljs) {
      try {
        if (lang !== 'kod' && window.hljs.getLanguage(lang)) {
          highlighted = window.hljs.highlight(rawCode, { language: lang }).value;
        } else {
          highlighted = window.hljs.highlightAuto(rawCode).value;
        }
      } catch (_e) {
        highlighted = escapeHtml(rawCode);
      }
    }

    let encodedCode = '';
    try {
      encodedCode = encodeURIComponent(rawCode);
    } catch (_e) {
      encodedCode = encodeURIComponent(rawCode.replace(/[\uD800-\uDFFF]/g, '\uFFFD'));
    }
    return `
      <div class="code-block-wrapper">
        <div class="code-block-header">
          <span class="code-block-lang">${escapeHtml(lang)}</span>
          <button type="button" class="code-copy-btn" data-copy-code="${encodedCode}">Kopyala</button>
        </div>
        <pre><code class="hljs language-${escapeHtml(lang)}">${highlighted}</code></pre>
      </div>
    `;
  };

  window.marked.setOptions({
    renderer,
    gfm: true,
    breaks: true,
  });
}

function renderMarkdownSafe(markdownText) {
  if (!window.marked) {
    return `<p>${escapeHtml(markdownText)}</p>`;
  }
  return window.marked.parse(markdownText || '');
}

async function apiRequest(url, options = {}) {
  const response = await fetch(url, {
    headers: {
      'Content-Type': 'application/json',
      ...(options.headers || {}),
    },
    ...options,
  });
  if (!response.ok) {
    let detail = `HTTP ${response.status}`;
    try {
      const data = await response.json();
      if (data?.detail) {
        detail = typeof data.detail === 'string' ? data.detail : JSON.stringify(data.detail);
      }
    } catch (_e) {
      // ignore json parse failure
    }
    throw new Error(detail);
  }
  return response.json();
}

function activeGenParamOverrides() {
  if (!state.overrideParams) {
    return { temperature: null, max_tokens: null, top_p: null };
  }
  return {
    temperature: Number(state.genParams.temperature),
    max_tokens: Number(state.genParams.max_tokens),
    top_p: Number(state.genParams.top_p),
  };
}

// =========================================================================
// Data Loading & Workspace Mode
// =========================================================================

async function loadInitialData() {
  dom.proxyUrlText.textContent = `${window.location.origin}/v1`;
  try {
    const [models, presets, chats, promptTemplates] = await Promise.all([
      apiRequest('/api/models'),
      apiRequest('/api/presets'),
      apiRequest('/api/chats'),
      apiRequest('/api/prompts'),
    ]);
    state.models = models;
    state.presets = presets;
    state.chats = chats;
    state.promptTemplates = promptTemplates;

    if (state.arenaSelectedModelIds.length === 0) {
      const enabledIds = models.filter((m) => m.is_enabled).slice(0, 2).map((m) => m.id);
      state.arenaSelectedModelIds = enabledIds.length >= 2
        ? enabledIds
        : models.slice(0, 2).map((m) => m.id);
    }

    renderModelsSideState();
    renderRoutingSelect();
    renderChatSidebar();
    renderPresetsGrid();
    renderModelsModalList();
    renderArenaModelPicker();
    renderPromptTemplates();
  } catch (err) {
    showToast(`Veriler yüklenemedi: ${err.message}`);
  }
}

async function refreshModels() {
  state.models = await apiRequest('/api/models');
  const validIds = new Set(state.models.map((m) => m.id));
  state.arenaSelectedModelIds = state.arenaSelectedModelIds.filter((id) => validIds.has(id));
  renderModelsSideState();
  renderRoutingSelect();
  renderModelsModalList();
  renderArenaModelPicker();
}

async function refreshChats() {
  const q = state.searchQuery.trim();
  const url = q ? `/api/chats?q=${encodeURIComponent(q)}` : '/api/chats';
  state.chats = await apiRequest(url);
  renderChatSidebar();
}

function renderPromptTemplates() {
  dom.promptTemplateSelect.replaceChildren(
    new Option('Prompt şablonu seç...', ''),
  );
  for (const template of state.promptTemplates) {
    dom.promptTemplateSelect.add(
      new Option(template.name, String(template.id)),
    );
  }
}

async function loadPromptTemplates() {
  state.promptTemplates = await apiRequest('/api/prompts');
  renderPromptTemplates();
}

async function showUsage() {
  dom.usageModal.classList.remove('hidden');
  dom.usageModal.classList.add('flex');
  dom.usageSummary.textContent = 'Kullanım bilgileri yükleniyor...';
  dom.usageModelList.replaceChildren();
  try {
    const usage = await apiRequest('/api/usage');
    dom.usageSummary.textContent =
      `Girdi: ~${usage.prompt_tokens} token · Çıktı: ~${usage.completion_tokens} token · Tahmini toplam: $${Number(usage.estimated_cost_usd).toFixed(6)} USD`;
    for (const model of usage.models) {
      const row = document.createElement('p');
      row.className = 'rounded-lg bg-canvas px-3 py-2 text-xs text-inkMuted';
      row.textContent = `${model.display_name}: ~${model.prompt_tokens} giriş / ~${model.completion_tokens} çıkış · $${Number(model.estimated_cost_usd).toFixed(6)} USD`;
      dom.usageModelList.appendChild(row);
    }
  } catch (err) {
    dom.usageSummary.textContent = `Kullanım yüklenemedi: ${err.message}`;
  }
}

function setWorkspaceMode(mode) {
  if (state.isStreaming) {
    showToast('Akış devam ederken mod değiştirilemez.');
    return;
  }
  state.workspaceMode = mode;
  const isArena = mode === 'arena';

  dom.modeChatBtn.setAttribute('aria-pressed', String(!isArena));
  dom.modeArenaBtn.setAttribute('aria-pressed', String(isArena));

  dom.modeChatBtn.className = `px-2.5 py-1 rounded-lg text-xs transition-colors whitespace-nowrap shrink-0 ${
    !isArena ? 'font-semibold bg-elevated text-inkPrimary' : 'font-medium text-inkMuted hover:text-inkPrimary'
  }`;
  dom.modeArenaBtn.className = `px-2.5 py-1 rounded-lg text-xs transition-colors whitespace-nowrap shrink-0 ${
    isArena ? 'font-semibold bg-elevated text-inkPrimary' : 'font-medium text-inkMuted hover:text-inkPrimary'
  }`;

  dom.routingSelectWrap.classList.toggle('hidden', isArena);
  dom.exportActiveMdBtn.classList.toggle('hidden', isArena || !state.activeChatId);

  if (isArena) {
    dom.welcomeScreen.classList.add('hidden');
    dom.messagesContainer.classList.add('hidden');
    dom.arenaScreen.classList.remove('hidden');
    dom.messageInput.placeholder = 'Arena: seçili modellere aynı anda gönderin...';
    renderArenaModelPicker();
  } else {
    dom.arenaScreen.classList.add('hidden');
    dom.messageInput.placeholder = "OmniChat'e bir mesaj yazın...";
    renderChatMessages();
  }
}

function renderModelsSideState() {
  const activeCount = state.models.filter((m) => m.is_enabled).length;
  dom.enabledModelCounter.textContent = `${activeCount} aktif`;
}

function renderRoutingSelect() {
  const previousValue = dom.routingSelect.value;
  dom.routingSelect.innerHTML = '';

  const priorityOpt = document.createElement('option');
  priorityOpt.value = 'priority';
  priorityOpt.textContent = '🔀 Öncelik Sırası (Auto Fallback)';
  dom.routingSelect.appendChild(priorityOpt);

  const freeOpt = document.createElement('option');
  freeOpt.value = 'free_first';
  freeOpt.textContent = '🆓 Önce Ücretsiz Modeller';
  dom.routingSelect.appendChild(freeOpt);

  if (state.models.length > 0) {
    const group = document.createElement('optgroup');
    group.label = 'Sabit Model Seçimi';
    for (const model of state.models) {
      const opt = document.createElement('option');
      opt.value = `pinned:${model.id}`;
      const tierTag = model.tier.toUpperCase();
      opt.textContent = `📌 ${model.display_name} (${tierTag})`;
      group.appendChild(opt);
    }
    dom.routingSelect.appendChild(group);
  }

  const validValues = new Set(['priority', 'free_first', ...state.models.map((m) => `pinned:${m.id}`)]);
  if (validValues.has(previousValue)) {
    dom.routingSelect.value = previousValue;
  } else {
    dom.routingSelect.value = 'priority';
    state.routingMode = 'priority';
    state.pinnedModelId = null;
  }
}

// =========================================================================
// Multimodal Attachments (Images + Code/Text Files)
// =========================================================================

function readFileAsAttachment(file) {
  return new Promise((resolve, reject) => {
    const isImage = IMAGE_MIMES.has(file.type.toLowerCase());
    if (isImage) {
      if (file.size > 5 * 1024 * 1024) {
        reject(new Error(`${file.name} 5 MB sınırını aşıyor.`));
        return;
      }
      const reader = new FileReader();
      reader.onload = () => {
        resolve({
          name: file.name || 'gorsel.png',
          mime_type: file.type.toLowerCase(),
          kind: 'image',
          data: String(reader.result || ''),
        });
      };
      reader.onerror = () => reject(new Error(`${file.name} okunamadı.`));
      reader.readAsDataURL(file);
    } else {
      if (file.size > 250 * 1024) {
        reject(new Error(`${file.name} 250 KB sınırını aşıyor.`));
        return;
      }
      const reader = new FileReader();
      reader.onload = () => {
        resolve({
          name: file.name || 'dosya.txt',
          mime_type: file.type || 'text/plain',
          kind: 'text',
          data: String(reader.result || ''),
        });
      };
      reader.onerror = () => reject(new Error(`${file.name} okunamadı.`));
      reader.readAsText(file);
    }
  });
}

async function handleSelectedFiles(fileList) {
  const files = Array.from(fileList || []);
  for (const file of files) {
    if (state.pendingAttachments.length >= 4) {
      showToast('En fazla 4 dosya/görsel ekleyebilirsiniz.');
      break;
    }
    try {
      const att = await readFileAsAttachment(file);
      state.pendingAttachments.push(att);
    } catch (err) {
      showToast(err.message);
    }
  }
  renderAttachmentPreviewBar();
}

function renderAttachmentPreviewBar() {
  dom.attachmentPreviewBar.innerHTML = '';
  if (state.pendingAttachments.length === 0) {
    dom.attachmentPreviewBar.classList.add('hidden');
    dom.attachmentPreviewBar.classList.remove('flex');
    return;
  }

  dom.attachmentPreviewBar.classList.remove('hidden');
  dom.attachmentPreviewBar.classList.add('flex');

  state.pendingAttachments.forEach((att, idx) => {
    const chip = document.createElement('div');
    chip.className = 'flex items-center gap-2 px-2.5 py-1.5 rounded-xl bg-surface border border-borderSubtle text-xs text-inkPrimary max-w-[220px]';

    if (att.kind === 'image') {
      const img = document.createElement('img');
      img.src = att.data;
      img.alt = att.name;
      img.className = 'w-7 h-7 rounded-md object-cover shrink-0';
      chip.appendChild(img);
    } else {
      const icon = document.createElement('span');
      icon.className = 'font-mono text-[#8ab4f8] shrink-0';
      icon.textContent = '📄';
      chip.appendChild(icon);
    }

    const nameSpan = document.createElement('span');
    nameSpan.className = 'truncate font-medium';
    nameSpan.textContent = att.name;
    chip.appendChild(nameSpan);

    const removeBtn = document.createElement('button');
    removeBtn.type = 'button';
    removeBtn.className = 'text-inkMuted hover:text-red-300 px-1 shrink-0';
    removeBtn.textContent = '×';
    removeBtn.setAttribute('aria-label', `${att.name} ekini kaldır`);
    removeBtn.addEventListener('click', () => {
      state.pendingAttachments.splice(idx, 1);
      renderAttachmentPreviewBar();
    });
    chip.appendChild(removeBtn);

    dom.attachmentPreviewBar.appendChild(chip);
  });
}

// =========================================================================
// Sidebar & Chat History
// =========================================================================

function renderChatSidebar() {
  dom.chatCountBadge.textContent = String(state.chats.length);
  dom.chatList.innerHTML = '';

  if (state.chats.length === 0) {
    const emptyNote = document.createElement('p');
    emptyNote.className = 'px-3 py-6 text-xs text-center text-inkMuted';
    emptyNote.textContent = state.searchQuery.trim()
      ? 'Aramanızla eşleşen sohbet bulunamadı.'
      : 'Henüz kayıtlı sohbet yok.';
    dom.chatList.appendChild(emptyNote);
    return;
  }

  const groupedChats = new Map();
  for (const chat of state.chats) {
    const folder = chat.folder || '';
    if (!groupedChats.has(folder)) groupedChats.set(folder, []);
    groupedChats.get(folder).push(chat);
  }
  const orderedFolders = [...groupedChats.keys()].sort((a, b) => {
    if (!a) return 1;
    if (!b) return -1;
    return a.localeCompare(b);
  });

  for (const folder of orderedFolders) {
    if (folder) {
      const heading = document.createElement('p');
      heading.className = 'px-3 pt-3 pb-1 text-[10px] uppercase tracking-wider text-inkMuted';
      heading.textContent = folder;
      dom.chatList.appendChild(heading);
    }
    for (const chat of groupedChats.get(folder)) {
    const isActive = state.activeChatId === chat.id;
    const row = document.createElement('div');
    row.className = `group flex items-center gap-1.5 rounded-xl px-2.5 py-2 transition-colors ${
      isActive ? 'bg-elevated text-inkPrimary' : 'text-inkMuted hover:bg-elevated/60 hover:text-inkPrimary'
    }`;

    const openBtn = document.createElement('button');
    openBtn.type = 'button';
    openBtn.className = 'flex-1 min-w-0 text-left text-xs sm:text-[13px] font-medium truncate py-0.5 focus-visible:outline-none focus-visible:text-white';
    openBtn.textContent = chat.title;
    openBtn.setAttribute('aria-label', `${chat.title} sohbetini aç`);
    openBtn.addEventListener('click', () => openChat(chat.id));

    const actionsWrap = document.createElement('div');
    actionsWrap.className = 'flex items-center gap-1 opacity-100 md:opacity-0 md:group-hover:opacity-100 md:group-focus-within:opacity-100 transition-opacity shrink-0';

    const exportBtn = document.createElement('a');
    exportBtn.href = `/api/chats/${chat.id}/export?format=markdown`;
    exportBtn.download = `omnichat-${chat.id}.md`;
    exportBtn.className = 'p-1.5 rounded-lg hover:bg-[#36393d] text-inkMuted hover:text-inkPrimary transition-colors';
    exportBtn.setAttribute('aria-label', `${chat.title} sohbetini Markdown olarak indir`);
    exportBtn.title = 'Markdown Olarak İndir';
    exportBtn.innerHTML = `<svg class="w-3.5 h-3.5" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><polyline points="7 10 12 15 17 10"/><line x1="12" x2="12" y1="15" y2="3"/></svg>`;

    const deleteBtn = document.createElement('button');
    deleteBtn.type = 'button';
    deleteBtn.className = 'p-1.5 rounded-lg hover:bg-red-500/20 text-inkMuted hover:text-red-400 transition-colors';
    deleteBtn.setAttribute('aria-label', `${chat.title} sohbetini sil`);
    deleteBtn.title = 'Sohbeti Sil';
    deleteBtn.innerHTML = `<svg class="w-3.5 h-3.5" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M3 6h18"/><path d="M19 6v14c0 1-1 2-2 2H7c-1 0-2-1-2-2V6"/><path d="M8 6V4c0-1 1-2 2-2h4c1 0 2 1 2 2v2"/></svg>`;
    deleteBtn.addEventListener('click', (e) => {
      e.stopPropagation();
      removeChat(chat.id);
    });

    const folderBtn = document.createElement('button');
    folderBtn.type = 'button';
    folderBtn.className = 'p-1.5 rounded-lg hover:bg-[#36393d] text-inkMuted hover:text-inkPrimary transition-colors text-xs';
    folderBtn.textContent = 'Klasör';
    folderBtn.setAttribute('aria-label', `${chat.title} sohbetinin klasörünü değiştir`);
    folderBtn.title = 'Klasör değiştir (boş bırakarak kaldır)';
    folderBtn.addEventListener('click', async (event) => {
      event.stopPropagation();
      const nextFolder = window.prompt('Klasör adı (boş bırakarak klasörden çıkarın):', chat.folder || '');
      if (nextFolder === null) return;
      try {
        await apiRequest(`/api/chats/${chat.id}/folder`, {
          method: 'PATCH',
          body: JSON.stringify({ folder: nextFolder }),
        });
        await refreshChats();
      } catch (err) {
        showToast(`Klasör güncellenemedi: ${err.message}`);
      }
    });

    actionsWrap.appendChild(exportBtn);
    actionsWrap.appendChild(folderBtn);
    actionsWrap.appendChild(deleteBtn);
    row.appendChild(openBtn);
    row.appendChild(actionsWrap);
    dom.chatList.appendChild(row);
    }
  }
}

async function openChat(chatId) {
  if (state.isStreaming) {
    showToast('Akış devam ederken sohbet değiştirilemez.');
    return;
  }
  try {
    const detail = await apiRequest(`/api/chats/${chatId}`);
    state.activeChatId = detail.id;
    state.activeMessages = detail.messages || [];
    state.systemPrompt = detail.system_prompt || DEFAULT_SYSTEM_PROMPT;
    if (state.workspaceMode !== 'chat') {
      setWorkspaceMode('chat');
    } else {
      dom.exportActiveMdBtn.classList.remove('hidden');
      renderChatMessages();
    }
    renderChatSidebar();
    closeMobileSidebar();
  } catch (err) {
    showToast(`Sohbet açılamadı: ${err.message}`);
  }
}

async function removeChat(chatId) {
  try {
    await apiRequest(`/api/chats/${chatId}`, { method: 'DELETE' });
    if (state.activeChatId === chatId) {
      startNewChat();
    }
    await refreshChats();
    showToast('Sohbet silindi.');
  } catch (err) {
    showToast(`Sohbet silinemedi: ${err.message}`);
  }
}

function startNewChat() {
  if (state.isStreaming && state.abortController) {
    state.abortController.abort();
  }
  state.activeChatId = null;
  state.activeMessages = [];
  state.systemPrompt = DEFAULT_SYSTEM_PROMPT;
  if (state.searchQuery) {
    state.searchQuery = '';
    dom.chatSearchInput.value = '';
    refreshChats();
  }
  if (state.workspaceMode !== 'chat') {
    setWorkspaceMode('chat');
  } else {
    dom.exportActiveMdBtn.classList.add('hidden');
    renderChatMessages();
  }
  renderChatSidebar();
  closeMobileSidebar();
  dom.messageInput.focus();
}

// =========================================================================
// Chat Rendering, Attachments, Edit & Regenerate
// =========================================================================

function sparkleSvg() {
  return `
    <div class="w-7 h-7 rounded-full bg-surface border border-borderSubtle flex items-center justify-center shrink-0 mt-0.5" aria-hidden="true">
      <svg class="w-4 h-4" viewBox="0 0 24 24" fill="none">
        <path d="M12 2L14.4 9.6L22 12L14.4 14.4L12 22L9.6 14.4L2 12L9.6 9.6L12 2Z" fill="url(#omniSparkGrad)"/>
        <defs>
          <linearGradient id="omniSparkGrad" x1="2" y1="2" x2="22" y2="22" gradientUnits="userSpaceOnUse">
            <stop stop-color="#4285f4"/>
            <stop offset="0.5" stop-color="#9b72cb"/>
            <stop offset="1" stop-color="#d96570"/>
          </linearGradient>
        </defs>
      </svg>
    </div>
  `;
}

function createAssistantMessageNode(msg, { streaming = false } = {}) {
  const wrapper = document.createElement('article');
  wrapper.className = 'flex items-start gap-3.5';
  wrapper.innerHTML = sparkleSvg();

  const bodyCol = document.createElement('div');
  bodyCol.className = 'flex-1 min-w-0 space-y-2.5';

  const contentEl = document.createElement('div');
  contentEl.className = `markdown-body ${streaming ? 'streaming-cursor' : ''}`;
  if (msg.content) {
    contentEl.innerHTML = renderMarkdownSafe(msg.content);
  }
  bodyCol.appendChild(contentEl);

  const metaRow = document.createElement('div');
  metaRow.className = 'flex flex-wrap items-center gap-2 pt-0.5';
  bodyCol.appendChild(metaRow);

  const fallbackDetails = document.createElement('div');
  fallbackDetails.className = 'hidden rounded-xl bg-surface border border-borderSubtle p-3 text-xs space-y-1.5';
  bodyCol.appendChild(fallbackDetails);

  wrapper.appendChild(bodyCol);

  updateAssistantTelemetry(metaRow, fallbackDetails, {
    message_id: msg.id,
    model_used: msg.model_used,
    latency_ms: msg.latency_ms,
    token_count: msg.token_count,
    estimated_cost_usd: msg.estimated_cost_usd,
    fallback_logs: msg.fallback_logs || [],
    streaming,
  });

  return { wrapper, contentEl, metaRow, fallbackDetails };
}

function updateAssistantTelemetry(
  metaRow,
  fallbackDetails,
  {
    message_id,
    model_used,
    latency_ms,
    token_count,
    estimated_cost_usd,
    fallback_logs,
    streaming = false,
  }
) {
  metaRow.innerHTML = '';
  fallbackDetails.innerHTML = '';

  if (model_used) {
    const telemetryChip = document.createElement('span');
    telemetryChip.className = 'inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg bg-surface border border-borderSubtle text-xs text-inkMuted font-mono tabular-nums';
    const latencyLabel = latency_ms && latency_ms > 0 ? `${latency_ms} ms` : 'akıyor...';
    const tokLabel = token_count && token_count > 0 ? ` · ~${token_count} tok` : '';
    const costLabel = estimated_cost_usd > 0
      ? ` · ~$${Number(estimated_cost_usd).toFixed(6)}`
      : '';
    telemetryChip.textContent = `⚡ ${model_used} • ${latencyLabel}${tokLabel}${costLabel}`;
    metaRow.appendChild(telemetryChip);
  }

  if (fallback_logs && fallback_logs.length > 0) {
    const fbBtn = document.createElement('button');
    fbBtn.type = 'button';
    fbBtn.className = 'inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg bg-amber-500/10 hover:bg-amber-500/20 border border-amber-500/30 text-xs font-medium text-amber-300 transition-colors';
    fbBtn.textContent = `⚠ ${fallback_logs.length} yedek model atlandı`;
    fbBtn.setAttribute('aria-expanded', 'false');

    const title = document.createElement('div');
    title.className = 'font-semibold text-amber-300 mb-1';
    title.textContent = 'Atlanan Modeller ve Nedenleri';
    fallbackDetails.appendChild(title);

    for (const item of fallback_logs) {
      const line = document.createElement('div');
      line.className = 'flex items-start justify-between gap-3 text-inkMuted border-t border-borderSubtle/50 pt-1.5';
      const nameSpan = document.createElement('span');
      nameSpan.className = 'font-medium text-inkPrimary';
      nameSpan.textContent = item.display_name;

      const reasonSpan = document.createElement('span');
      reasonSpan.className = 'font-mono text-[11px] text-right';
      reasonSpan.textContent = item.status_code ? `[${item.status_code}] ${item.reason}` : item.reason;

      line.appendChild(nameSpan);
      line.appendChild(reasonSpan);
      fallbackDetails.appendChild(line);
    }

    fbBtn.addEventListener('click', () => {
      const isHidden = fallbackDetails.classList.contains('hidden');
      fallbackDetails.classList.toggle('hidden', !isHidden);
      fbBtn.setAttribute('aria-expanded', String(isHidden));
    });
    metaRow.appendChild(fbBtn);
  }

  if (!streaming && message_id && state.activeChatId) {
    const regenBtn = document.createElement('button');
    regenBtn.type = 'button';
    regenBtn.className = 'inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-surface hover:bg-elevated border border-borderSubtle text-xs font-medium text-inkMuted hover:text-inkPrimary transition-colors';
    regenBtn.textContent = '↻ Yeniden Üret';
    regenBtn.setAttribute('aria-label', 'Yanıtı yeniden üret');
    regenBtn.addEventListener('click', () => regenerateFromMessage(message_id, null));
    metaRow.appendChild(regenBtn);
  }
}

function renderDiagnosticErrorNode(message, fallbackLogs) {
  const wrapper = document.createElement('article');
  wrapper.className = 'flex items-start gap-3.5';
  wrapper.innerHTML = sparkleSvg();

  const card = document.createElement('div');
  card.className = 'flex-1 rounded-2xl bg-red-950/35 border border-red-500/35 p-4 space-y-3';

  const heading = document.createElement('div');
  heading.className = 'text-sm font-semibold text-red-300';
  heading.textContent = 'Yanıt Üretilemedi';
  card.appendChild(heading);

  const desc = document.createElement('p');
  desc.className = 'text-xs sm:text-sm text-red-100/90 leading-relaxed';
  desc.textContent = message;
  card.appendChild(desc);

  if (fallbackLogs && fallbackLogs.length > 0) {
    const list = document.createElement('div');
    list.className = 'space-y-2 pt-2 border-t border-red-500/20 text-xs';
    for (const log of fallbackLogs) {
      const row = document.createElement('div');
      row.className = 'flex flex-col sm:flex-row sm:items-start sm:justify-between gap-0.5 sm:gap-4 text-red-200/85';
      const left = document.createElement('span');
      left.className = 'font-medium shrink-0 text-red-100';
      left.textContent = log.display_name;
      const right = document.createElement('span');
      right.className = 'font-mono text-[11px] text-red-300/90 sm:text-right break-words';
      const reasonText = String(log.reason || '');
      if (log.status_code && !reasonText.startsWith(`HTTP ${log.status_code}`)) {
        right.textContent = `HTTP ${log.status_code} · ${reasonText}`;
      } else {
        right.textContent = reasonText;
      }
      row.appendChild(left);
      row.appendChild(right);
      list.appendChild(row);
    }
    card.appendChild(list);
  }

  const openSettingsBtn = document.createElement('button');
  openSettingsBtn.type = 'button';
  openSettingsBtn.className = 'px-3 py-1.5 rounded-lg bg-elevated hover:bg-[#323538] border border-borderSubtle text-xs font-medium text-inkPrimary transition-colors';
  openSettingsBtn.textContent = 'Model Sıralaması & API Ayarlarını Aç';
  openSettingsBtn.addEventListener('click', openModelsModal);
  card.appendChild(openSettingsBtn);

  wrapper.appendChild(card);
  return wrapper;
}

function createUserBubbleNode(msg) {
  const row = document.createElement('div');
  row.className = 'flex flex-col items-end gap-1.5 group';

  const bubble = document.createElement('div');
  bubble.className = 'max-w-[85%] sm:max-w-[75%] rounded-2xl bg-elevated border border-borderSubtle/70 px-4 py-3 text-sm sm:text-[15px] text-inkPrimary leading-relaxed space-y-2.5';

  if (msg.attachments && msg.attachments.length > 0) {
    const attGrid = document.createElement('div');
    attGrid.className = 'flex flex-wrap gap-2';
    for (const att of msg.attachments) {
      if (att.kind === 'image' && att.data) {
        const img = document.createElement('img');
        img.src = att.data;
        img.alt = att.name || 'Eklenen görsel';
        img.className = 'max-w-[200px] max-h-[150px] rounded-xl object-cover border border-borderSubtle';
        attGrid.appendChild(img);
      } else {
        const badge = document.createElement('span');
        badge.className = 'inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg bg-surface border border-borderSubtle text-xs font-mono text-inkPrimary';
        badge.textContent = `📄 ${att.name || 'dosya'}`;
        attGrid.appendChild(badge);
      }
    }
    bubble.appendChild(attGrid);
  }

  const textEl = document.createElement('div');
  textEl.className = 'whitespace-pre-wrap';
  textEl.textContent = msg.content;
  bubble.appendChild(textEl);
  row.appendChild(bubble);

  if (msg.id && state.activeChatId && !state.isStreaming) {
    const editBtn = document.createElement('button');
    editBtn.type = 'button';
    editBtn.className = 'opacity-100 md:opacity-0 md:group-hover:opacity-100 md:group-focus-within:opacity-100 text-[11px] text-inkMuted hover:text-inkPrimary px-2 py-0.5 rounded-md transition-opacity';
    editBtn.textContent = 'Düzenle';
    editBtn.setAttribute('aria-label', 'Mesajı düzenle');
    editBtn.addEventListener('click', () => {
      bubble.innerHTML = '';
      bubble.classList.add('w-full');
      const editor = document.createElement('textarea');
      editor.rows = 3;
      editor.value = msg.content;
      editor.className = 'w-full bg-canvas border border-borderSubtle rounded-xl p-2.5 text-sm text-inkPrimary focus:outline-none focus:border-[#4285f4]';

      const btnRow = document.createElement('div');
      btnRow.className = 'flex items-center justify-end gap-2 mt-2';

      const cancelBtn = document.createElement('button');
      cancelBtn.type = 'button';
      cancelBtn.className = 'px-3 py-1 rounded-lg bg-surface text-xs text-inkMuted hover:text-inkPrimary';
      cancelBtn.textContent = 'İptal';
      cancelBtn.addEventListener('click', () => renderChatMessages());

      const saveBtn = document.createElement('button');
      saveBtn.type = 'button';
      saveBtn.className = 'px-3 py-1 rounded-lg bg-[#4285f4] text-xs font-semibold text-white';
      saveBtn.textContent = 'Kaydet ve Yeniden Gönder';
      const commitEdit = () => {
        const updatedText = editor.value.trim();
        if (!updatedText) {
          showToast('Mesaj boş olamaz.');
          return;
        }
        regenerateFromMessage(msg.id, updatedText);
      };
      saveBtn.addEventListener('click', commitEdit);

      editor.addEventListener('keydown', (e) => {
        if (e.key === 'Escape') {
          e.stopPropagation();
          renderChatMessages();
        } else if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) {
          e.preventDefault();
          commitEdit();
        }
      });

      btnRow.appendChild(cancelBtn);
      btnRow.appendChild(saveBtn);
      bubble.appendChild(editor);
      bubble.appendChild(btnRow);
      editor.focus();
    });
    row.appendChild(editBtn);
  }

  return row;
}

function renderChatMessages() {
  if (state.workspaceMode === 'arena') return;

  if (state.activeMessages.length === 0) {
    dom.welcomeScreen.classList.remove('hidden');
    dom.messagesContainer.classList.add('hidden');
    dom.messagesContainer.innerHTML = '';
    return;
  }

  dom.welcomeScreen.classList.add('hidden');
  dom.messagesContainer.classList.remove('hidden');
  dom.messagesContainer.innerHTML = '';

  for (const msg of state.activeMessages) {
    if (msg.role === 'user') {
      dom.messagesContainer.appendChild(createUserBubbleNode(msg));
    } else if (msg.isError) {
      dom.messagesContainer.appendChild(
        renderDiagnosticErrorNode(msg.content, msg.fallback_logs || [])
      );
    } else {
      const { wrapper } = createAssistantMessageNode(msg, { streaming: false });
      dom.messagesContainer.appendChild(wrapper);
    }
  }

  scrollToBottom();
}

function scrollToBottom() {
  dom.chatViewport.scrollTop = dom.chatViewport.scrollHeight;
}

// =========================================================================
// SSE Streaming (Chat, Regenerate & Arena)
// =========================================================================

function setStreamingUI(active) {
  state.isStreaming = active;
  if (active) {
    dom.sendOrStopBtn.textContent = 'Durdur';
    dom.sendOrStopBtn.type = 'button';
    dom.sendOrStopBtn.classList.remove('bg-[#4285f4]', 'hover:bg-[#5b95f5]');
    dom.sendOrStopBtn.classList.add('bg-red-600', 'hover:bg-red-500');
  } else {
    dom.sendOrStopBtn.textContent = 'Gönder';
    dom.sendOrStopBtn.type = 'submit';
    dom.sendOrStopBtn.classList.remove('bg-red-600', 'hover:bg-red-500');
    dom.sendOrStopBtn.classList.add('bg-[#4285f4]', 'hover:bg-[#5b95f5]');
  }
}

async function consumeChatSseEndpoint(url, requestBody, { reloadAfter = false } = {}) {
  const assistantPlaceholder = {
    role: 'assistant',
    content: '',
    model_used: 'Yönlendiriliyor...',
    latency_ms: 0,
    token_count: 0,
    fallback_logs: [],
  };
  const liveNodes = createAssistantMessageNode(assistantPlaceholder, { streaming: true });
  dom.messagesContainer.appendChild(liveNodes.wrapper);
  scrollToBottom();

  const controller = new AbortController();
  state.abortController = controller;
  setStreamingUI(true);

  let accumulatedText = '';
  let currentMeta = { model_used: '', fallback_logs: [] };
  let receivedErrorEvent = false;
  let lastErrorObj = null;

  try {
    const response = await fetch(url, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      signal: controller.signal,
      body: JSON.stringify(requestBody),
    });

    if (!response.ok || !response.body) {
      let detail = `Sunucu akış hatası (HTTP ${response.status})`;
      try {
        const errData = await response.json();
        if (errData?.detail) {
          detail = typeof errData.detail === 'string' ? errData.detail : JSON.stringify(errData.detail);
        }
      } catch (_e) {
        // ignore json parse failure
      }
      throw new Error(detail);
    }

    const reader = response.body.getReader();
    const decoder = new TextDecoder('utf-8');
    let buffer = '';
    let finishedCleanly = false;

    const handleSseBlock = (block) => {
      const lines = block.split(/\r?\n/);
      let eventName = 'message';
      const dataLines = [];
      for (const line of lines) {
        if (line.startsWith('event:')) {
          eventName = line.slice(6).trim();
        } else if (line.startsWith('data:')) {
          dataLines.push(line.slice(5).trim());
        }
      }
      if (dataLines.length === 0) return;

      let payload = {};
      try {
        payload = JSON.parse(dataLines.join('\n'));
      } catch (_e) {
        return;
      }

      if (payload.chat_id && state.activeChatId !== payload.chat_id) {
        state.activeChatId = payload.chat_id;
        dom.exportActiveMdBtn.classList.remove('hidden');
      }

      if (eventName === 'chat_created') {
        if (payload.user_message_id && state.activeMessages.length > 0) {
          const lastUser = [...state.activeMessages].reverse().find((m) => m.role === 'user');
          if (lastUser && !lastUser.id) {
            lastUser.id = payload.user_message_id;
          }
        }
      } else if (eventName === 'meta') {
        currentMeta.model_used = payload.model_used || '';
        currentMeta.fallback_logs = payload.fallback_logs || [];
        updateAssistantTelemetry(liveNodes.metaRow, liveNodes.fallbackDetails, {
          model_used: currentMeta.model_used,
          latency_ms: 0,
          token_count: 0,
          fallback_logs: currentMeta.fallback_logs,
          streaming: true,
        });
      } else if (eventName === 'token') {
        accumulatedText += payload.text || '';
        liveNodes.contentEl.innerHTML = renderMarkdownSafe(accumulatedText);
        scrollToBottom();
      } else if (eventName === 'done') {
        finishedCleanly = true;
        liveNodes.contentEl.classList.remove('streaming-cursor');
        state.activeMessages.push({
          id: payload.message_id,
          role: 'assistant',
          content: accumulatedText,
          model_used: payload.model_used || currentMeta.model_used,
          latency_ms: payload.latency_ms || 0,
          token_count: payload.token_count || 0,
          estimated_cost_usd: payload.estimated_cost_usd || 0,
          fallback_logs: payload.fallback_logs || currentMeta.fallback_logs,
        });
        updateAssistantTelemetry(liveNodes.metaRow, liveNodes.fallbackDetails, {
          message_id: payload.message_id,
          model_used: payload.model_used || currentMeta.model_used,
          latency_ms: payload.latency_ms || 0,
          token_count: payload.token_count || 0,
          estimated_cost_usd: payload.estimated_cost_usd || 0,
          fallback_logs: payload.fallback_logs || currentMeta.fallback_logs,
          streaming: false,
        });
      } else if (eventName === 'error') {
        finishedCleanly = true;
        receivedErrorEvent = true;
        liveNodes.wrapper.remove();
        lastErrorObj = {
          role: 'assistant',
          isError: true,
          content: payload.message || 'Bilinmeyen akış hatası.',
          fallback_logs: payload.fallback_logs || [],
        };
        state.activeMessages.push(lastErrorObj);
        dom.messagesContainer.appendChild(
          renderDiagnosticErrorNode(lastErrorObj.content, lastErrorObj.fallback_logs)
        );
        scrollToBottom();
      }
    };

    while (true) {
      const { value, done } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });
      const blocks = buffer.split(/\n\n/);
      buffer = blocks.pop() || '';
      for (const blk of blocks) {
        if (blk.trim()) handleSseBlock(blk);
      }
    }
    buffer += decoder.decode();
    if (buffer.trim()) {
      handleSseBlock(buffer);
    }

    if (!finishedCleanly && accumulatedText) {
      liveNodes.contentEl.classList.remove('streaming-cursor');
      state.activeMessages.push({
        role: 'assistant',
        content: accumulatedText,
        model_used: currentMeta.model_used,
        latency_ms: 0,
        token_count: 0,
        fallback_logs: currentMeta.fallback_logs,
      });
    }

    // Clear streaming state before re-rendering so Edit/Regenerate controls render immediately
    state.abortController = null;
    setStreamingUI(false);

    if (reloadAfter && state.activeChatId) {
      const detail = await apiRequest(`/api/chats/${state.activeChatId}`);
      state.activeMessages = detail.messages || [];
      if (receivedErrorEvent && lastErrorObj) {
        state.activeMessages.push(lastErrorObj);
      }
      renderChatMessages();
    }
    await Promise.all([refreshChats(), refreshModels()]);
  } catch (err) {
    liveNodes.contentEl.classList.remove('streaming-cursor');
    state.abortController = null;
    setStreamingUI(false);

    if (err.name === 'AbortError') {
      if (accumulatedText) {
        state.activeMessages.push({
          role: 'assistant',
          content: accumulatedText,
          model_used: currentMeta.model_used || 'Durduruldu',
          latency_ms: 0,
          token_count: 0,
          fallback_logs: currentMeta.fallback_logs,
        });
      } else {
        liveNodes.wrapper.remove();
      }
      showToast('Yanıt akışı durduruldu.');
      if (state.activeChatId) {
        try {
          const detail = await apiRequest(`/api/chats/${state.activeChatId}`);
          if (detail?.messages?.length) {
            state.activeMessages = detail.messages;
          }
        } catch (_e) {
          // ignore reload failure on abort
        }
      }
      renderChatMessages();
      await refreshChats();
    } else {
      liveNodes.wrapper.remove();
      const errObj = {
        role: 'assistant',
        isError: true,
        content: err.message || 'Sunucuya bağlanılamadı.',
        fallback_logs: [],
      };
      state.activeMessages.push(errObj);
      dom.messagesContainer.appendChild(
        renderDiagnosticErrorNode(errObj.content, [])
      );
      renderChatMessages();
    }
  } finally {
    state.abortController = null;
    setStreamingUI(false);
  }
}

async function sendPrompt(rawText) {
  let text = rawText.trim();
  if (state.isStreaming) return;
  if (!text && state.pendingAttachments.length === 0) return;
  if (!text) {
    text = 'Eklenen dosyaları incele.';
  }

  if (state.workspaceMode === 'arena') {
    await sendArenaPrompt(text);
    return;
  }

  const attachments = [...state.pendingAttachments];
  state.pendingAttachments = [];
  renderAttachmentPreviewBar();

  dom.messageInput.value = '';
  autoResizeTextarea();

  const isNewChat = state.activeChatId === null;
  if (isNewChat && state.searchQuery) {
    state.searchQuery = '';
    dom.chatSearchInput.value = '';
  }

  state.activeMessages.push({ role: 'user', content: text, attachments });
  renderChatMessages();

  await consumeChatSseEndpoint(
    '/api/chat/stream',
    {
      chat_id: state.activeChatId,
      message: text,
      routing_mode: state.routingMode,
      pinned_model_id: state.routingMode === 'pinned' ? state.pinnedModelId : null,
      system_prompt: state.systemPrompt,
      attachments,
      ...activeGenParamOverrides(),
    },
    { reloadAfter: true }
  );
}

async function regenerateFromMessage(messageId, newContent) {
  if (state.isStreaming || !state.activeChatId) return;

  const idx = state.activeMessages.findIndex((m) => m.id === messageId);
  if (idx !== -1) {
    if (state.activeMessages[idx].role === 'user') {
      if (newContent) state.activeMessages[idx].content = newContent;
      state.activeMessages = state.activeMessages.slice(0, idx + 1);
    } else {
      state.activeMessages = state.activeMessages.slice(0, idx);
    }
    renderChatMessages();
  }

  await consumeChatSseEndpoint(
    `/api/chats/${state.activeChatId}/messages/${messageId}/regenerate`,
    {
      routing_mode: state.routingMode,
      pinned_model_id: state.routingMode === 'pinned' ? state.pinnedModelId : null,
      system_prompt: state.systemPrompt,
      new_content: newContent,
      ...activeGenParamOverrides(),
    },
    { reloadAfter: true }
  );
}

// =========================================================================
// Arena Side-by-Side Comparison
// =========================================================================

function renderArenaModelPicker() {
  dom.arenaModelPicker.innerHTML = '';
  dom.arenaSelectionCount.textContent = `${state.arenaSelectedModelIds.length} / 4 seçili`;

  for (const model of state.models) {
    const selected = state.arenaSelectedModelIds.includes(model.id);
    const btn = document.createElement('button');
    btn.type = 'button';
    btn.setAttribute('aria-pressed', String(selected));
    btn.className = `px-3 py-1.5 rounded-xl border text-xs font-medium transition-colors whitespace-nowrap shrink-0 ${
      selected
        ? 'bg-[#4285f4]/20 border-[#4285f4] text-inkPrimary font-semibold'
        : 'bg-canvas border-borderSubtle text-inkMuted hover:text-inkPrimary'
    }`;
    btn.textContent = `${selected ? '✓ ' : ''}${model.display_name} (${model.tier.toUpperCase()})`;
    btn.addEventListener('click', () => {
      if (selected) {
        state.arenaSelectedModelIds = state.arenaSelectedModelIds.filter((id) => id !== model.id);
      } else {
        if (state.arenaSelectedModelIds.length >= 4) {
          showToast('Aynı anda en fazla 4 model kıyaslanabilir.');
          return;
        }
        state.arenaSelectedModelIds.push(model.id);
      }
      renderArenaModelPicker();
    });
    dom.arenaModelPicker.appendChild(btn);
  }
}

async function sendArenaPrompt(text) {
  if (state.arenaSelectedModelIds.length < 2) {
    showToast('Kıyaslama için en az 2 model seçin.');
    return;
  }

  const attachments = [...state.pendingAttachments];
  state.pendingAttachments = [];
  renderAttachmentPreviewBar();

  dom.messageInput.value = '';
  autoResizeTextarea();

  dom.arenaResultsWrap.classList.remove('hidden');
  const attSummary = attachments.length > 0
    ? `\n\n[Ekler: ${attachments.map((a) => a.name).join(', ')}]`
    : '';
  dom.arenaPromptEcho.textContent = `${text}${attSummary}`;
  dom.arenaGrid.innerHTML = '';

  const cardMap = new Map();
  for (const modelId of state.arenaSelectedModelIds) {
    const model = state.models.find((m) => m.id === modelId);
    if (!model) continue;

    const card = document.createElement('article');
    card.className = 'rounded-2xl bg-surface border border-borderSubtle flex flex-col overflow-hidden min-h-[220px]';

    const header = document.createElement('div');
    header.className = 'px-4 py-3 border-b border-borderSubtle/70 flex items-center justify-between gap-2 bg-elevated/40';
    const title = document.createElement('span');
    title.className = 'text-xs sm:text-sm font-semibold text-inkPrimary truncate';
    title.textContent = model.display_name;
    const statusBadge = document.createElement('span');
    statusBadge.className = 'text-[11px] font-mono tabular-nums text-inkMuted shrink-0';
    statusBadge.textContent = 'Bekleniyor...';
    header.appendChild(title);
    header.appendChild(statusBadge);

    const body = document.createElement('div');
    body.className = 'p-4 flex-1 markdown-body streaming-cursor text-sm overflow-y-auto max-h-[420px]';

    const footer = document.createElement('div');
    footer.className = 'px-4 py-2 border-t border-borderSubtle/50 text-[11px] font-mono tabular-nums text-inkMuted';
    footer.textContent = `${model.provider_type} · ${model.model_id}`;

    card.appendChild(header);
    card.appendChild(body);
    card.appendChild(footer);
    dom.arenaGrid.appendChild(card);

    cardMap.set(modelId, { card, statusBadge, body, footer, text: '' });
  }

  const controller = new AbortController();
  state.abortController = controller;
  setStreamingUI(true);

  try {
    const response = await fetch('/api/arena/stream', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      signal: controller.signal,
      body: JSON.stringify({
        message: text,
        model_ids: state.arenaSelectedModelIds,
        system_prompt: state.systemPrompt,
        attachments,
        ...activeGenParamOverrides(),
      }),
    });

    if (!response.ok || !response.body) {
      let detail = `Arena akış hatası (HTTP ${response.status})`;
      try {
        const errData = await response.json();
        if (errData?.detail) {
          detail = typeof errData.detail === 'string' ? errData.detail : JSON.stringify(errData.detail);
        }
      } catch (_e) {
        // ignore json parse failure
      }
      throw new Error(detail);
    }

    const reader = response.body.getReader();
    const decoder = new TextDecoder('utf-8');
    let buffer = '';

    const handleBlock = (block) => {
      const lines = block.split(/\r?\n/);
      let eventName = 'message';
      const dataLines = [];
      for (const line of lines) {
        if (line.startsWith('event:')) eventName = line.slice(6).trim();
        else if (line.startsWith('data:')) dataLines.push(line.slice(5).trim());
      }
      if (dataLines.length === 0) return;

      let payload = {};
      try {
        payload = JSON.parse(dataLines.join('\n'));
      } catch (_e) {
        return;
      }

      if (eventName === 'arena_error_global') {
        showToast(payload.message || 'Arena başlatılamadı.');
        for (const slot of cardMap.values()) {
          slot.body.classList.remove('streaming-cursor');
        }
        return;
      }

      if (eventName === 'arena_complete') {
        for (const slot of cardMap.values()) {
          slot.body.classList.remove('streaming-cursor');
        }
        return;
      }

      const slot = cardMap.get(payload.model_id);
      if (eventName === 'arena_meta' && slot) {
        slot.statusBadge.textContent = 'Akıyor...';
      } else if (eventName === 'arena_token' && slot) {
        slot.text += payload.text || '';
        slot.body.innerHTML = renderMarkdownSafe(slot.text);
      } else if (eventName === 'arena_done' && slot) {
        slot.body.classList.remove('streaming-cursor');
        slot.statusBadge.className = 'text-[11px] font-mono tabular-nums text-emerald-400 shrink-0';
        slot.statusBadge.textContent = `✓ ${payload.latency_ms} ms`;
        const secs = Math.max(0.1, (payload.latency_ms || 1) / 1000);
        const tps = Math.round((payload.token_count || 0) / secs);
        slot.footer.textContent = `~${payload.token_count || 0} tok · ${tps} tok/sn`;
      } else if (eventName === 'arena_error' && slot) {
        slot.body.classList.remove('streaming-cursor');
        slot.statusBadge.className = 'text-[11px] font-mono tabular-nums text-red-400 shrink-0';
        slot.statusBadge.textContent = payload.status_code ? `HTTP ${payload.status_code}` : 'Hata';
        const p = document.createElement('p');
        p.className = 'text-xs text-red-300 font-mono';
        p.textContent = payload.reason || 'Yanıt alınamadı.';
        slot.body.innerHTML = '';
        slot.body.appendChild(p);
      }
    };

    while (true) {
      const { value, done } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });
      const blocks = buffer.split(/\n\n/);
      buffer = blocks.pop() || '';
      for (const blk of blocks) {
        if (blk.trim()) handleBlock(blk);
      }
    }
    buffer += decoder.decode();
    if (buffer.trim()) handleBlock(buffer);
    await refreshModels();
  } catch (err) {
    if (err.name === 'AbortError') {
      showToast('Arena akışı durduruldu.');
    } else {
      showToast(`Arena hatası: ${err.message}`);
    }
    for (const slot of cardMap.values()) {
      slot.body.classList.remove('streaming-cursor');
    }
  } finally {
    state.abortController = null;
    setStreamingUI(false);
  }
}

// =========================================================================
// Model Ranking, Parameters, Cooldowns & API Modal
// =========================================================================

function openModelsModal() {
  dom.modelsModal.classList.remove('hidden');
  dom.modelsModal.classList.add('flex');
  switchModalTab('list');
  renderModelsModalList();
}

function closeModelsModal() {
  dom.modelsModal.classList.add('hidden');
  dom.modelsModal.classList.remove('flex');
}

function switchModalTab(tabName) {
  const isList = tabName === 'list';
  dom.tabListModels.setAttribute('aria-selected', String(isList));
  dom.tabAddModel.setAttribute('aria-selected', String(!isList));

  dom.tabListModels.classList.toggle('border-[#4285f4]', isList);
  dom.tabListModels.classList.toggle('text-inkPrimary', isList);
  dom.tabListModels.classList.toggle('border-transparent', !isList);
  dom.tabListModels.classList.toggle('text-inkMuted', !isList);

  dom.tabAddModel.classList.toggle('border-[#4285f4]', !isList);
  dom.tabAddModel.classList.toggle('text-inkPrimary', !isList);
  dom.tabAddModel.classList.toggle('border-transparent', isList);
  dom.tabAddModel.classList.toggle('text-inkMuted', isList);

  dom.panelListModels.classList.toggle('hidden', !isList);
  dom.panelAddModel.classList.toggle('hidden', isList);
}

function renderModelsModalList() {
  dom.panelListModels.innerHTML = '';

  if (state.models.length === 0) {
    const empty = document.createElement('p');
    empty.className = 'text-sm text-inkMuted text-center py-10';
    empty.textContent = 'Kayıtlı model bulunmuyor. "Yeni Model Ekle" sekmesinden sağlayıcı ekleyin.';
    dom.panelListModels.appendChild(empty);
    return;
  }

  const nowSec = Date.now() / 1000;

  state.models.forEach((model, index) => {
    const row = document.createElement('div');
    row.className = 'model-row rounded-2xl bg-canvas/85 border border-borderSubtle p-3.5 sm:p-4 space-y-3 transition-colors';
    row.draggable = false;
    row.dataset.modelId = String(model.id);

    row.addEventListener('dragstart', (e) => {
      state.draggedModelId = model.id;
      row.classList.add('is-dragging');
      if (e.dataTransfer) {
        e.dataTransfer.effectAllowed = 'move';
        e.dataTransfer.setData('text/plain', String(model.id));
      }
    });
    row.addEventListener('dragend', () => {
      state.draggedModelId = null;
      row.draggable = false;
      row.classList.remove('is-dragging');
      dom.panelListModels.querySelectorAll('.model-row').forEach((el) => el.classList.remove('is-drag-over'));
    });
    row.addEventListener('dragover', (e) => {
      e.preventDefault();
      if (state.draggedModelId !== null && state.draggedModelId !== model.id) {
        row.classList.add('is-drag-over');
      }
    });
    row.addEventListener('dragleave', () => {
      row.classList.remove('is-drag-over');
    });
    row.addEventListener('drop', async (e) => {
      e.preventDefault();
      row.classList.remove('is-drag-over');
      if (state.draggedModelId === null || state.draggedModelId === model.id) return;
      const orderedIds = state.models.map((m) => m.id);
      const fromIdx = orderedIds.indexOf(state.draggedModelId);
      const toIdx = orderedIds.indexOf(model.id);
      if (fromIdx === -1 || toIdx === -1) return;
      orderedIds.splice(fromIdx, 1);
      orderedIds.splice(toIdx, 0, state.draggedModelId);
      await persistReorder(orderedIds);
    });

    const topLine = document.createElement('div');
    topLine.className = 'flex flex-wrap items-center justify-between gap-3';

    const leftInfo = document.createElement('div');
    leftInfo.className = 'flex items-center gap-2.5 min-w-0';

    const dragHandle = document.createElement('span');
    dragHandle.className = 'cursor-grab active:cursor-grabbing text-inkMuted hover:text-inkPrimary px-1 select-none';
    dragHandle.title = 'Sürükleyerek sırala';
    dragHandle.setAttribute('aria-hidden', 'true');
    dragHandle.textContent = '⋮⋮';
    dragHandle.addEventListener('pointerdown', () => {
      row.draggable = true;
    });
    dragHandle.addEventListener('pointerup', () => {
      row.draggable = false;
    });

    const orderNum = document.createElement('span');
    orderNum.className = 'text-xs font-mono tabular-nums text-inkMuted w-6 shrink-0';
    orderNum.textContent = `#${index + 1}`;

    const titleWrap = document.createElement('div');
    titleWrap.className = 'min-w-0';

    const nameRow = document.createElement('div');
    nameRow.className = 'flex flex-wrap items-center gap-2';

    const nameEl = document.createElement('span');
    nameEl.className = 'text-sm font-semibold text-inkPrimary truncate';
    nameEl.textContent = model.display_name;

    const tierColor = model.tier === 'free'
      ? 'text-emerald-400 border-emerald-500/30 bg-emerald-500/10'
      : model.tier === 'local'
        ? 'text-sky-400 border-sky-500/30 bg-sky-500/10'
        : 'text-amber-300 border-amber-500/30 bg-amber-500/10';
    const tierBadge = document.createElement('span');
    tierBadge.className = `px-2 py-0.5 rounded-md border text-[10px] font-mono font-semibold uppercase ${tierColor}`;
    tierBadge.textContent = model.tier.toUpperCase();

    nameRow.appendChild(nameEl);
    nameRow.appendChild(tierBadge);

    if (model.cooldown_until && model.cooldown_until > nowSec) {
      const rem = Math.max(1, Math.round(model.cooldown_until - nowSec));
      const cdBtn = document.createElement('button');
      cdBtn.type = 'button';
      cdBtn.className = 'px-2 py-0.5 rounded-md border border-red-500/40 bg-red-500/10 text-[10px] font-mono text-red-300 hover:bg-red-500/20';
      cdBtn.textContent = `429 Soğuma: ${rem}s (Sıfırla)`;
      cdBtn.addEventListener('click', async () => {
        await apiRequest(`/api/models/${model.id}`, {
          method: 'PATCH',
          body: JSON.stringify({ clear_cooldown: true }),
        });
        await refreshModels();
      });
      nameRow.appendChild(cdBtn);
    }

    const subMeta = document.createElement('div');
    subMeta.className = 'text-xs text-inkMuted font-mono tabular-nums truncate mt-0.5';
    const latencyStr = model.avg_latency_ms > 0 ? ` · ${model.avg_latency_ms} ms ort.` : '';
    const statsStr = (model.success_count + model.fail_count) > 0
      ? ` · ${model.success_count} başarılı / ${model.fail_count} hata`
      : '';
    const tokStr = model.total_tokens > 0 ? ` · ~${model.total_tokens} tok` : '';
    const costStr = model.total_estimated_cost_usd > 0
      ? ` · ~$${Number(model.total_estimated_cost_usd).toFixed(6)}`
      : '';
    subMeta.textContent = `${model.provider_type} · ${model.model_id}${latencyStr}${statsStr}${tokStr}${costStr}`;

    titleWrap.appendChild(nameRow);
    titleWrap.appendChild(subMeta);

    leftInfo.appendChild(dragHandle);
    leftInfo.appendChild(orderNum);
    leftInfo.appendChild(titleWrap);

    const controls = document.createElement('div');
    controls.className = 'flex items-center gap-1.5 shrink-0';

    const upBtn = document.createElement('button');
    upBtn.type = 'button';
    upBtn.disabled = index === 0;
    upBtn.className = 'px-2 py-1 rounded-lg bg-surface hover:bg-elevated disabled:opacity-35 border border-borderSubtle text-xs text-inkPrimary transition-colors';
    upBtn.textContent = '▲';
    upBtn.setAttribute('aria-label', `${model.display_name} modelini yukarı taşı`);
    upBtn.addEventListener('click', () => moveModelByOffset(index, -1));

    const downBtn = document.createElement('button');
    downBtn.type = 'button';
    downBtn.disabled = index === state.models.length - 1;
    downBtn.className = 'px-2 py-1 rounded-lg bg-surface hover:bg-elevated disabled:opacity-35 border border-borderSubtle text-xs text-inkPrimary transition-colors';
    downBtn.textContent = '▼';
    downBtn.setAttribute('aria-label', `${model.display_name} modelini aşağı taşı`);
    downBtn.addEventListener('click', () => moveModelByOffset(index, 1));

    const toggleLabel = document.createElement('label');
    toggleLabel.className = 'inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg bg-surface border border-borderSubtle text-xs font-medium text-inkPrimary cursor-pointer ml-1';
    const toggleInput = document.createElement('input');
    toggleInput.type = 'checkbox';
    toggleInput.checked = Boolean(model.is_enabled);
    toggleInput.className = 'w-3.5 h-3.5 accent-[#4285f4]';
    toggleInput.setAttribute('aria-label', `${model.display_name} modelini etkinleştir veya devre dışı bırak`);
    toggleInput.addEventListener('change', async () => {
      try {
        await apiRequest(`/api/models/${model.id}`, {
          method: 'PATCH',
          body: JSON.stringify({ is_enabled: toggleInput.checked }),
        });
        await refreshModels();
      } catch (err) {
        toggleInput.checked = !toggleInput.checked;
        showToast(`Güncelleme hatası: ${err.message}`);
      }
    });
    const toggleText = document.createElement('span');
    toggleText.textContent = model.is_enabled ? 'Aktif' : 'Pasif';
    toggleLabel.appendChild(toggleInput);
    toggleLabel.appendChild(toggleText);

    const deleteBtn = document.createElement('button');
    deleteBtn.type = 'button';
    deleteBtn.className = 'px-2.5 py-1 rounded-lg bg-surface hover:bg-red-500/20 border border-borderSubtle text-xs text-inkMuted hover:text-red-300 transition-colors';
    deleteBtn.textContent = 'Sil';
    deleteBtn.setAttribute('aria-label', `${model.display_name} modelini sil`);
    deleteBtn.addEventListener('click', async () => {
      try {
        await apiRequest(`/api/models/${model.id}`, { method: 'DELETE' });
        await refreshModels();
        showToast(`${model.display_name} silindi.`);
      } catch (err) {
        showToast(`Silme hatası: ${err.message}`);
      }
    });

    controls.appendChild(upBtn);
    controls.appendChild(downBtn);
    controls.appendChild(toggleLabel);
    controls.appendChild(deleteBtn);

    topLine.appendChild(leftInfo);
    topLine.appendChild(controls);
    row.appendChild(topLine);

    // Inline API Key + Save + Test + Params Toggle
    const keyRow = document.createElement('div');
    keyRow.className = 'flex flex-col sm:flex-row items-stretch sm:items-center gap-2 pt-1';

    const keyInput = document.createElement('input');
    keyInput.type = 'password';
    keyInput.autocomplete = 'off';
    keyInput.className = 'flex-1 min-w-0 px-3 py-1.5 rounded-xl bg-surface border border-borderSubtle text-xs font-mono text-inkPrimary placeholder:text-inkMuted focus:outline-none focus:border-[#4285f4]';
    keyInput.placeholder = model.tier === 'local'
      ? 'Yerel model (API anahtarı gerekmez)'
      : (model.has_api_key ? `Kayıtlı anahtar: ${model.api_key} (değiştirmek için yeni yazın)` : 'API Anahtarı girin...');
    keyInput.setAttribute('aria-label', `${model.display_name} API anahtarı`);

    const btnGroup = document.createElement('div');
    btnGroup.className = 'flex items-center gap-2 shrink-0';

    const saveKeyBtn = document.createElement('button');
    saveKeyBtn.type = 'button';
    saveKeyBtn.className = 'px-3 py-1.5 rounded-xl bg-elevated hover:bg-[#34373b] border border-borderSubtle text-xs font-semibold text-inkPrimary transition-colors whitespace-nowrap shrink-0';
    saveKeyBtn.textContent = 'Kaydet';
    saveKeyBtn.setAttribute('aria-label', `${model.display_name} API anahtarını kaydet`);

    const testBtn = document.createElement('button');
    testBtn.type = 'button';
    testBtn.className = 'px-3 py-1.5 rounded-xl bg-[#4285f4]/15 hover:bg-[#4285f4]/25 border border-[#4285f4]/40 text-xs font-semibold text-[#8ab4f8] transition-colors whitespace-nowrap shrink-0';
    testBtn.textContent = 'Test Et';
    testBtn.setAttribute('aria-label', `${model.display_name} bağlantısını test et`);

    const paramsToggleBtn = document.createElement('button');
    paramsToggleBtn.type = 'button';
    paramsToggleBtn.className = 'px-2.5 py-1.5 rounded-xl bg-surface hover:bg-elevated border border-borderSubtle text-xs text-inkMuted hover:text-inkPrimary transition-colors whitespace-nowrap shrink-0';
    paramsToggleBtn.textContent = 'Parametre';
    paramsToggleBtn.setAttribute('aria-label', `${model.display_name} parametrelerini düzenle`);

    const statusLine = document.createElement('div');
    const cachedResult = state.lastTestResults.get(model.id);
    if (cachedResult) {
      statusLine.className = `text-xs font-mono px-1 ${cachedResult.ok ? 'text-emerald-400' : 'text-red-400'}`;
      statusLine.textContent = cachedResult.text;
    } else {
      statusLine.className = 'hidden text-xs font-mono px-1';
    }

    // Collapsible per-model parameters row
    const paramsRow = document.createElement('div');
    paramsRow.className = 'hidden grid grid-cols-2 sm:grid-cols-5 gap-2 pt-2 border-t border-borderSubtle/50 items-end';

    const tWrap = document.createElement('div');
    tWrap.innerHTML = `<label class="block text-[11px] text-inkMuted mb-1">Temp</label>`;
    const tInput = document.createElement('input');
    tInput.type = 'number';
    tInput.step = '0.1';
    tInput.min = '0';
    tInput.max = '2';
    tInput.value = String(model.temperature ?? 0.7);
    tInput.className = 'w-full px-2.5 py-1 rounded-lg bg-surface border border-borderSubtle text-xs font-mono tabular-nums text-inkPrimary';
    tWrap.appendChild(tInput);

    const mWrap = document.createElement('div');
    mWrap.innerHTML = `<label class="block text-[11px] text-inkMuted mb-1">Max Tokens</label>`;
    const mInput = document.createElement('input');
    mInput.type = 'number';
    mInput.step = '128';
    mInput.min = '64';
    mInput.max = '128000';
    mInput.value = String(model.max_tokens ?? 4096);
    mInput.className = 'w-full px-2.5 py-1 rounded-lg bg-surface border border-borderSubtle text-xs font-mono tabular-nums text-inkPrimary';
    mWrap.appendChild(mInput);

    const pWrap = document.createElement('div');
    pWrap.innerHTML = `<label class="block text-[11px] text-inkMuted mb-1">Top-P</label>`;
    const pInput = document.createElement('input');
    pInput.type = 'number';
    pInput.step = '0.05';
    pInput.min = '0';
    pInput.max = '1';
    pInput.value = String(model.top_p ?? 1.0);
    pInput.className = 'w-full px-2.5 py-1 rounded-lg bg-surface border border-borderSubtle text-xs font-mono tabular-nums text-inkPrimary';
    pWrap.appendChild(pInput);

    const inputCostWrap = document.createElement('div');
    inputCostWrap.innerHTML = '<label class="block text-[11px] text-inkMuted mb-1">Girdi $/1M token</label>';
    const inputCostInput = document.createElement('input');
    inputCostInput.type = 'number';
    inputCostInput.step = '0.01';
    inputCostInput.min = '0';
    inputCostInput.max = '100000';
    inputCostInput.value = String(model.input_cost_per_million ?? 0);
    inputCostInput.className = 'w-full px-2.5 py-1 rounded-lg bg-surface border border-borderSubtle text-xs font-mono tabular-nums text-inkPrimary';
    inputCostWrap.appendChild(inputCostInput);

    const outputCostWrap = document.createElement('div');
    outputCostWrap.innerHTML = '<label class="block text-[11px] text-inkMuted mb-1">Çıktı $/1M token</label>';
    const outputCostInput = document.createElement('input');
    outputCostInput.type = 'number';
    outputCostInput.step = '0.01';
    outputCostInput.min = '0';
    outputCostInput.max = '100000';
    outputCostInput.value = String(model.output_cost_per_million ?? 0);
    outputCostInput.className = 'w-full px-2.5 py-1 rounded-lg bg-surface border border-borderSubtle text-xs font-mono tabular-nums text-inkPrimary';
    outputCostWrap.appendChild(outputCostInput);

    const saveParamsBtn = document.createElement('button');
    saveParamsBtn.type = 'button';
    saveParamsBtn.className = 'px-3 py-1.5 rounded-lg bg-elevated hover:bg-[#34373b] border border-borderSubtle text-xs font-medium text-inkPrimary';
    saveParamsBtn.textContent = 'Uygula';
    saveParamsBtn.addEventListener('click', async () => {
      try {
        await apiRequest(`/api/models/${model.id}`, {
          method: 'PATCH',
          body: JSON.stringify({
            temperature: Number(tInput.value),
            max_tokens: Number(mInput.value),
            top_p: Number(pInput.value),
            input_cost_per_million: Number(inputCostInput.value),
            output_cost_per_million: Number(outputCostInput.value),
          }),
        });
        await refreshModels();
        showToast(`${model.display_name} parametreleri güncellendi.`);
      } catch (err) {
        showToast(`Parametre hatası: ${err.message}`);
      }
    });

    paramsRow.appendChild(tWrap);
    paramsRow.appendChild(mWrap);
    paramsRow.appendChild(pWrap);
    paramsRow.appendChild(inputCostWrap);
    paramsRow.appendChild(outputCostWrap);
    paramsRow.appendChild(saveParamsBtn);

    paramsToggleBtn.addEventListener('click', () => {
      paramsRow.classList.toggle('hidden');
    });

    saveKeyBtn.addEventListener('click', async () => {
      const val = keyInput.value.trim();
      if (!val) {
        showToast('Kaydetmek için yeni bir API anahtarı girin.');
        return;
      }
      try {
        await apiRequest(`/api/models/${model.id}`, {
          method: 'PATCH',
          body: JSON.stringify({ api_key: val }),
        });
        keyInput.value = '';
        await refreshModels();
        showToast(`${model.display_name} API anahtarı kaydedildi.`);
      } catch (err) {
        showToast(`Anahtar kaydedilemedi: ${err.message}`);
      }
    });

    testBtn.addEventListener('click', async () => {
      testBtn.disabled = true;
      testBtn.textContent = 'Test ediliyor...';
      statusLine.classList.remove('hidden', 'text-emerald-400', 'text-red-400');
      statusLine.classList.add('text-inkMuted');
      statusLine.textContent = 'Bağlantı kontrol ediliyor...';

      try {
        const res = await apiRequest(`/api/models/${model.id}/test`, { method: 'POST' });
        const text = res.ok
          ? `✓ ${res.latency_ms} ms · ${res.message}`
          : `✗ ${res.latency_ms} ms · ${res.message}`;
        state.lastTestResults.set(model.id, { ok: Boolean(res.ok), text });
        await refreshModels();
      } catch (err) {
        const text = `✗ Test hatası: ${err.message}`;
        state.lastTestResults.set(model.id, { ok: false, text });
        statusLine.classList.remove('text-inkMuted');
        statusLine.classList.add('text-red-400');
        statusLine.textContent = text;
      } finally {
        testBtn.disabled = false;
        testBtn.textContent = 'Test Et';
      }
    });

    btnGroup.appendChild(saveKeyBtn);
    btnGroup.appendChild(testBtn);
    btnGroup.appendChild(paramsToggleBtn);
    keyRow.appendChild(keyInput);
    keyRow.appendChild(btnGroup);
    row.appendChild(keyRow);
    row.appendChild(statusLine);
    row.appendChild(paramsRow);

    dom.panelListModels.appendChild(row);
  });
}

async function moveModelByOffset(index, offset) {
  const target = index + offset;
  if (target < 0 || target >= state.models.length) return;
  const orderedIds = state.models.map((m) => m.id);
  const [item] = orderedIds.splice(index, 1);
  orderedIds.splice(target, 0, item);
  await persistReorder(orderedIds);
}

async function persistReorder(orderedIds) {
  try {
    state.models = await apiRequest('/api/models/reorder', {
      method: 'POST',
      body: JSON.stringify({ ordered_ids: orderedIds }),
    });
    renderModelsSideState();
    renderRoutingSelect();
    renderModelsModalList();
    renderArenaModelPicker();
  } catch (err) {
    showToast(`Sıralama güncellenemedi: ${err.message}`);
  }
}

function renderPresetsGrid() {
  dom.presetsGrid.innerHTML = '';
  for (const preset of state.presets) {
    const btn = document.createElement('button');
    btn.type = 'button';
    btn.className = 'text-left px-3 py-2 rounded-xl bg-canvas hover:bg-elevated border border-borderSubtle transition-colors space-y-0.5 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#4285f4]';
    const tierText = preset.tier.toUpperCase();
    btn.innerHTML = `
      <div class="text-xs font-semibold text-inkPrimary truncate">${escapeHtml(preset.name)}</div>
      <div class="text-[11px] font-mono text-inkMuted">${escapeHtml(tierText)}</div>
    `;
    btn.addEventListener('click', () => applyPresetToForm(preset));
    dom.presetsGrid.appendChild(btn);
  }
}

function applyPresetToForm(preset) {
  dom.addDisplayName.value = `${preset.name} (${preset.default_model_id})`;
  dom.addProviderType.value = preset.provider_type;
  dom.addModelId.value = preset.default_model_id;
  dom.addBaseUrl.value = preset.base_url;
  dom.addTier.value = preset.tier;

  if (preset.docs_url) {
    dom.presetDocsLink.href = preset.docs_url;
    dom.presetDocsLink.classList.remove('hidden');
  } else {
    dom.presetDocsLink.classList.add('hidden');
  }

  dom.presetPopularModels.innerHTML = '';
  if (preset.popular_models && preset.popular_models.length > 0) {
    dom.presetPopularModelsWrap.classList.remove('hidden');
    for (const modelId of preset.popular_models) {
      const chip = document.createElement('button');
      chip.type = 'button';
      chip.className = 'px-2.5 py-1 rounded-lg bg-canvas hover:bg-elevated border border-borderSubtle text-xs font-mono text-inkPrimary transition-colors';
      chip.textContent = modelId;
      chip.addEventListener('click', () => {
        dom.addModelId.value = modelId;
        dom.addDisplayName.value = `${preset.name} · ${modelId}`;
      });
      dom.presetPopularModels.appendChild(chip);
    }
  } else {
    dom.presetPopularModelsWrap.classList.add('hidden');
  }
}

// =========================================================================
// System Prompt & Params Modal + Sidebar Toggle
// =========================================================================

function syncOverrideFieldsUI() {
  const on = dom.overrideParamsCheck.checked;
  dom.genParamsFields.classList.toggle('opacity-50', !on);
  dom.genParamsFields.classList.toggle('pointer-events-none', !on);
}

function openSystemPromptModal() {
  dom.systemPromptTextarea.value = state.systemPrompt;
  dom.overrideParamsCheck.checked = state.overrideParams;
  dom.paramTemperature.value = String(state.genParams.temperature);
  dom.paramMaxTokens.value = String(state.genParams.max_tokens);
  dom.paramTopP.value = String(state.genParams.top_p);
  syncOverrideFieldsUI();
  dom.systemPromptModal.classList.remove('hidden');
  dom.systemPromptModal.classList.add('flex');
  dom.systemPromptTextarea.focus();
}

function closeSystemPromptModal() {
  dom.systemPromptModal.classList.add('hidden');
  dom.systemPromptModal.classList.remove('flex');
}

function closeMobileSidebar() {
  dom.sidebar.classList.remove('is-open-mobile');
  dom.sidebarBackdrop.classList.add('hidden');
}

function toggleSidebar() {
  if (window.innerWidth < 768) {
    const willOpen = !dom.sidebar.classList.contains('is-open-mobile');
    dom.sidebar.classList.toggle('is-open-mobile', willOpen);
    dom.sidebarBackdrop.classList.toggle('hidden', !willOpen);
  } else {
    dom.sidebar.classList.toggle('is-collapsed');
  }
}

function autoResizeTextarea() {
  dom.messageInput.style.height = 'auto';
  dom.messageInput.style.height = `${Math.min(dom.messageInput.scrollHeight, 192)}px`;
}

// =========================================================================
// Event Listeners
// =========================================================================

function bindEvents() {
  dom.promptTemplateSelect.addEventListener('change', () => {
    const template = state.promptTemplates.find(
      (item) => String(item.id) === dom.promptTemplateSelect.value,
    );
    if (!template) return;
    dom.messageInput.value = template.content;
    autoResizeTextarea();
    dom.messageInput.focus();
  });

  dom.savePromptTemplateBtn.addEventListener('click', async () => {
    const content = dom.messageInput.value.trim();
    if (!content) {
      showToast('Önce kaydedilecek prompt metnini yazın.');
      return;
    }
    const name = window.prompt('Prompt şablonu adı:');
    if (!name || !name.trim()) return;
    try {
      const template = await apiRequest('/api/prompts', {
        method: 'POST',
        body: JSON.stringify({ name, content }),
      });
      await loadPromptTemplates();
      dom.promptTemplateSelect.value = String(template.id);
      showToast('Prompt şablonu kaydedildi.');
    } catch (err) {
      showToast(`Şablon kaydedilemedi: ${err.message}`);
    }
  });

  dom.deletePromptTemplateBtn.addEventListener('click', async () => {
    const templateId = dom.promptTemplateSelect.value;
    if (!templateId) {
      showToast('Önce silinecek şablonu seçin.');
      return;
    }
    if (!window.confirm('Seçili prompt şablonu silinsin mi?')) return;
    try {
      await apiRequest(`/api/prompts/${templateId}`, { method: 'DELETE' });
      await loadPromptTemplates();
      showToast('Prompt şablonu silindi.');
    } catch (err) {
      showToast(`Şablon silinemedi: ${err.message}`);
    }
  });

  dom.usageBtn.addEventListener('click', showUsage);
  dom.closeUsageBtn.addEventListener('click', () => {
    dom.usageModal.classList.add('hidden');
    dom.usageModal.classList.remove('flex');
  });
  dom.usageModal.addEventListener('click', (event) => {
    if (event.target === dom.usageModal) {
      dom.usageModal.classList.add('hidden');
      dom.usageModal.classList.remove('flex');
    }
  });

  dom.backupBtn.addEventListener('click', () => {
    window.location.href = '/api/backup';
  });
  dom.restoreBtn.addEventListener('click', () => dom.restoreFileInput.click());
  dom.restoreFileInput.addEventListener('change', async () => {
    const file = dom.restoreFileInput.files?.[0];
    if (!file) return;
    if (!window.confirm('Geri yükleme mevcut veritabanının üzerine yazacak. Devam edilsin mi?')) {
      dom.restoreFileInput.value = '';
      return;
    }
    const formData = new FormData();
    formData.append('file', file);
    try {
      const response = await fetch('/api/backup/restore', {
        method: 'POST',
        body: formData,
      });
      if (!response.ok) {
        const data = await response.json();
        throw new Error(data.detail || `HTTP ${response.status}`);
      }
      showToast('Yedek geri yüklendi. Sayfa yenileniyor...');
      window.setTimeout(() => window.location.reload(), 700);
    } catch (err) {
      showToast(`Yedek geri yüklenemedi: ${err.message}`);
    } finally {
      dom.restoreFileInput.value = '';
    }
  });

  dom.toggleSidebarBtn.addEventListener('click', toggleSidebar);
  dom.closeSidebarMobileBtn.addEventListener('click', closeMobileSidebar);
  dom.sidebarBackdrop.addEventListener('click', closeMobileSidebar);
  dom.newChatBtn.addEventListener('click', startNewChat);

  dom.modeChatBtn.addEventListener('click', () => setWorkspaceMode('chat'));
  dom.modeArenaBtn.addEventListener('click', () => setWorkspaceMode('arena'));

  dom.chatSearchInput.addEventListener('input', () => {
    state.searchQuery = dom.chatSearchInput.value;
    clearTimeout(searchTimer);
    searchTimer = setTimeout(() => {
      refreshChats();
    }, 200);
  });

  dom.openModelsModalBtn.addEventListener('click', openModelsModal);
  dom.closeModelsModalBtn.addEventListener('click', closeModelsModal);
  dom.modelsModal.addEventListener('click', (e) => {
    if (e.target === dom.modelsModal) closeModelsModal();
  });

  dom.copyProxyUrlBtn.addEventListener('click', async () => {
    try {
      await navigator.clipboard.writeText(dom.proxyUrlText.textContent || '');
      showToast('Proxy adresi panoya kopyalandı.');
    } catch (_e) {
      showToast('Panoya kopyalanamadı.');
    }
  });

  dom.tabListModels.addEventListener('click', () => switchModalTab('list'));
  dom.tabAddModel.addEventListener('click', () => switchModalTab('add'));

  dom.routingSelect.addEventListener('change', () => {
    const val = dom.routingSelect.value;
    if (val.startsWith('pinned:')) {
      state.routingMode = 'pinned';
      state.pinnedModelId = Number(val.split(':')[1]);
    } else {
      state.routingMode = val;
      state.pinnedModelId = null;
    }
  });

  dom.systemPromptBtn.addEventListener('click', openSystemPromptModal);
  dom.closeSystemPromptBtn.addEventListener('click', closeSystemPromptModal);
  dom.cancelSystemPromptBtn.addEventListener('click', closeSystemPromptModal);
  dom.systemPromptModal.addEventListener('click', (e) => {
    if (e.target === dom.systemPromptModal) closeSystemPromptModal();
  });
  dom.overrideParamsCheck.addEventListener('change', syncOverrideFieldsUI);

  dom.resetSystemPromptBtn.addEventListener('click', () => {
    dom.systemPromptTextarea.value = DEFAULT_SYSTEM_PROMPT;
    dom.overrideParamsCheck.checked = false;
    dom.paramTemperature.value = '0.7';
    dom.paramMaxTokens.value = '4096';
    dom.paramTopP.value = '1.0';
    syncOverrideFieldsUI();
  });

  dom.systemPromptForm.addEventListener('submit', async (e) => {
    e.preventDefault();
    const nextPrompt = dom.systemPromptTextarea.value.trim() || DEFAULT_SYSTEM_PROMPT;
    state.systemPrompt = nextPrompt;
    state.overrideParams = dom.overrideParamsCheck.checked;
    state.genParams = {
      temperature: Number(dom.paramTemperature.value),
      max_tokens: Number(dom.paramMaxTokens.value),
      top_p: Number(dom.paramTopP.value),
    };
    if (state.activeChatId) {
      try {
        await apiRequest(`/api/chats/${state.activeChatId}/system-prompt`, {
          method: 'PATCH',
          body: JSON.stringify({ system_prompt: nextPrompt }),
        });
      } catch (err) {
        showToast(`Sistem komutu güncellenemedi: ${err.message}`);
        return;
      }
    }
    closeSystemPromptModal();
    showToast('Sistem komutu ve parametreler kaydedildi.');
  });

  dom.exportActiveMdBtn.addEventListener('click', () => {
    if (!state.activeChatId) return;
    window.location.href = `/api/chats/${state.activeChatId}/export?format=markdown`;
  });

  dom.addModelForm.addEventListener('submit', async (e) => {
    e.preventDefault();
    dom.addModelFeedback.classList.add('hidden');
    try {
      await apiRequest('/api/models', {
        method: 'POST',
        body: JSON.stringify({
          display_name: dom.addDisplayName.value,
          provider_type: dom.addProviderType.value,
          model_id: dom.addModelId.value,
          base_url: dom.addBaseUrl.value,
          tier: dom.addTier.value,
          api_key: dom.addApiKey.value,
          is_enabled: dom.addIsEnabled.checked,
        }),
      });
      dom.addModelForm.reset();
      dom.addIsEnabled.checked = true;
      dom.presetPopularModelsWrap.classList.add('hidden');
      dom.presetDocsLink.classList.add('hidden');
      await refreshModels();
      switchModalTab('list');
      showToast('Yeni model öncelik listesine eklendi.');
    } catch (err) {
      dom.addModelFeedback.textContent = err.message;
      dom.addModelFeedback.className = 'text-xs text-red-400';
    }
  });

  // Attachment upload, drag-drop, and clipboard image paste
  dom.attachFileBtn.addEventListener('click', () => dom.fileAttachmentInput.click());
  dom.fileAttachmentInput.addEventListener('change', async () => {
    await handleSelectedFiles(dom.fileAttachmentInput.files);
    dom.fileAttachmentInput.value = '';
  });

  dom.chatForm.addEventListener('dragover', (e) => {
    e.preventDefault();
    dom.chatForm.classList.add('border-[#4285f4]');
  });
  dom.chatForm.addEventListener('dragleave', () => {
    dom.chatForm.classList.remove('border-[#4285f4]');
  });
  dom.chatForm.addEventListener('drop', async (e) => {
    e.preventDefault();
    dom.chatForm.classList.remove('border-[#4285f4]');
    if (e.dataTransfer?.files?.length) {
      await handleSelectedFiles(e.dataTransfer.files);
    }
  });

  dom.messageInput.addEventListener('paste', async (e) => {
    const items = Array.from(e.clipboardData?.items || []);
    const imageFiles = items
      .filter((it) => it.kind === 'file' && IMAGE_MIMES.has(it.type))
      .map((it) => it.getAsFile())
      .filter(Boolean);
    if (imageFiles.length > 0) {
      await handleSelectedFiles(imageFiles);
    }
  });

  document.querySelectorAll('.quick-prompt-card').forEach((card) => {
    card.addEventListener('click', () => {
      const prompt = card.getAttribute('data-prompt') || '';
      sendPrompt(prompt);
    });
  });

  dom.messageInput.addEventListener('input', autoResizeTextarea);
  dom.messageInput.addEventListener('keydown', (e) => {
    if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) {
      e.preventDefault();
      if (!state.isStreaming) {
        sendPrompt(dom.messageInput.value);
      }
    }
  });

  dom.chatForm.addEventListener('submit', (e) => {
    e.preventDefault();
    if (state.isStreaming) {
      if (state.abortController) state.abortController.abort();
      return;
    }
    sendPrompt(dom.messageInput.value);
  });

  dom.sendOrStopBtn.addEventListener('click', () => {
    if (state.isStreaming && state.abortController) {
      state.abortController.abort();
    }
  });

  // Delegated Copy button for rendered code blocks (chat + arena)
  dom.chatViewport.addEventListener('click', async (e) => {
    const btn = e.target.closest('.code-copy-btn');
    if (!btn) return;
    const encoded = btn.getAttribute('data-copy-code') || '';
    let codeText = encoded;
    try {
      codeText = decodeURIComponent(encoded);
    } catch (_e) {
      // fallback to raw string if malformed
    }
    try {
      await navigator.clipboard.writeText(codeText);
      const original = btn.textContent;
      btn.textContent = 'Kopyalandı ✓';
      setTimeout(() => {
        btn.textContent = original;
      }, 1800);
    } catch (_err) {
      showToast('Panoya kopyalanamadı.');
    }
  });

  document.addEventListener('keydown', (e) => {
    if (e.key === 'Escape') {
      closeModelsModal();
      closeSystemPromptModal();
    }
  });
}

// =========================================================================
// Boot
// =========================================================================
configureMarkdown();
bindEvents();
loadInitialData();
