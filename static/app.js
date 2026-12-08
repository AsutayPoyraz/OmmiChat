/**
 * OmniChat Frontend Application (ES6+)
 * Handles SSE streaming, model priority ranking, health probes, and persistent chat UI.
 */

const DEFAULT_SYSTEM_PROMPT =
  'Sen yardımsever, net ve teknik açıdan güçlü bir yapay zeka asistanısın.';

const state = {
  models: [],
  presets: [],
  chats: [],
  activeChatId: null,
  activeMessages: [],
  systemPrompt: DEFAULT_SYSTEM_PROMPT,
  routingMode: 'priority',
  pinnedModelId: null,
  isStreaming: false,
  abortController: null,
  draggedModelId: null,
};

// DOM References
const dom = {
  sidebar: document.getElementById('sidebar'),
  sidebarBackdrop: document.getElementById('sidebarBackdrop'),
  toggleSidebarBtn: document.getElementById('toggleSidebarBtn'),
  closeSidebarMobileBtn: document.getElementById('closeSidebarMobileBtn'),
  newChatBtn: document.getElementById('newChatBtn'),
  chatList: document.getElementById('chatList'),
  chatCountBadge: document.getElementById('chatCountBadge'),
  openModelsModalBtn: document.getElementById('openModelsModalBtn'),
  enabledModelCounter: document.getElementById('enabledModelCounter'),
  routingSelect: document.getElementById('routingSelect'),
  systemPromptBtn: document.getElementById('systemPromptBtn'),
  exportActiveMdBtn: document.getElementById('exportActiveMdBtn'),
  chatViewport: document.getElementById('chatViewport'),
  welcomeScreen: document.getElementById('welcomeScreen'),
  messagesContainer: document.getElementById('messagesContainer'),
  chatForm: document.getElementById('chatForm'),
  messageInput: document.getElementById('messageInput'),
  sendOrStopBtn: document.getElementById('sendOrStopBtn'),
  modelsModal: document.getElementById('modelsModal'),
  closeModelsModalBtn: document.getElementById('closeModelsModalBtn'),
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
  toastBanner: document.getElementById('toastBanner'),
};

let toastTimer = null;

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

  // Escape raw HTML blocks/inline tags emitted by models to prevent XSS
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

    const encodedCode = encodeURIComponent(rawCode);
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

// =========================================================================
// Data Loading & State Sync
// =========================================================================

async function loadInitialData() {
  try {
    const [models, presets, chats] = await Promise.all([
      apiRequest('/api/models'),
      apiRequest('/api/presets'),
      apiRequest('/api/chats'),
    ]);
    state.models = models;
    state.presets = presets;
    state.chats = chats;
    renderModelsSideState();
    renderRoutingSelect();
    renderChatSidebar();
    renderPresetsGrid();
    renderModelsModalList();
  } catch (err) {
    showToast(`Veriler yüklenemedi: ${err.message}`);
  }
}

async function refreshModels() {
  state.models = await apiRequest('/api/models');
  renderModelsSideState();
  renderRoutingSelect();
  renderModelsModalList();
}

async function refreshChats() {
  state.chats = await apiRequest('/api/chats');
  renderChatSidebar();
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
// Sidebar & Chat History
// =========================================================================

function renderChatSidebar() {
  dom.chatCountBadge.textContent = String(state.chats.length);
  dom.chatList.innerHTML = '';

  if (state.chats.length === 0) {
    const emptyNote = document.createElement('p');
    emptyNote.className = 'px-3 py-6 text-xs text-center text-inkMuted';
    emptyNote.textContent = 'Henüz kayıtlı sohbet yok.';
    dom.chatList.appendChild(emptyNote);
    return;
  }

  for (const chat of state.chats) {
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

    actionsWrap.appendChild(exportBtn);
    actionsWrap.appendChild(deleteBtn);
    row.appendChild(openBtn);
    row.appendChild(actionsWrap);
    dom.chatList.appendChild(row);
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
    dom.exportActiveMdBtn.classList.remove('hidden');
    renderChatSidebar();
    renderChatMessages();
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
  dom.exportActiveMdBtn.classList.add('hidden');
  renderChatSidebar();
  renderChatMessages();
  closeMobileSidebar();
  dom.messageInput.focus();
}

// =========================================================================
// Chat Rendering & Telemetry Badges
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
    model_used: msg.model_used,
    latency_ms: msg.latency_ms,
    fallback_logs: msg.fallback_logs || [],
  });

  return { wrapper, contentEl, metaRow, fallbackDetails };
}

function updateAssistantTelemetry(metaRow, fallbackDetails, { model_used, latency_ms, fallback_logs }) {
  metaRow.innerHTML = '';
  fallbackDetails.innerHTML = '';

  if (model_used) {
    const telemetryChip = document.createElement('span');
    telemetryChip.className = 'inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg bg-surface border border-borderSubtle text-xs text-inkMuted font-mono tabular-nums';
    const latencyLabel = latency_ms && latency_ms > 0 ? `${latency_ms} ms` : 'akıyor...';
    telemetryChip.textContent = `⚡ ${model_used} • ${latencyLabel}`;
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

function renderChatMessages() {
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
      const row = document.createElement('div');
      row.className = 'flex justify-end';
      const bubble = document.createElement('div');
      bubble.className = 'max-w-[85%] sm:max-w-[75%] rounded-2xl bg-elevated border border-borderSubtle/70 px-4 py-3 text-sm sm:text-[15px] text-inkPrimary whitespace-pre-wrap leading-relaxed';
      bubble.textContent = msg.content;
      row.appendChild(bubble);
      dom.messagesContainer.appendChild(row);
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
// SSE Streaming & Abort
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

async function sendPrompt(rawText) {
  const text = rawText.trim();
  if (!text || state.isStreaming) return;

  dom.messageInput.value = '';
  autoResizeTextarea();

  state.activeMessages.push({ role: 'user', content: text });
  renderChatMessages();

  const assistantPlaceholder = {
    role: 'assistant',
    content: '',
    model_used: 'Yönlendiriliyor...',
    latency_ms: 0,
    fallback_logs: [],
  };
  const liveNodes = createAssistantMessageNode(assistantPlaceholder, { streaming: true });
  dom.messagesContainer.appendChild(liveNodes.wrapper);
  scrollToBottom();

  const controller = new AbortController();
  state.abortController = controller;
  setStreamingUI(true);

  let accumulatedText = '';
  let currentMeta = {
    model_used: '',
    fallback_logs: [],
  };

  try {
    const response = await fetch('/api/chat/stream', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      signal: controller.signal,
      body: JSON.stringify({
        chat_id: state.activeChatId,
        message: text,
        routing_mode: state.routingMode,
        pinned_model_id: state.routingMode === 'pinned' ? state.pinnedModelId : null,
        system_prompt: state.systemPrompt,
      }),
    });

    if (!response.ok || !response.body) {
      throw new Error(`Sunucu akış hatası (HTTP ${response.status})`);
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

      if (eventName === 'meta') {
        currentMeta.model_used = payload.model_used || '';
        currentMeta.fallback_logs = payload.fallback_logs || [];
        updateAssistantTelemetry(liveNodes.metaRow, liveNodes.fallbackDetails, {
          model_used: currentMeta.model_used,
          latency_ms: 0,
          fallback_logs: currentMeta.fallback_logs,
        });
      } else if (eventName === 'token') {
        accumulatedText += payload.text || '';
        liveNodes.contentEl.innerHTML = renderMarkdownSafe(accumulatedText);
        scrollToBottom();
      } else if (eventName === 'done') {
        finishedCleanly = true;
        liveNodes.contentEl.classList.remove('streaming-cursor');
        updateAssistantTelemetry(liveNodes.metaRow, liveNodes.fallbackDetails, {
          model_used: payload.model_used || currentMeta.model_used,
          latency_ms: payload.latency_ms || 0,
          fallback_logs: payload.fallback_logs || currentMeta.fallback_logs,
        });
        state.activeMessages.push({
          id: payload.message_id,
          role: 'assistant',
          content: accumulatedText,
          model_used: payload.model_used || currentMeta.model_used,
          latency_ms: payload.latency_ms || 0,
          fallback_logs: payload.fallback_logs || currentMeta.fallback_logs,
        });
      } else if (eventName === 'error') {
        finishedCleanly = true;
        liveNodes.wrapper.remove();
        const errMsg = {
          role: 'assistant',
          isError: true,
          content: payload.message || 'Bilinmeyen akış hatası.',
          fallback_logs: payload.fallback_logs || [],
        };
        state.activeMessages.push(errMsg);
        dom.messagesContainer.appendChild(
          renderDiagnosticErrorNode(errMsg.content, errMsg.fallback_logs)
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
        fallback_logs: currentMeta.fallback_logs,
      });
    }

    await Promise.all([refreshChats(), refreshModels()]);
  } catch (err) {
    liveNodes.contentEl.classList.remove('streaming-cursor');
    if (err.name === 'AbortError') {
      if (accumulatedText) {
        state.activeMessages.push({
          role: 'assistant',
          content: accumulatedText,
          model_used: currentMeta.model_used || 'Durduruldu',
          latency_ms: 0,
          fallback_logs: currentMeta.fallback_logs,
        });
      } else {
        liveNodes.wrapper.remove();
      }
      showToast('Yanıt akışı durduruldu.');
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
    }
  } finally {
    state.abortController = null;
    setStreamingUI(false);
  }
}

// =========================================================================
// Model Ranking & API Modal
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

  state.models.forEach((model, index) => {
    const row = document.createElement('div');
    row.className = 'model-row rounded-2xl bg-canvas/85 border border-borderSubtle p-3.5 sm:p-4 space-y-3 transition-colors';
    row.draggable = true;
    row.dataset.modelId = String(model.id);

    // Drag-and-drop handlers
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

    // Top Header Line
    const topLine = document.createElement('div');
    topLine.className = 'flex flex-wrap items-center justify-between gap-3';

    const leftInfo = document.createElement('div');
    leftInfo.className = 'flex items-center gap-2.5 min-w-0';

    const dragHandle = document.createElement('span');
    dragHandle.className = 'cursor-grab active:cursor-grabbing text-inkMuted hover:text-inkPrimary px-1 select-none';
    dragHandle.title = 'Sürükleyerek sırala';
    dragHandle.setAttribute('aria-hidden', 'true');
    dragHandle.textContent = '⋮⋮';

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

    const subMeta = document.createElement('div');
    subMeta.className = 'text-xs text-inkMuted font-mono tabular-nums truncate mt-0.5';
    const latencyStr = model.avg_latency_ms > 0 ? ` · ${model.avg_latency_ms} ms ort.` : '';
    const statsStr = (model.success_count + model.fail_count) > 0
      ? ` · ${model.success_count} başarılı / ${model.fail_count} hata`
      : '';
    subMeta.textContent = `${model.provider_type} · ${model.model_id}${latencyStr}${statsStr}`;

    titleWrap.appendChild(nameRow);
    titleWrap.appendChild(subMeta);

    leftInfo.appendChild(dragHandle);
    leftInfo.appendChild(orderNum);
    leftInfo.appendChild(titleWrap);

    // Controls: Up, Down, Enable Toggle, Delete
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

    // Bottom Line: Inline API Key + Save + Live Probe Test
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

    const statusLine = document.createElement('div');
    statusLine.className = 'hidden text-xs font-mono px-1';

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
        statusLine.classList.remove('text-inkMuted');
        if (res.ok) {
          statusLine.classList.add('text-emerald-400');
          statusLine.textContent = `✓ ${res.latency_ms} ms · ${res.message}`;
        } else {
          statusLine.classList.add('text-red-400');
          statusLine.textContent = `✗ ${res.latency_ms} ms · ${res.message}`;
        }
        // Update stats lightly without destroying current statusLine
        state.models = await apiRequest('/api/models');
        renderModelsSideState();
      } catch (err) {
        statusLine.classList.remove('text-inkMuted');
        statusLine.classList.add('text-red-400');
        statusLine.textContent = `✗ Test hatası: ${err.message}`;
      } finally {
        testBtn.disabled = false;
        testBtn.textContent = 'Test Et';
      }
    });

    btnGroup.appendChild(saveKeyBtn);
    btnGroup.appendChild(testBtn);
    keyRow.appendChild(keyInput);
    keyRow.appendChild(btnGroup);
    row.appendChild(keyRow);
    row.appendChild(statusLine);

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
// System Prompt Modal & Sidebar Toggle
// =========================================================================

function openSystemPromptModal() {
  dom.systemPromptTextarea.value = state.systemPrompt;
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
  dom.toggleSidebarBtn.addEventListener('click', toggleSidebar);
  dom.closeSidebarMobileBtn.addEventListener('click', closeMobileSidebar);
  dom.sidebarBackdrop.addEventListener('click', closeMobileSidebar);
  dom.newChatBtn.addEventListener('click', startNewChat);

  dom.openModelsModalBtn.addEventListener('click', openModelsModal);
  dom.closeModelsModalBtn.addEventListener('click', closeModelsModal);
  dom.modelsModal.addEventListener('click', (e) => {
    if (e.target === dom.modelsModal) closeModelsModal();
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

  dom.resetSystemPromptBtn.addEventListener('click', () => {
    dom.systemPromptTextarea.value = DEFAULT_SYSTEM_PROMPT;
  });

  dom.systemPromptForm.addEventListener('submit', async (e) => {
    e.preventDefault();
    const nextPrompt = dom.systemPromptTextarea.value.trim() || DEFAULT_SYSTEM_PROMPT;
    state.systemPrompt = nextPrompt;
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
    showToast('Sistem komutu kaydedildi.');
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
      await refreshModels();
      switchModalTab('list');
      showToast('Yeni model öncelik listesine eklendi.');
    } catch (err) {
      dom.addModelFeedback.textContent = err.message;
      dom.addModelFeedback.className = 'text-xs text-red-400';
    }
  });

  // Quick-start prompt cards
  document.querySelectorAll('.quick-prompt-card').forEach((card) => {
    card.addEventListener('click', () => {
      const prompt = card.getAttribute('data-prompt') || '';
      sendPrompt(prompt);
    });
  });

  // Auto-resize & Enter-to-send
  dom.messageInput.addEventListener('input', autoResizeTextarea);
  dom.messageInput.addEventListener('keydown', (e) => {
    if (e.key === 'Enter' && !e.shiftKey) {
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

  // Delegated Copy button for rendered code blocks
  dom.messagesContainer.addEventListener('click', async (e) => {
    const btn = e.target.closest('.code-copy-btn');
    if (!btn) return;
    const encoded = btn.getAttribute('data-copy-code') || '';
    const codeText = decodeURIComponent(encoded);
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

  // Close modals on Escape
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
