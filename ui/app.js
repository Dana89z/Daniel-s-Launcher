const api = () => window.pywebview.api;

const BRAND_LOGO_SVG = `
  <svg viewBox="0 0 28 28" fill="none" xmlns="http://www.w3.org/2000/svg">
    <path d="M14 2.5L24 8.25V19.75L14 25.5L4 19.75V8.25L14 2.5Z" fill="currentColor" fill-opacity="0.16" stroke="currentColor" stroke-width="2" stroke-linejoin="round"/>
    <path d="M14 2.5V14M14 14L24 8.25M14 14L4 8.25" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round"/>
    <path d="M14 14V25.5" stroke="currentColor" stroke-width="2" stroke-linecap="round"/>
    <circle cx="14" cy="14" r="2.6" fill="currentColor"/>
  </svg>
`;

const FALLBACK_MC_VERSIONS = [
  "1.21.4", "1.21.3", "1.21.1", "1.21", "1.20.6", "1.20.4", "1.20.2", "1.20.1",
  "1.19.4", "1.19.2", "1.18.2", "1.17.1", "1.16.5", "1.12.2", "1.8.9", "1.7.10"
];

const AVATAR_GRADIENTS = [
  "linear-gradient(135deg, #6366f1, #8b5cf6)",
  "linear-gradient(135deg, #10b981, #059669)",
  "linear-gradient(135deg, #3b82f6, #2563eb)",
  "linear-gradient(135deg, #f59e0b, #d97706)",
  "linear-gradient(135deg, #ec4899, #db2777)",
  "linear-gradient(135deg, #06b6d4, #0891b2)",
  "linear-gradient(135deg, #ef4444, #dc2626)",
  "linear-gradient(135deg, #84cc16, #65a30d)"
];

const THEMES = [
  { id: "modrinth-dark", name: "Classic Dark", bg: "#16181c", card: "#26292f", accent: "#1bd96a" },
  { id: "amoled", name: "AMOLED Black", bg: "#000000", card: "#0a0a0c", accent: "#1bd96a" },
  { id: "midnight", name: "Midnight Blue", bg: "#060b18", card: "#0e1833", accent: "#3b82f6" },
  { id: "emerald", name: "Emerald Night", bg: "#08120e", card: "#12241c", accent: "#1bd96a" },
  { id: "obsidian", name: "Obsidian Purple", bg: "#0b0714", card: "#160f29", accent: "#a855f7" },
  { id: "crimson", name: "Crimson Night", bg: "#12070a", card: "#230f15", accent: "#f43f5e" },
  { id: "cyber", name: "Cyber Cyan", bg: "#051116", card: "#0b2029", accent: "#06b6d4" },
  { id: "sunset", name: "Sunset Amber", bg: "#140d07", card: "#25180d", accent: "#f59e0b" },
  { id: "nord", name: "Nordic Frost", bg: "#161b24", card: "#232b38", accent: "#88c0d0" },
  { id: "sakura", name: "Sakura Rose", bg: "#150b14", card: "#281625", accent: "#ec4899" },
  { id: "light", name: "Clean Daylight", bg: "#f3f5f8", card: "#ffffff", accent: "#16a34a" }
];

const state = {
  settings: {},
  sysInfo: {
    ram_total_mb: 16384,
    ram_total_gb: 16,
    os_name: "Windows",
    launcher_version: "1.1.0-beta.1",
    release_channel: "beta",
    app_dir: "",
    storage: null,
    can_create_server: true
  },
  instances: [],
  recentServers: [],
  serversFilter: "__ALL__",
  featuredModpacks: null,
  projectCache: {},
  storageInfo: null,
  javaInfo: null,
  mcVersions: [],
  mcAllVersions: [],
  supportedMcCache: {},
  discoverMcVerSearch: "",
  discoverShowSnapshots: false,
  mcVersionsLoading: false,
  history: [],
  historyIndex: -1,
  route: { view: "home" },
  discover: {
    type: "modpack",
    query: "",
    sort: "relevance",
    limit: 20,
    page: 1,
    gameVersions: [],
    loaders: [],
    categories: [],
    hideInstalled: false,
    targetInstance: null,
    installedItems: [],
    installedSearch: "",
    installedShowAll: false,
    installedLoading: false,
    results: { hits: [], total_hits: 0 },
    loading: false
  },
  serversPageTab: "saved",
  selectedHostedServer: null,
  activeServerDashName: null,
  pendingServerInstall: null,
  serverDashTab: "console",
  consoleShowPlayit: false,
  createServerForInstance: null,
  createServerHub: false,
  hostedRunning: [],
  runningDetails: [],
  hostedRunningDetails: [],
  runningPopoverOpen: false,
  modpackTab: "export",
  modpackExportResult: null,
  modpackImportPreview: null,
  instanceTab: "content",
  contentFilter: "all",
  contentSearch: "",
  currentSubPath: "",
  editingFile: null,
  projectTab: "description",
  renderSeq: 0,
  discoverSeq: 0,
  modalSeq: 0,
  tasks: [],
  tasksPopoverOpen: false,
  seenFinishedTasks: new Set(),
  seenCrashes: new Set(),
  crashQueue: [],
  crashDialogOpen: false,
  missingQueue: [],
  polling: false
};

function esc(str) {
  return String(str || "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function fmtBytes(b) {
  if (!b || b <= 0) return "0 B";
  const units = ["B", "KB", "MB", "GB"];
  let i = 0;
  let v = b;
  while (v >= 1024 && i < units.length - 1) {
    v /= 1024;
    i++;
  }
  return `${v.toFixed(i === 0 ? 0 : 1)} ${units[i]}`;
}

function fmtNum(n) {
  if (!n) return "0";
  if (n >= 1000000) return (n / 1000000).toFixed(2) + "M";
  if (n >= 1000) return (n / 1000).toFixed(1) + "K";
  return String(n);
}

function fmtTimeAgo(iso) {
  if (!iso) return "";
  const diff = Math.max(0, (Date.now() - new Date(iso).getTime()) / 1000);
  if (diff < 3600) return `${Math.max(1, Math.floor(diff / 60))}m ago`;
  if (diff < 86400) return `${Math.floor(diff / 3600)}h ago`;
  if (diff < 2592000) return `${Math.floor(diff / 86400)}d ago`;
  return `${Math.floor(diff / 2592000)}mo ago`;
}

function fmtPlayTime(sec) {
  if (!sec || sec < 60) return "Never played";
  const mins = Math.floor(sec / 60);
  if (mins < 60) return `${mins}m played`;
  return `${(mins / 60).toFixed(1)}h played`;
}

function fmtDuration(sec) {
  const s = Math.max(0, Math.floor(Number(sec) || 0));
  const h = Math.floor(s / 3600);
  const m = Math.floor((s % 3600) / 60);
  const r = s % 60;
  if (h > 0) return `${h}h ${String(m).padStart(2, "0")}m`;
  if (m > 0) return `${m}m ${String(r).padStart(2, "0")}s`;
  return `${r}s`;
}

function fmtRam(mb) {
  const n = Number(mb) || 0;
  if (n >= 1024) return `${(n / 1024).toFixed(2)} GB`;
  return `${Math.round(n)} MB`;
}

function toast(msg, isErr = false) {
  const root = document.getElementById("toast-container");
  const el = document.createElement("div");
  el.className = "toast" + (isErr ? " err" : "");
  el.textContent = msg;
  root.appendChild(el);
  setTimeout(() => el.remove(), 3800);
}

async function safeCall(fn, errPrefix = "Action failed") {
  try {
    return await fn();
  } catch (e) {
    const msg = e && e.message ? e.message : String(e);
    toast(`${errPrefix}: ${msg}`, true);
    return null;
  }
}

async function withBusyButton(btn, fn) {
  if (!btn || btn.disabled) return;
  btn.disabled = true;
  try {
    return await fn();
  } finally {
    if (btn.isConnected) btn.disabled = false;
  }
}

async function copyText(text) {
  try {
    if (navigator.clipboard && navigator.clipboard.writeText) {
      await navigator.clipboard.writeText(text);
      return true;
    }
  } catch (e) {}
  try {
    const ta = document.createElement("textarea");
    ta.value = text;
    ta.style.position = "fixed";
    ta.style.opacity = "0";
    document.body.appendChild(ta);
    ta.select();
    document.execCommand("copy");
    ta.remove();
    return true;
  } catch (e) {
    return false;
  }
}

function applyAppearance(s) {
  const theme = s.theme || "modrinth-dark";
  document.documentElement.setAttribute("data-theme", theme);
  document.body.classList.toggle("liquid-glass", Boolean(s.liquid_glass));
  document.body.classList.toggle("easy-mode", Boolean(s.easy_mode));
  const easyBtn = document.getElementById("easy-toggle");
  if (easyBtn) easyBtn.setAttribute("aria-checked", s.easy_mode ? "true" : "false");
  renderStatusbar();
  if (s.accent) {
    document.documentElement.style.setProperty("--accent", s.accent);
  } else {
    document.documentElement.style.removeProperty("--accent");
  }
}

const LOADER_LABELS = { fabric: "Fabric", forge: "Forge", neoforge: "NeoForge", quilt: "Quilt", vanilla: "Vanilla" };
const UI_ICONS = {
  folder: `<svg class="ui-ico" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round"><path d="M3 6.5A1.5 1.5 0 0 1 4.5 5h4.6l2 2.2h8.4A1.5 1.5 0 0 1 21 8.7v9.8a1.5 1.5 0 0 1-1.5 1.5h-15A1.5 1.5 0 0 1 3 18.5z"/></svg>`,
  file: `<svg class="ui-ico" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round"><path d="M6 3h8l4 4v14H6z"/><path d="M14 3v4h4"/></svg>`,
  zip: `<svg class="ui-ico" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round"><path d="M6 3h8l4 4v14H6z"/><path d="M11 6h1M11 9h1M11 12h1M10.5 15h2v3h-2z"/></svg>`,
  warn: `<svg class="ui-ico" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round"><path d="M12 3l9.5 17h-19z"/><path d="M12 10v4M12 17v.5"/></svg>`,
  world: `<svg class="ui-ico" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><circle cx="12" cy="12" r="9"/><path d="M3 12h18M12 3c2.8 3 2.8 15 0 18M12 3c-2.8 3-2.8 15 0 18"/></svg>`,
  cube: `<svg class="ui-ico" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round"><path d="M12 2.8l8 4.6v9.2l-8 4.6-8-4.6V7.4z"/><path d="M4 7.4l8 4.6 8-4.6M12 12v9.2"/></svg>`,
  search: `<svg class="ui-ico" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><circle cx="11" cy="11" r="7"/><path d="M20 20l-3.5-3.5"/></svg>`,
  upload: `<svg class="ui-ico" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M12 16V4M7 9l5-5 5 5"/><path d="M4 16v3a1 1 0 0 0 1 1h14a1 1 0 0 0 1-1v-3"/></svg>`,
  download: `<svg class="ui-ico" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M12 4v12M7 11l5 5 5-5"/><path d="M4 16v3a1 1 0 0 0 1 1h14a1 1 0 0 0 1-1v-3"/></svg>`,
};

const PLAY_ICON_SVG = `<svg viewBox="0 0 24 24" fill="currentColor" stroke="none"><path d="M7 4.5v15a1 1 0 0 0 1.52.85l12-7.5a1 1 0 0 0 0-1.7l-12-7.5A1 1 0 0 0 7 4.5z"/></svg>`;
const TRASH_ICON_SVG = `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M3 6h18"/><path d="M8 6V4a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2"/><path d="M19 6l-1 14a2 2 0 0 1-2 2H8a2 2 0 0 1-2-2L5 6"/><path d="M10 11v6M14 11v6"/></svg>`;

function loaderBadge(loader) {
  const key = String(loader || "vanilla").toLowerCase();
  return `<span class="loader-badge" data-loader="${esc(key)}">${esc(LOADER_LABELS[key] || loader || "Vanilla")}</span>`;
}

function instanceMetaHtml(inst, extra = "") {
  return `${loaderBadge(inst.loader)}<span class="inst-meta-text">${esc(inst.mc_version)} · ${inst.mods_count} mods${extra}</span>`;
}

function renderAvatar(inst, sizeClass = "inst-avatar") {
  if (inst.icon) {
    return `<div class="${sizeClass}"><img src="${inst.icon}" alt="" /></div>`;
  }
  const grad = AVATAR_GRADIENTS[(inst.icon_seed || 0) % AVATAR_GRADIENTS.length];
  const letter = esc((inst.name || "?")[0].toUpperCase());
  return `<div class="${sizeClass}" style="background:${grad};">${letter}</div>`;
}

function sanitizeAndRenderBody(raw) {
  if (!raw) return "<p>No description available.</p>";
  let txt = String(raw);
  txt = txt.replace(/<(iframe|script|style)[^>]*>[\s\S]*?<\/\1>/gi, "");
  txt = txt.replace(/!\[([^\]]*)\]\((https?:\/\/[^\s)]+)\)/gi, '<img src="$2" alt="$1" />');
  txt = txt.replace(/\[([^\]]+)\]\((https?:\/\/[^\s)]+)\)/gi, '<a data-ext="$2">$1</a>');
  txt = txt.replace(/^###\s+(.+)$/gm, "<h3>$1</h3>");
  txt = txt.replace(/^##\s+(.+)$/gm, "<h2>$1</h2>");
  txt = txt.replace(/^#\s+(.+)$/gm, "<h1>$1</h1>");
  txt = txt.replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>");
  txt = txt.replace(/`([^`]+)`/g, "<code>$1</code>");
  txt = txt.replace(/^[\-\*]\s+(.+)$/gm, "<li>$1</li>");

  const doc = new DOMParser().parseFromString(`<div>${txt}</div>`, "text/html");
  const allowed = new Set(["DIV", "P", "BR", "H1", "H2", "H3", "H4", "STRONG", "B", "EM", "I", "U", "CODE", "PRE", "UL", "OL", "LI", "A", "IMG", "BLOCKQUOTE", "HR"]);

  function cleanNode(node) {
    if (node.nodeType === Node.TEXT_NODE) return;
    if (node.nodeType !== Node.ELEMENT_NODE) {
      node.remove();
      return;
    }
    if (!allowed.has(node.tagName)) {
      const frag = document.createDocumentFragment();
      while (node.firstChild) frag.appendChild(node.firstChild);
      node.replaceWith(frag);
      return;
    }
    const attrs = Array.from(node.attributes);
    for (const a of attrs) {
      const k = a.name.toLowerCase();
      if (node.tagName === "A" && (k === "href" || k === "data-ext")) {
        const href = a.value;
        if (href.startsWith("http://") || href.startsWith("https://")) {
          node.setAttribute("data-ext", href);
          node.removeAttribute("href");
        } else {
          node.removeAttribute(a.name);
        }
      } else if (node.tagName === "IMG" && (k === "src" || k === "alt")) {
        if (k === "src" && !a.value.startsWith("http://") && !a.value.startsWith("https://")) {
          node.remove();
          return;
        }
      } else {
        node.removeAttribute(a.name);
      }
    }
    Array.from(node.childNodes).forEach(cleanNode);
  }

  cleanNode(doc.body.firstChild);
  let html = doc.body.firstChild.innerHTML;
  html = html.replace(/<p>(\s|&nbsp;|<br\s*\/?>)*<\/p>/gi, "");
  if (!/<(p|h1|h2|h3|ul|ol|div)/i.test(html)) {
    html = html
      .split(/\n{2,}/)
      .map((p) => `<p>${p.replace(/\n/g, "<br/>")}</p>`)
      .join("");
  }
  return html;
}

function navigate(route, push = true) {
  if (push) {
    state.history = state.history.slice(0, state.historyIndex + 1);
    state.history.push(JSON.parse(JSON.stringify(route)));
    state.historyIndex = state.history.length - 1;
  }
  state.route = route;
  if (route.view === "instance") {
    state.currentSubPath = "";
    state.editingFile = null;
  }
  if (route.view === "project") {
    state.projectTab = "description";
  }
  closeTasksPopover();
  closeRunningPopover();
  closeContextMenu();
  const menuNames = {
    home: "Home",
    discover: "Discover",
    library: "Library",
    "host-servers": "Host Servers",
    shared: "Shared Servers",
    modpacks: "Modpacks",
    servers: "Saved Servers",
    screenshots: "Screenshots",
    instance: route.name || "Instance",
    project: route.title || "Modrinth"
  };
  try {
    api().set_discord_menu(menuNames[route.view] || "Home").catch(() => {});
  } catch (e) {}
  renderAll();
}

function closeContextMenu() {
  const m = document.getElementById("context-menu");
  if (m) {
    m.classList.add("hidden");
    m.innerHTML = "";
  }
}

function openDiscoverForInstance(inst, contentType = "mod") {
  state.discover.targetInstance = inst.name;
  state.discover.type = contentType;
  state.discover.gameVersions = inst.mc_version ? [inst.mc_version] : [];
  state.discover.loaders = inst.loader && inst.loader !== "vanilla" ? [inst.loader] : [];
  state.discover.page = 1;
  state.discover.installedSearch = "";
  state.discover.installedItems = [];
  state.discover.results._loaded = false;
  navigate({ view: "discover" });
}

function normModKey(s) {
  return String(s || "")
    .toLowerCase()
    .replace(/[^a-z0-9]/g, "");
}

function findInstalledMatch(hitOrProj, pType) {
  if (!state.discover.targetInstance || pType === "modpack") return null;
  const items = (state.discover.installedItems || []).filter((i) => i.type === pType);
  if (!items.length) return null;
  const pid = String((hitOrProj && (hitOrProj.project_id || hitOrProj.id)) || "").trim();
  const rawSlug = String((hitOrProj && hitOrProj.slug) || "").trim().toLowerCase();
  const slugKey = normModKey(rawSlug);
  const titleKey = normModKey(hitOrProj && hitOrProj.title);

  if (pid) {
    const byId = items.find((i) => i.project_id && i.project_id === pid);
    if (byId) return byId;
  }
  if (slugKey) {
    const bySlug = items.find((i) => (i.slug && normModKey(i.slug) === slugKey) || (i.mod_id && normModKey(i.mod_id) === slugKey));
    if (bySlug) return bySlug;
  }
  if (titleKey.length >= 3) {
    const byTitle = items.find((i) => normModKey(i.display_name) === titleKey);
    if (byTitle) return byTitle;
  }
  if (rawSlug.length >= 3) {
    const byFile = items.find((i) => {
      const stem = String(i.name || "").toLowerCase().replace(/\.(jar|zip)$/i, "");
      if (!stem.startsWith(rawSlug)) return false;
      const next = stem.slice(rawSlug.length, rawSlug.length + 1);
      return !next || "-_.+ 0123456789".includes(next);
    });
    if (byFile) return byFile;
  }
  return null;
}

async function loadDiscoverInstalled() {
  const target = state.discover.targetInstance;
  if (!target) {
    state.discover.installedItems = [];
    renderDiscoverInstalledSideCard();
    return [];
  }
  state.discover.installedLoading = true;
  const res = (await safeCall(() => api().list_instance_content(target), "Failed to load installed content")) || [];
  state.discover.installedLoading = false;
  if (state.discover.targetInstance !== target) return [];
  state.discover.installedItems = Array.isArray(res) ? res : [];
  renderDiscoverInstalledSideCard();
  if (state.route.view === "discover" && document.getElementById("disc-results")) {
    renderDiscoverResults();
  }
  if (state.route.view === "project" && document.getElementById("proj-action-bar") && state._activeProject) {
    renderProjectActionBar();
  }
  return state.discover.installedItems;
}

function setDiscoverTargetInstance(instName) {
  const inst = instName ? state.instances.find((i) => i.name === instName) : null;
  state.discover.targetInstance = inst ? inst.name : null;
  state.discover.installedItems = [];
  state.discover.installedSearch = "";
  if (inst) {
    state.discover.gameVersions = inst.mc_version ? [inst.mc_version] : [];
    state.discover.loaders = inst.loader && inst.loader !== "vanilla" ? [inst.loader] : [];
  } else {
    state.discover.gameVersions = [];
    state.discover.loaders = [];
  }
  state.discover.page = 1;
  state.discover.results._loaded = false;
  if (state.route.view === "discover") renderAll();
}

function openInstanceContextMenu(e, instName) {
  e.preventDefault();
  e.stopPropagation();
  const inst = state.instances.find((i) => i.name === instName);
  if (!inst) return;
  closeTasksPopover();
  const menu = document.getElementById("context-menu");
  menu.innerHTML = `
    ${
      inst.running
        ? `<button class="ctx-item stop" id="ctx-play">
            <svg viewBox="0 0 24 24" fill="currentColor"><rect x="6" y="6" width="12" height="12" rx="2"></rect></svg>
            <span>Stop</span>
          </button>`
        : `<button class="ctx-item play" id="ctx-play">
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linejoin="round"><polygon points="6 4 20 12 6 20 6 4"></polygon></svg>
            <span>Play</span>
          </button>`
    }
    <div class="ctx-divider"></div>
    <button class="ctx-item" id="ctx-view">
      <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M1 12s4-8 11-8 11 8 11 8-4 8-11 8-11-8-11-8z"></path><circle cx="12" cy="12" r="3"></circle></svg>
      <span>View instance</span>
    </button>
    <button class="ctx-item" id="ctx-folder">
      <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M22 19a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h5l2 3h9a2 2 0 0 1 2 2z"></path></svg>
      <span>Open folder</span>
    </button>
    <div class="ctx-divider"></div>
    <button class="ctx-item" id="ctx-mods">
      <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"></path><polyline points="7 10 12 15 17 10"></polyline><line x1="12" y1="15" x2="12" y2="3"></line></svg>
      <span>Download mods</span>
    </button>
    <button class="ctx-item" id="ctx-import">
      <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M22 19a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h5l2 3h9a2 2 0 0 1 2 2z"></path><line x1="12" y1="11" x2="12" y2="17"></line><polyline points="9 14 12 11 15 14"></polyline></svg>
      <span>Import local content</span>
    </button>
    <button class="ctx-item" id="ctx-server">
      <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><rect x="2" y="3" width="20" height="8" rx="2"></rect><rect x="2" y="13" width="20" height="8" rx="2"></rect><line x1="6" y1="7" x2="6.01" y2="7"></line><line x1="6" y1="17" x2="6.01" y2="17"></line></svg>
      <span>Host server</span>
    </button>
    <button class="ctx-item" id="ctx-settings">
      <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="12" cy="12" r="3"></circle><path d="M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 0 1 0 2.83 2 2 0 0 1-2.83 0l-.06-.06a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 0 1-4 0v-.09A1.65 1.65 0 0 0 9 19.4a1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 0 1-2.83-2.83l.06-.06a1.65 1.65 0 0 0 .33-1.82 1.65 1.65 0 0 0-1.51-1H3a2 2 0 0 1 0-4h.09A1.65 1.65 0 0 0 4.6 9a1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 0 1 2.83-2.83l.06.06a1.65 1.65 0 0 0 1.82.33H9a1.65 1.65 0 0 0 1-1.51V3a2 2 0 0 1 4 0v.09a1.65 1.65 0 0 0 1 1.51 1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 0 1 2.83 2.83l-.06.06a1.65 1.65 0 0 0-.33 1.82V9a1.65 1.65 0 0 0 1.51 1H21a2 2 0 0 1 0 4h-.09a1.65 1.65 0 0 0-1.51 1z"></path></svg>
      <span>Settings</span>
    </button>
  `;

  menu.classList.remove("hidden");
  const rect = menu.getBoundingClientRect();
  const x = Math.min(e.clientX, window.innerWidth - rect.width - 10);
  const y = Math.min(e.clientY, window.innerHeight - rect.height - 10);
  menu.style.left = `${Math.max(8, x)}px`;
  menu.style.top = `${Math.max(8, y)}px`;

  document.getElementById("ctx-play").onclick = async () => {
    closeContextMenu();
    if (inst.running) {
      const res = await safeCall(() => api().stop_instance(inst.name), "Stop failed");
      if (res && res.ok) {
        await refreshInstancesOnly();
        renderAll();
      } else if (res) toast(res.error || "Could not stop", true);
    } else {
      const res = await safeCall(() => launchChecked(inst.name, state.settings.username), "Launch failed");
      if (res && res.ok) {
        toast(`Launching ${inst.name}...`);
        await refreshInstancesOnly();
        renderAll();
      } else if (res) toast(res.error || "Launch failed", true);
    }
  };
  document.getElementById("ctx-view").onclick = () => {
    closeContextMenu();
    navigate({ view: "instance", name: inst.name });
  };
  document.getElementById("ctx-folder").onclick = () => {
    closeContextMenu();
    safeCall(() => api().open_instance_folder(inst.name, ""), "Could not open folder");
  };
  document.getElementById("ctx-mods").onclick = () => {
    closeContextMenu();
    openDiscoverForInstance(inst, "mod");
  };
  document.getElementById("ctx-import").onclick = () => {
    closeContextMenu();
    openImportContentModal(inst, "auto", () => {
      if (state.route.view === "instance" && state.route.name === inst.name && state.instanceTab === "content") {
        renderAll();
      }
    });
  };
  document.getElementById("ctx-server").onclick = () => {
    closeContextMenu();
    if (!isServerCreationAllowed()) {
      showRestrictedServerNotice();
      return;
    }
    state.instanceTab = "server";
    navigate({ view: "instance", name: inst.name });
  };
  document.getElementById("ctx-settings").onclick = () => {
    closeContextMenu();
    openInstanceSettingsModal(inst.name);
  };
}

function goBack() {
  if (state.historyIndex > 0) {
    state.historyIndex--;
    navigate(JSON.parse(JSON.stringify(state.history[state.historyIndex])), false);
  }
}

function goForward() {
  if (state.historyIndex < state.history.length - 1) {
    state.historyIndex++;
    navigate(JSON.parse(JSON.stringify(state.history[state.historyIndex])), false);
  }
}

async function refreshState() {
  const res = await safeCall(
    () => Promise.all([api().get_settings(), api().get_quick_system_info(), api().list_instances()]),
    "Failed to load launcher state"
  );
  if (!res) return;
  const [settings, sysInfo, instances] = res;
  state.settings = settings;
  state.sysInfo = sysInfo;
  if (sysInfo && sysInfo.storage) state.storageInfo = sysInfo.storage;
  state.instances = instances;
  applyAppearance(settings);
  renderRailInstances();
  renderTopbar();
}

async function refreshInstancesOnly() {
  const instances = await safeCall(() => api().list_instances(), "Failed to refresh instances");
  if (!instances) return;
  state.instances = instances;
  renderRailInstances();
  renderTopbar();
  if (isEasyMode()) renderEasyHome(document.getElementById("content-stage"));
}

function isEasyMode() {
  return Boolean(state.settings && state.settings.easy_mode);
}

const CHANNEL_LABELS = { stable: "Stable", beta: "Beta", alpha: "Alpha", rc: "Release candidate" };

function renderStatusbar() {
  const ver = document.getElementById("sb-version");
  if (ver) {
    const sys = state.sysInfo || {};
    const channel = sys.release_channel || "stable";
    ver.innerHTML = `Daniel's Launcher <span class="sb-ver-num">v${esc(sys.launcher_version || "")}</span><span class="sb-channel" data-channel="${esc(channel)}">${esc(CHANNEL_LABELS[channel] || channel)}</span>`;
  }
  const player = document.getElementById("sb-player");
  if (player) player.textContent = `Playing as ${(state.settings && state.settings.username) || "Player"}`;
}

async function toggleEasyMode() {
  const res = await safeCall(() => api().save_settings({ easy_mode: !isEasyMode() }), "Could not change mode");
  if (!res) return;
  state.settings = res;
  applyAppearance(state.settings);
  navigate({ view: "home" });
}

function renderEasyHome(stage) {
  if (!stage) return;
  const name = (state.settings && state.settings.username) || "Player";
  const tiles = state.instances
    .map(
      (inst) => `
      <div class="easy-tile${inst.running ? " is-running" : ""}">
        ${renderAvatar(inst, "inst-avatar easy-avatar")}
        <div class="easy-tile-name">${esc(inst.name)}</div>
        <div class="easy-tile-sub">Minecraft ${esc(inst.mc_version)}</div>
        ${
          inst.running
            ? `<button class="easy-play is-stop" data-stop="${esc(inst.name)}">Stop</button>`
            : `<button class="easy-play" data-play="${esc(inst.name)}">${PLAY_ICON_SVG}Play</button>`
        }
      </div>`
    )
    .join("");
  stage.innerHTML = `
    <div class="easy-wrap">
      <h1 class="easy-title">${state.instances.length ? "What do you want to play?" : "Let's add your first game"}</h1>
      <div class="easy-grid">
        ${tiles}
        <button class="easy-tile easy-add" id="easy-add" type="button">
          <span class="easy-add-plus">+</span>
          <span class="easy-tile-name">Add a game</span>
          <span class="easy-tile-sub">Modpack or plain Minecraft</span>
        </button>
        <button class="easy-tile easy-add" id="easy-code" type="button">
          <span class="easy-add-plus">${UI_ICONS.download}</span>
          <span class="easy-tile-name">Paste a friend's pack</span>
          <span class="easy-tile-sub">Got a pack code? Paste it here</span>
        </button>
      </div>
      <div class="easy-name-row">
        <label for="easy-name">Your name in the game</label>
        <input id="easy-name" class="input" maxlength="16" value="${esc(name)}" />
        <button id="easy-name-save" class="btn btn-secondary" type="button">Save</button>
      </div>
    </div>`;

  renderEasySharedTiles(stage);
  document.getElementById("easy-add").onclick = () => openCreateModal("step1");
  document.getElementById("easy-code").onclick = () => pasteCodeDialog();
  stage.querySelectorAll("[data-play]").forEach((b) => {
    b.onclick = () =>
      withBusyButton(b, async () => {
        b.textContent = "Starting...";
        const res = await safeCall(() => launchChecked(b.dataset.play, state.settings.username), "Could not start the game");
        if (res && res.ok) toast(`Starting ${b.dataset.play}... this can take a minute the first time.`);
        else if (res) toast(res.error || "Could not start the game", true);
        await refreshInstancesOnly();
      });
  });
  stage.querySelectorAll("[data-stop]").forEach((b) => {
    b.onclick = () =>
      withBusyButton(b, async () => {
        await safeCall(() => api().stop_instance(b.dataset.stop), "Could not stop the game");
        await refreshInstancesOnly();
      });
  });
  const saveName = async () => {
    const val = document.getElementById("easy-name").value.trim();
    if (!/^[A-Za-z0-9_]{3,16}$/.test(val)) {
      toast("Use 3-16 letters, numbers or _", true);
      return;
    }
    const res = await safeCall(() => api().save_settings({ username: val }), "Could not save the name");
    if (res) {
      state.settings = res;
      renderStatusbar();
      toast(`You're now ${val}`);
    }
  };
  document.getElementById("easy-name-save").onclick = saveName;
  document.getElementById("easy-name").onkeydown = (e) => {
    if (e.key === "Enter") saveName();
  };
}

function ensureMcVersionsLoaded() {
  if (state.mcVersions.length || state.mcVersionsLoading) return Promise.resolve(state.mcVersions);
  state.mcVersionsLoading = true;
  const loaderFn = typeof api().get_mc_version_catalog === "function"
    ? api().get_mc_version_catalog()
    : api().get_mc_versions(false).then((vers) => ({ releases: vers || [], all: (vers || []).map((v) => ({ id: v, type: "release" })) }));
  return loaderFn
    .then((res) => {
      if (res && Array.isArray(res.releases) && res.releases.length) {
        state.mcVersions = res.releases;
        state.mcAllVersions = Array.isArray(res.all) && res.all.length ? res.all : res.releases.map((v) => ({ id: v, type: "release" }));
      } else if (Array.isArray(res) && res.length) {
        state.mcVersions = res;
        state.mcAllVersions = res.map((v) => ({ id: v, type: "release" }));
      }
      return state.mcVersions;
    })
    .catch(() => {
      if (!state.mcVersions.length) state.mcVersions = [...FALLBACK_MC_VERSIONS];
      return state.mcVersions;
    })
    .finally(() => {
      state.mcVersionsLoading = false;
    });
}

function oldVersionsHint(loader) {
  if (loader === "forge" || loader === "vanilla") return "";
  return `<button class="btn btn-secondary btn-sm" data-old-forge style="margin-top:8px;">Looking for 1.12.2, 1.8.9 or 1.7.10? Switch to Forge</button>`;
}

async function loadSupportedMcVersions(loaderId, includeSnapshots) {
  const lid = String(loaderId || "vanilla").toLowerCase();
  const inc = Boolean(includeSnapshots);
  const key = `${lid}_${inc}`;
  if (Array.isArray(state.supportedMcCache[key]) && state.supportedMcCache[key].length) {
    return state.supportedMcCache[key];
  }
  try {
    const res = await api().get_supported_mc_versions(lid, inc);
    if (Array.isArray(res) && res.length) {
      state.supportedMcCache[key] = res;
      return res;
    }
  } catch (e) {}
  await ensureMcVersionsLoaded();
  if (inc && state.mcAllVersions.length) return state.mcAllVersions.map((x) => x.id);
  return state.mcVersions.length ? state.mcVersions : FALLBACK_MC_VERSIONS;
}

function renderTopbar() {
  document.getElementById("btn-back").disabled = state.historyIndex <= 0;
  document.getElementById("btn-fwd").disabled = state.historyIndex >= state.history.length - 1;

  const bc = document.getElementById("breadcrumb");
  const r = state.route;
  if (r.view === "home") bc.textContent = "Home";
  else if (r.view === "discover") bc.textContent = `Discover ${r.type || state.discover.type}s`;
  else if (r.view === "library") bc.textContent = "Library";
  else if (r.view === "host-servers") bc.textContent = "Host Servers";
  else if (r.view === "shared") bc.textContent = "Shared servers";
  else if (r.view === "modpacks") bc.textContent = "Modpacks";
  else if (r.view === "screenshots") bc.textContent = "Screenshots";
  else if (r.view === "servers") bc.textContent = "Saved Servers";
  else if (r.view === "instance") bc.textContent = r.name;
  else if (r.view === "project") bc.textContent = r.title || "Project";

  updateRunningPillUI();
}

function renderRunningItemsHtml() {
  const mcList = state.runningDetails || [];
  const srvList = state.hostedRunningDetails || [];
  if (!mcList.length && !srvList.length) {
    return `<div style="font-size:12px;color:var(--text-muted);text-align:center;padding:8px 0;">Nothing running right now.</div>`;
  }
  const srvHtml = srvList
    .map((s) => {
      const maxMb = Math.max(1, Number(s.ram_max_mb) || 4096);
      const usedMb = Number(s.ram_used_mb) || 0;
      const ramPct = Math.min(100, Math.round((usedMb / maxMb) * 100));
      const cpuPct = Math.min(100, Math.max(0, Number(s.cpu_percent) || 0));
      const ramCls = ramPct >= 90 ? "crit" : ramPct >= 75 ? "warn" : "";
      const cpuCls = cpuPct >= 90 ? "crit" : cpuPct >= 70 ? "warn" : "";
      return `
        <div class="run-item">
          <div class="run-head">
            <span class="run-title">${esc(s.name)}</span>
            <span class="run-badge-srv">Server</span>
          </div>
          <div class="run-sub">
            <span>${esc(s.loader)} ${esc(s.mc_version)}</span>
            <span>⏱ ${fmtDuration(s.elapsed_sec)}</span>
          </div>
          <div>
            <div class="run-metric-row">
              <span>RAM</span>
              <strong>${fmtRam(usedMb)} / ${fmtRam(maxMb)} (${ramPct}%)</strong>
            </div>
            <div class="run-bar-track"><div class="run-bar-fill ${ramCls}" style="width:${ramPct}%"></div></div>
          </div>
          <div>
            <div class="run-metric-row">
              <span>CPU</span>
              <strong>${cpuPct.toFixed(1)}%</strong>
            </div>
            <div class="run-bar-track"><div class="run-bar-fill ${cpuCls}" style="width:${cpuPct}%"></div></div>
          </div>
          <div class="run-actions">
            <button class="btn btn-secondary btn-sm rn-srv-console" data-srv="${esc(s.name)}">Console</button>
            <button class="btn btn-danger btn-sm rn-srv-stop" data-srv="${esc(s.name)}">Stop</button>
          </div>
        </div>
      `;
    })
    .join("");

  const mcHtml = mcList
    .map(
      (m) => `
      <div class="run-item">
        <div class="run-head">
          <span class="run-title">${esc(m.name)}</span>
          <span class="run-badge-mc">Minecraft</span>
        </div>
        <div class="run-sub">
          <span>${esc(m.loader)} ${esc(m.mc_version)}</span>
          <span>⏱ ${fmtDuration(m.elapsed_sec)}</span>
        </div>
        <div class="run-actions">
          <button class="btn btn-secondary btn-sm rn-mc-view" data-inst="${esc(m.name)}">View</button>
          <button class="btn btn-danger btn-sm rn-mc-stop" data-inst="${esc(m.name)}">Stop</button>
        </div>
      </div>
    `
    )
    .join("");

  return `<div class="run-list">${srvHtml}${mcHtml}</div>`;
}

function bindRunningActions(rootEl) {
  if (!rootEl) return;
  rootEl.querySelectorAll(".rn-srv-console").forEach((b) => {
    b.onclick = () => {
      closeRunningPopover();
      state.selectedHostedServer = b.dataset.srv;
      state.serverDashTab = "console";
      navigate({ view: "host-servers" });
    };
  });
  rootEl.querySelectorAll(".rn-srv-stop").forEach((b) => {
    b.onclick = () =>
      withBusyButton(b, async () => {
        const res = await safeCall(() => api().stop_hosted_server(b.dataset.srv, false), "Stop failed");
        if (res && res.ok) toast(`Stopping server ${b.dataset.srv}...`);
      });
  });
  rootEl.querySelectorAll(".rn-mc-view").forEach((b) => {
    b.onclick = () => {
      closeRunningPopover();
      navigate({ view: "instance", name: b.dataset.inst });
    };
  });
  rootEl.querySelectorAll(".rn-mc-stop").forEach((b) => {
    b.onclick = () =>
      withBusyButton(b, async () => {
        const res = await safeCall(() => api().stop_instance(b.dataset.inst), "Stop failed");
        if (res && res.ok) {
          toast(`Stopping ${b.dataset.inst}...`);
          await refreshInstancesOnly();
        }
      });
  });
}

function updateRunningPillUI() {
  const pill = document.getElementById("running-pill");
  if (!pill) return;
  const mcList = state.runningDetails || [];
  const srvList = state.hostedRunningDetails || [];
  const total = mcList.length + srvList.length;

  if (total === 0) {
    pill.className = "status-pill";
    pill.innerHTML = `<span class="dot"></span><span>No instances running</span>`;
    pill.title = "No instances or servers running";
  } else if (srvList.length > 0 && mcList.length === 0) {
    const s = srvList[0];
    pill.className = "status-pill active";
    pill.innerHTML = `<span class="dot running"></span><span>Srv: ${esc(s.name)} · ${fmtRam(s.ram_used_mb)}/${fmtRam(s.ram_max_mb)} · ${Number(s.cpu_percent || 0).toFixed(0)}% CPU</span>`;
    pill.title = "Click to view running details";
  } else if (mcList.length > 0 && srvList.length === 0) {
    const m = mcList[0];
    pill.className = "status-pill active";
    pill.innerHTML = `<span class="dot running"></span><span>MC: ${esc(m.name)} (${esc(m.mc_version)} · ${fmtDuration(m.elapsed_sec)})</span>`;
    pill.title = "Click to view running details";
  } else {
    pill.className = "status-pill active";
    pill.innerHTML = `<span class="dot running"></span><span>${total} Running · MC & Server</span>`;
    pill.title = "Both Minecraft and Hosted Server running — click for stats";
  }
}

function updateRunningSidebarCard() {
  const card = document.getElementById("running-sidebar-card");
  if (!card) return;
  const mcList = state.runningDetails || [];
  const srvList = state.hostedRunningDetails || [];
  const total = mcList.length + srvList.length;
  card.innerHTML = `
    <div class="sidebar-title" style="cursor:default;">
      <span>Instances Running</span>
      <span class="tag">${total}</span>
    </div>
    ${renderRunningItemsHtml()}
  `;
  bindRunningActions(card);
}

function renderRunningPopover() {
  const pop = document.getElementById("running-popover");
  if (!pop || !state.runningPopoverOpen) return;
  pop.innerHTML = `
    <div style="display:flex;align-items:center;justify-content:space-between;gap:8px;">
      <strong style="font-size:13px;">Instances &amp; Servers Running</strong>
      <span style="font-size:11.5px;color:var(--text-secondary);">${(state.runningDetails || []).length + (state.hostedRunningDetails || []).length} active</span>
    </div>
    ${renderRunningItemsHtml()}
  `;
  bindRunningActions(pop);
}

function updateRunningUI() {
  updateRunningPillUI();
  updateRunningSidebarCard();
  if (state.runningPopoverOpen) renderRunningPopover();
}

function toggleRunningPopover(e) {
  if (e) e.stopPropagation();
  closeTasksPopover();
  const pop = document.getElementById("running-popover");
  state.runningPopoverOpen = !state.runningPopoverOpen;
  if (state.runningPopoverOpen) {
    pop.classList.remove("hidden");
    renderRunningPopover();
  } else {
    pop.classList.add("hidden");
  }
}

function closeRunningPopover() {
  state.runningPopoverOpen = false;
  const pop = document.getElementById("running-popover");
  if (pop) pop.classList.add("hidden");
}

function renderRailInstances() {
  document.querySelectorAll(".rail-btn[data-nav]").forEach((btn) => {
    btn.classList.toggle("active", btn.dataset.nav === state.route.view);
  });

  const container = document.getElementById("rail-instances");
  container.innerHTML = state.instances
    .map((inst) => {
      const isActive = state.route.view === "instance" && state.route.name === inst.name;
      const dot = inst.running ? `<span class="rail-inst-dot"></span>` : "";
      const inner = inst.icon
        ? `<img src="${inst.icon}" alt="" />`
        : `<span style="width:100%;height:100%;display:flex;align-items:center;justify-content:center;font-weight:600;color:#fff;background:${AVATAR_GRADIENTS[(inst.icon_seed || 0) % AVATAR_GRADIENTS.length]}">${esc(inst.name[0].toUpperCase())}</span>`;
      return `<button class="rail-inst-btn ${isActive ? "active" : ""}" data-inst="${esc(inst.name)}" title="${esc(inst.name)}">${inner}${dot}</button>`;
    })
    .join("");

  container.querySelectorAll(".rail-inst-btn").forEach((btn) => {
    btn.onclick = () => navigate({ view: "instance", name: btn.dataset.inst });
    btn.oncontextmenu = (e) => openInstanceContextMenu(e, btn.dataset.inst);
  });
}

function updateTaskPillUI() {
  const pill = document.getElementById("task-pill");
  const active = state.tasks.filter((t) => !t.done);
  if (active.length > 0) {
    const t = active[0];
    const pct = t.max ? Math.min(100, Math.round((t.progress / t.max) * 100)) : 0;
    pill.classList.remove("hidden");
    document.getElementById("task-pill-text").textContent = `${t.name} ${t.speed || pct + "%"}`;
    document.getElementById("task-pill-count").textContent = String(active.length);
  } else {
    pill.classList.add("hidden");
    closeTasksPopover();
  }
  if (state.tasksPopoverOpen) renderTasksPopover();
}

function renderTasksPopover() {
  const pop = document.getElementById("tasks-popover");
  if (!pop || !state.tasksPopoverOpen) return;
  if (!state.tasks.length) {
    pop.innerHTML = `<div style="font-size:12.5px;color:var(--text-secondary);text-align:center;padding:10px 0;">No active downloads</div>`;
    return;
  }
  const hasDone = state.tasks.some((t) => t.done);
  pop.innerHTML = `
    <div style="display:flex;align-items:center;justify-content:space-between;gap:8px;">
      <strong style="font-size:13px;">Background Tasks (${state.tasks.length})</strong>
      ${hasDone ? `<button id="tasks-clear" class="btn btn-secondary btn-sm" style="height:24px;font-size:11.5px;">Clear finished</button>` : ""}
    </div>
    ${state.tasks
      .map((t) => {
        const pct = t.done ? (t.error ? 100 : 100) : t.max ? Math.min(100, Math.round((t.progress / t.max) * 100)) : 0;
        const barColor = t.error ? "var(--danger)" : "var(--accent)";
        return `
        <div class="task-item">
          <div class="task-item-head">
            <span style="overflow:hidden;text-overflow:ellipsis;white-space:nowrap;">${esc(t.name)}</span>
            <span style="color:${t.error && !t.cancelled ? "var(--danger)" : "var(--text-secondary)"};flex-shrink:0;">${t.done ? (t.cancelled && t.error ? "Cancelled" : t.error ? "Error" : "Done") : `${pct}%`}</span>
          </div>
          <div class="task-item-sub">
            <span style="overflow:hidden;text-overflow:ellipsis;white-space:nowrap;">${esc(t.status || "")}</span>
            <span>${esc(t.speed || "")}</span>
          </div>
          <div class="task-bar-track"><div class="task-bar-fill" style="width:${pct}%;background:${barColor};"></div></div>
          ${t.error && !t.cancelled ? `<div class="task-item-err">${esc(t.error)}</div>` : ""}
          ${t.cancellable && !t.done ? `<button class="btn btn-secondary btn-sm" data-task-cancel="${esc(t.id)}">Cancel</button>` : ""}
        </div>`;
      })
      .join("")}
  `;
  pop.querySelectorAll("[data-task-cancel]").forEach((b) => {
    b.onclick = (e) => {
      e.stopPropagation();
      withBusyButton(b, async () => {
        const res = await safeCall(() => api().cancel_task(b.dataset.taskCancel), "Could not cancel");
        if (res && !res.ok) toast(res.error, true);
      });
    };
  });
  const clr = document.getElementById("tasks-clear");
  if (clr) {
    clr.onclick = async () => {
      await safeCall(() => api().dismiss_finished_tasks(), "Failed to clear tasks");
      state.tasks = state.tasks.filter((t) => !t.done);
      updateTaskPillUI();
    };
  }
}

function toggleTasksPopover(e) {
  if (e) e.stopPropagation();
  const pop = document.getElementById("tasks-popover");
  state.tasksPopoverOpen = !state.tasksPopoverOpen;
  if (state.tasksPopoverOpen) {
    pop.classList.remove("hidden");
    renderTasksPopover();
  } else {
    pop.classList.add("hidden");
  }
}

function closeTasksPopover() {
  state.tasksPopoverOpen = false;
  const pop = document.getElementById("tasks-popover");
  if (pop) pop.classList.add("hidden");
}

async function renderAll() {
  const seq = ++state.renderSeq;
  renderTopbar();
  renderRailInstances();
  renderRightSidebar();
  renderStatusbar();
  const stage = document.getElementById("content-stage");
  const r = state.route;
  try {
    if (isEasyMode()) renderEasyHome(stage);
    else if (r.view === "home") await renderHome(stage, seq);
    else if (r.view === "discover") await renderDiscover(stage, seq);
    else if (r.view === "library") renderLibrary(stage);
    else if (r.view === "host-servers") await renderHostServersPage(stage, seq);
    else if (r.view === "shared") await renderSharedServersPage(stage, seq);
    else if (r.view === "modpacks") await renderModpacksPage(stage, seq);
    else if (r.view === "instance") await renderInstanceDetail(stage, r.name, seq);
    else if (r.view === "project") await renderProjectDetail(stage, r.id, r.projectType, seq);
    else if (r.view === "screenshots") await renderScreenshots(stage, seq);
    else if (r.view === "servers") await renderServers(stage, seq);
  } catch (e) {
    if (seq === state.renderSeq) {
      stage.innerHTML = `<div class="empty-state"><h3>Something went wrong</h3>${esc(e && e.message ? e.message : String(e))}</div>`;
    }
  }
}

async function renderHome(stage, seq) {
  if (state.instances.length === 0) {
    stage.innerHTML = `
      <div id="home-shared"></div>
      <div class="welcome-hero">
        <div class="hero-logo-box">${BRAND_LOGO_SVG}</div>
        <h1>Welcome to Daniel's Launcher</h1>
        <p>Create an instance to start playing.</p>
        <div class="split-btn">
          <button id="hero-create-btn" class="btn btn-primary">+ Create an instance</button>
          <button id="hero-upload-btn" class="btn btn-primary split-drop" title="Import or Upload">▾</button>
        </div>
        <div class="hotkey-hint">Press <span class="kbd">N</span> to quick create an instance</div>
        <div style="margin-top:46px;">
          <div style="font-size:12.5px;color:var(--text-secondary);margin-bottom:10px;">Coming from another launcher?</div>
          <button id="hero-import-btn" class="btn btn-secondary">Import from launcher</button>
        </div>
      </div>
    `;
    renderHomeShared(document.getElementById("home-shared"));
    document.getElementById("hero-create-btn").onclick = () => openCreateModal("custom");
    document.getElementById("hero-upload-btn").onclick = () => openCreateModal("step1");
    document.getElementById("hero-import-btn").onclick = () => openCreateModal("import");
    return;
  }

  const cards = state.instances
    .map((inst) => {
      const playBtn = inst.running
        ? `<button class="btn btn-danger btn-sm act-stop" data-name="${esc(inst.name)}">Stop</button>`
        : `<button class="btn btn-play btn-sm act-play" data-name="${esc(inst.name)}">${PLAY_ICON_SVG}Play</button>`;
      return `
        <div class="instance-card${inst.running ? " is-running" : ""}" data-open="${esc(inst.name)}">
          <div class="inst-card-top">
            ${renderAvatar(inst)}
            <div style="min-width:0;flex:1;">
              <div class="inst-card-title">${esc(inst.name)}</div>
              <div class="inst-card-meta">${instanceMetaHtml(inst)}</div>
            </div>
          </div>
          <div class="inst-card-foot">
            <span class="inst-card-time">${fmtPlayTime(inst.play_time_sec)}</span>
            ${playBtn}
          </div>
        </div>
      `;
    })
    .join("");

  const heroInst = [...state.instances].sort((a, b) => (Number(b.last_played) || 0) - (Number(a.last_played) || 0))[0];
  const heroBtn = heroInst.running
    ? `<button class="btn btn-danger act-stop" data-name="${esc(heroInst.name)}">Stop</button>`
    : `<button class="btn btn-primary act-play" data-name="${esc(heroInst.name)}">${PLAY_ICON_SVG}Play</button>`;
  const heroHtml = `
    <section class="home-hero">
      ${renderAvatar(heroInst, "inst-avatar hero-avatar")}
      <div class="home-hero-text">
        <div class="home-hero-label">${heroInst.last_played ? `Last played ${fmtTimeAgo(Number(heroInst.last_played) * 1000)}` : "Not played yet"}</div>
        <div class="home-hero-title">${esc(heroInst.name)}</div>
        <div class="home-hero-meta">${instanceMetaHtml(heroInst)}<span class="home-hero-sep">·</span><span>${fmtPlayTime(heroInst.play_time_sec)}</span></div>
      </div>
      <div class="home-hero-actions">
        <button class="btn btn-secondary hero-open" data-name="${esc(heroInst.name)}">Open</button>
        ${heroBtn}
      </div>
    </section>`;

  stage.innerHTML = `
    ${heroHtml}
    <div id="home-shared"></div>
    <div class="section-header">
      <h2>Instances</h2>
      <div style="display:flex;gap:8px;">
        <button id="home-import-btn" class="btn btn-secondary btn-sm">Import from launcher</button>
        <button id="home-create-btn" class="btn btn-primary btn-sm">+ Create instance</button>
      </div>
    </div>
    <div class="instances-grid">${cards}</div>
    <div class="section-header">
      <h2>Recent servers</h2>
      <button id="home-servers-btn" class="btn btn-secondary btn-sm">Manage servers</button>
    </div>
    <div id="home-recent-servers" style="margin-bottom:24px;"><div style="color:var(--text-secondary);font-size:12.5px;">Checking visited servers...</div></div>
    <div class="section-header">
      <h2>Popular modpacks</h2>
      <button id="home-see-all" class="btn btn-secondary btn-sm">Discover more</button>
    </div>
    <div id="home-featured" class="project-list"><div style="color:var(--text-secondary);">Loading popular modpacks...</div></div>
  `;

  renderHomeShared(document.getElementById("home-shared"));
  document.getElementById("home-create-btn").onclick = () => openCreateModal("step1");
  document.getElementById("home-import-btn").onclick = () => openCreateModal("import");
  stage.querySelectorAll(".hero-open").forEach((b) => {
    b.onclick = () => navigate({ view: "instance", name: b.dataset.name });
  });
  document.getElementById("home-servers-btn").onclick = () => navigate({ view: "servers" });
  document.getElementById("home-see-all").onclick = () => {
    state.discover.type = "modpack";
    state.discover.results._loaded = false;
    navigate({ view: "discover" });
  };

  stage.querySelectorAll(".instance-card").forEach((el) => {
    el.onclick = (e) => {
      if (e.target.closest("button")) return;
      navigate({ view: "instance", name: el.dataset.open });
    };
    el.oncontextmenu = (e) => openInstanceContextMenu(e, el.dataset.open);
  });
  stage.querySelectorAll(".act-play").forEach((b) => {
    b.onclick = () =>
      withBusyButton(b, async () => {
        const res = await safeCall(() => launchChecked(b.dataset.name, state.settings.username), "Launch failed");
        if (res && res.ok) {
          toast(`Launching ${b.dataset.name}...`);
          await refreshInstancesOnly();
          if (state.route.view === "home") renderHome(stage, state.renderSeq);
        } else if (res) {
          toast(res.error || "Launch failed", true);
        }
      });
  });
  stage.querySelectorAll(".act-stop").forEach((b) => {
    b.onclick = () =>
      withBusyButton(b, async () => {
        const res = await safeCall(() => api().stop_instance(b.dataset.name), "Stop failed");
        if (res && res.ok) {
          await refreshInstancesOnly();
          if (state.route.view === "home") renderHome(stage, state.renderSeq);
        } else if (res) {
          toast(res.error || "Could not stop", true);
        }
      });
  });

  safeCall(() => api().get_recent_servers(), "Failed to load recent servers").then((recent) => {
    if (seq !== state.renderSeq) return;
    const srvBox = document.getElementById("home-recent-servers");
    if (!srvBox) return;
    const list = recent || [];
    state.recentServers = list;
    if (list.length === 0) {
      srvBox.innerHTML = `
        <div class="card" style="display:flex;align-items:center;justify-content:space-between;gap:12px;">
          <span style="font-size:12.5px;color:var(--text-secondary);">No visited servers yet. Join any server in-game or save one to an instance.</span>
          <button id="home-add-srv" class="btn btn-secondary btn-sm">+ Save a server</button>
        </div>`;
      const addBtn = document.getElementById("home-add-srv");
      if (addBtn) addBtn.onclick = () => navigate({ view: "servers" });
      return;
    }
    srvBox.innerHTML = `<div class="recent-servers-grid">${list
      .map(
        (s) => `
      <div class="recent-server-card">
        <div class="inst-card-top">
          <div class="server-icon-box">
            ${s.icon ? `<img src="${s.icon}" alt="" />` : `<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><rect x="2" y="3" width="20" height="8" rx="2"></rect><rect x="2" y="13" width="20" height="8" rx="2"></rect><line x1="6" y1="7" x2="6.01" y2="7"></line><line x1="6" y1="17" x2="6.01" y2="17"></line></svg>`}
          </div>
          <div style="min-width:0;flex:1;">
            <div class="inst-card-title">${esc(s.name)}</div>
            <div class="inst-card-meta">${esc(s.address)}</div>
          </div>
        </div>
        <div class="inst-card-foot">
          <span class="tag" style="max-width:140px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;" title="${esc(s.instance)} (${esc(s.loader)} ${esc(s.mc_version)})">${esc(s.instance)} · ${esc(s.mc_version)}</span>
          <div style="display:flex;gap:6px;">
            <button class="btn btn-secondary btn-sm rsv-copy" data-ip="${esc(s.address)}" title="Copy IP">Copy</button>
            <button class="btn btn-primary btn-sm rsv-join" data-inst="${esc(s.instance)}" data-ip="${esc(s.address)}" data-name="${esc(s.name)}">▶ Join</button>
          </div>
        </div>
      </div>`
      )
      .join("")}</div>`;
    srvBox.querySelectorAll(".rsv-copy").forEach((b) => {
      b.onclick = async () => {
        const ok = await copyText(b.dataset.ip);
        toast(ok ? `Copied ${b.dataset.ip}` : "Copy failed", !ok);
      };
    });
    srvBox.querySelectorAll(".rsv-join").forEach((b) => {
      b.onclick = () =>
        withBusyButton(b, async () => {
          const res = await safeCall(
            () => launchChecked(b.dataset.inst, state.settings.username, b.dataset.ip, b.dataset.name),
            "Launch failed"
          );
          if (res && res.ok) {
            toast(`Joining ${b.dataset.name} on ${b.dataset.inst}...`);
            await refreshInstancesOnly();
            if (state.route.view === "home") renderHome(stage, state.renderSeq);
          } else if (res) {
            toast(res.error || "Launch failed", true);
          }
        });
    });
  });

  if (!state.featuredModpacks) {
    const featured = await safeCall(() => api().search_modrinth("", "modpack", "downloads", 4, 0, [], [], []), "Failed to load modpacks");
    if (featured && featured.hits) state.featuredModpacks = featured;
  }
  if (seq !== state.renderSeq) return;
  const featBox = document.getElementById("home-featured");
  if (!featBox) return;
  const hits = (state.featuredModpacks && state.featuredModpacks.hits) || [];
  featBox.innerHTML = hits.length
    ? hits.map((h) => renderProjectCardHTML(h, "modpack")).join("")
    : `<div style="color:var(--text-muted);font-size:12.5px;">Offline or unavailable.</div>`;
  bindProjectCardEvents(featBox, "modpack");
}

function renderProjectCardHTML(h, pType) {
  const icon = h.icon_url ? `<img class="project-icon" src="${esc(h.icon_url)}" alt="" />` : `<div class="project-icon"></div>`;
  const tags = [...(h.display_categories || h.categories || []).slice(0, 4)]
    .map((t) => `<span class="tag">${esc(t)}</span>`)
    .join("");
  const matched = findInstalledMatch(h, pType);
  const actionHtml = matched
    ? `<div class="card-installed-ctrl" title="Installed in ${esc(state.discover.targetInstance)}: ${esc(matched.filename)}">
         <span class="inst-state-pill ${matched.enabled ? "on" : "off"}">${matched.enabled ? "✓ Active" : "Disabled"}</span>
         <button class="toggle ${matched.enabled ? "on" : ""} btn-card-toggle" data-type="${esc(matched.type)}" data-fn="${esc(matched.filename)}" title="Enable / Disable"></button>
       </div>`
    : `<button class="btn btn-primary btn-sm btn-card-install" data-pid="${esc(h.project_id)}" data-ptype="${esc(pType)}" data-title="${esc(h.title)}" data-slug="${esc(h.slug || "")}">+ Install</button>`;
  return `
    <div class="project-card" data-pid="${esc(h.project_id)}" data-ptype="${esc(pType)}" data-title="${esc(h.title)}" data-slug="${esc(h.slug || "")}">
      ${icon}
      <div class="project-body">
        <div class="project-head">
          <span class="project-title">${esc(h.title)}</span>
          <span class="project-author">by ${esc(h.author)}</span>
        </div>
        <div class="project-desc">${esc(h.description)}</div>
        <div class="tag-row">${tags}</div>
      </div>
      <div class="project-right">
        ${actionHtml}
        <div class="project-stats">
          <span>↓ ${fmtNum(h.downloads)}</span>
          <span>♡ ${fmtNum(h.follows)}</span>
          <span>${fmtTimeAgo(h.date_modified)}</span>
        </div>
      </div>
    </div>
  `;
}

function bindProjectCardEvents(container, defaultType) {
  container.querySelectorAll(".project-card").forEach((card) => {
    card.onclick = (e) => {
      if (e.target.closest(".btn-card-install") || e.target.closest(".card-installed-ctrl")) return;
      navigate({ view: "project", id: card.dataset.pid, projectType: card.dataset.ptype || defaultType, title: card.dataset.title });
    };
  });
  container.querySelectorAll(".btn-card-install").forEach((btn) => {
    btn.onclick = (e) => {
      e.stopPropagation();
      handleInstallAction(btn.dataset.pid, btn.dataset.ptype || defaultType, btn.dataset.title, null, btn, btn.dataset.slug || "");
    };
  });
  container.querySelectorAll(".btn-card-toggle").forEach((btn) => {
    btn.onclick = (e) => {
      e.stopPropagation();
      if (!state.discover.targetInstance) return;
      withBusyButton(btn, async () => {
        const res = await safeCall(
          () => api().toggle_content_item(state.discover.targetInstance, btn.dataset.type, btn.dataset.fn),
          "Toggle failed"
        );
        if (res && res.ok) {
          const isNowEnabled = !btn.dataset.fn.endsWith(".disabled");
          toast(`${isNowEnabled ? "Disabled" : "Enabled"} ${btn.dataset.fn.replace(/\.disabled$/, "")}`);
          await loadDiscoverInstalled();
        } else if (res && res.error) {
          toast(res.error, true);
        }
      });
    };
  });
}

async function handleInstallAction(projectId, projectType, title, versionId = null, btnEl = null, projectSlug = "") {
  if (projectType === "modpack") {
    const run = async () => {
      const gv = Array.isArray(state.discover.gameVersions) ? state.discover.gameVersions : [];
      const ld = Array.isArray(state.discover.loaders) ? state.discover.loaders : [];
      const res = await safeCall(
        () => api().install_modrinth_project(projectId, "modpack", title, versionId, title, projectSlug, gv, ld),
        "Modpack install failed"
      );
      if (res && res.ok) {
        toast(`Downloading modpack ${res.instance}...`);
        pollLoop();
      } else if (res) {
        toast(res.error || "Install failed", true);
      }
    };
    if (btnEl) return withBusyButton(btnEl, run);
    return run();
  }
  const targetName = state.discover.targetInstance;
  if (targetName && state.instances.some((i) => i.name === targetName)) {
    const run = async () => {
      const res = await safeCall(
        () => api().install_modrinth_project(projectId, projectType, targetName, versionId, title, projectSlug),
        "Install failed"
      );
      if (res && res.ok) {
        toast(`Downloading ${title} -> ${targetName}...`);
        pollLoop();
      } else if (res) {
        toast(res.error || "Failed", true);
      }
    };
    if (btnEl) return withBusyButton(btnEl, run);
    return run();
  }
  if (state.instances.length === 0) {
    toast("Create an instance first to install content.", true);
    openCreateModal("custom");
    return;
  }
  openTargetInstanceModal(projectId, projectType, title, versionId, projectSlug);
}

let discoverDebounce = null;

function renderDiscoverPagination() {
  const d = state.discover;
  const totalPages = Math.max(1, Math.ceil((d.results.total_hits || 0) / d.limit));
  const pagesHtml = [];
  const startP = Math.max(1, d.page - 2);
  const endP = Math.min(totalPages, startP + 4);
  for (let p = startP; p <= endP; p++) {
    pagesHtml.push(`<button class="page-btn ${p === d.page ? "active" : ""}" data-page="${p}">${p}</button>`);
  }
  const pagEl = document.getElementById("disc-pagination");
  if (!pagEl) return;
  pagEl.innerHTML = `
    <button class="page-btn" id="disc-prev">‹</button>
    ${pagesHtml.join("")}
    <button class="page-btn" id="disc-next">›</button>
  `;
  pagEl.querySelectorAll("[data-page]").forEach((b) => {
    b.onclick = () => {
      d.page = Number(b.dataset.page);
      runDiscoverSearch();
    };
  });
  document.getElementById("disc-prev").onclick = () => {
    if (d.page > 1) {
      d.page--;
      runDiscoverSearch();
    }
  };
  document.getElementById("disc-next").onclick = () => {
    if (d.page < totalPages) {
      d.page++;
      runDiscoverSearch();
    }
  };
}

function getDiscoverCategoryOptions(pType) {
  if (pType === "mod") {
    return ["optimization", "technology", "magic", "adventure", "decoration", "storage", "library", "utility", "worldgen"];
  }
  if (pType === "modpack") {
    return ["optimization", "kitchen-sink", "quests", "multiplayer", "vanilla-plus", "adventure"];
  }
  if (pType === "shader") {
    return ["vanilla-like", "realistic", "fantasy", "low-end"];
  }
  return ["16x", "32x", "64x", "faithful"];
}

function syncDiscoverFilterUI() {
  const d = state.discover;
  const catsEl = document.getElementById("disc-cats");
  if (catsEl) {
    const opts = getDiscoverCategoryOptions(d.type);
    catsEl.innerHTML = opts
      .map((c) => {
        const active = (d.categories || []).includes(c);
        return `<button class="pill-tab ${active ? "active" : ""}" data-dcat="${c}" style="padding:4px 10px;font-size:11.5px;">${c.replace("-", " ")}</button>`;
      })
      .join("");
    catsEl.querySelectorAll("[data-dcat]").forEach((btn) => {
      btn.onclick = () => {
        const cat = btn.dataset.dcat;
        const cur = Array.isArray(d.categories) ? [...d.categories] : [];
        const idx = cur.indexOf(cat);
        if (idx >= 0) cur.splice(idx, 1);
        else cur.push(cat);
        d.categories = cur;
        d.page = 1;
        syncDiscoverFilterUI();
        renderRightSidebar();
        runDiscoverSearch();
      };
    });
  }
  const activeEl = document.getElementById("disc-active-filters");
  if (activeEl) {
    const chips = [];
    for (const gv of d.gameVersions || []) {
      chips.push(`<button class="pill-tab active" data-rm-gv="${esc(gv)}" style="padding:3px 9px;font-size:11px;">MC ${esc(gv)} ✕</button>`);
    }
    for (const ld of d.loaders || []) {
      chips.push(`<button class="pill-tab active" data-rm-ld="${esc(ld)}" style="padding:3px 9px;font-size:11px;">${esc(ld)} ✕</button>`);
    }
    for (const c of d.categories || []) {
      chips.push(`<button class="pill-tab active" data-rm-cat="${esc(c)}" style="padding:3px 9px;font-size:11px;">${esc(c.replace("-", " "))} ✕</button>`);
    }
    if (chips.length) {
      activeEl.style.display = "flex";
      activeEl.innerHTML = `${chips.join("")}<button id="disc-clear-filters" class="btn btn-secondary btn-sm" style="padding:3px 9px;font-size:11px;">Clear filters</button>`;
      activeEl.querySelectorAll("[data-rm-gv]").forEach((b) => {
        b.onclick = () => {
          d.gameVersions = (d.gameVersions || []).filter((x) => x !== b.dataset.rmGv);
          d.page = 1;
          syncDiscoverFilterUI();
          renderRightSidebar();
          runDiscoverSearch();
        };
      });
      activeEl.querySelectorAll("[data-rm-ld]").forEach((b) => {
        b.onclick = () => {
          d.loaders = (d.loaders || []).filter((x) => x !== b.dataset.rmLd);
          d.page = 1;
          syncDiscoverFilterUI();
          renderRightSidebar();
          runDiscoverSearch();
        };
      });
      activeEl.querySelectorAll("[data-rm-cat]").forEach((b) => {
        b.onclick = () => {
          d.categories = (d.categories || []).filter((x) => x !== b.dataset.rmCat);
          d.page = 1;
          syncDiscoverFilterUI();
          renderRightSidebar();
          runDiscoverSearch();
        };
      });
      const clr = document.getElementById("disc-clear-filters");
      if (clr) {
        clr.onclick = () => {
          d.gameVersions = [];
          d.loaders = [];
          d.categories = [];
          d.page = 1;
          syncDiscoverFilterUI();
          renderRightSidebar();
          runDiscoverSearch();
        };
      }
    } else {
      activeEl.style.display = "none";
      activeEl.innerHTML = "";
    }
  }
}

async function renderDiscover(stage, seq) {
  const d = state.discover;
  const types = [
    { id: "modpack", label: "Modpacks" },
    { id: "mod", label: "Mods" },
    { id: "resourcepack", label: "Resource Packs" },
    { id: "datapack", label: "Data Packs" },
    { id: "shader", label: "Shaders" }
  ];

  const targetInst = d.targetInstance ? state.instances.find((i) => i.name === d.targetInstance) : null;
  if (d.targetInstance && !targetInst) d.targetInstance = null;

  stage.innerHTML = `
    ${
      targetInst
        ? `<div class="target-banner" id="disc-target-banner">
            <div style="display:flex;align-items:center;gap:10px;min-width:0;">
              ${renderAvatar(targetInst)}
              <div style="min-width:0;">
                <div style="font-weight:600;font-size:13.5px;">Installing directly into ${esc(targetInst.name)}</div>
                <div style="font-size:12px;color:var(--text-secondary);">Filtered for ${esc(targetInst.loader)} ${esc(targetInst.mc_version)} · Installed mods appear &amp; toggle on the right</div>
              </div>
            </div>
            <div style="display:flex;gap:8px;flex-shrink:0;align-items:center;flex-wrap:wrap;">
              ${state.instances.length > 1 ? `<select id="tb-inst-sel" class="select" style="width:155px;height:30px;">${state.instances.map((i) => `<option value="${esc(i.name)}" ${i.name === targetInst.name ? "selected" : ""}>${esc(i.name)}</option>`).join("")}</select>` : ""}
              <button id="tb-open-inst" class="btn btn-secondary btn-sm">Open instance</button>
              <button id="tb-clear" class="btn btn-secondary btn-sm">✕ Clear target</button>
            </div>
          </div>`
        : d.type !== "modpack" && state.instances.length > 0
        ? `<div class="target-banner" id="disc-target-banner" style="padding:8px 14px;">
            <span style="font-size:12.5px;color:var(--text-secondary);font-weight:600;">Target instance (optional — shows installed mods &amp; enable/disable switches):</span>
            <select id="tb-inst-sel" class="select" style="width:200px;height:30px;">
              <option value="">Select instance...</option>
              ${state.instances.map((i) => `<option value="${esc(i.name)}">${esc(i.name)} (${esc(i.loader)} ${esc(i.mc_version)})</option>`).join("")}
            </select>
          </div>`
        : ""
    }
    <div class="pill-group" id="disc-type-pills">
      ${types.map((t) => `<button class="pill-tab solid ${d.type === t.id ? "active" : ""}" data-dtype="${t.id}">${t.label}</button>`).join("")}
    </div>
    <div class="discover-toolbar">
      <div class="search-wrap">
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="11" cy="11" r="8"></circle><line x1="21" y1="21" x2="16.65" y2="16.65"></line></svg>
        <input id="disc-search" class="input" value="${esc(d.query)}" placeholder="Search ${d.type}s..." />
      </div>
      <div class="discover-controls">
        <div class="control-pair">
          <span style="font-size:12.5px;color:var(--text-secondary);">Sort by</span>
          <select id="disc-sort" class="select" style="width:140px;height:32px;">
            <option value="relevance" ${d.sort === "relevance" ? "selected" : ""}>Relevance</option>
            <option value="downloads" ${d.sort === "downloads" ? "selected" : ""}>Downloads</option>
            <option value="follows" ${d.sort === "follows" ? "selected" : ""}>Followers</option>
            <option value="newest" ${d.sort === "newest" ? "selected" : ""}>Newest</option>
            <option value="updated" ${d.sort === "updated" ? "selected" : ""}>Updated</option>
          </select>
          <span style="font-size:12.5px;color:var(--text-secondary);margin-left:6px;">View</span>
          <select id="disc-limit" class="select" style="width:76px;height:32px;">
            <option value="10" ${d.limit === 10 ? "selected" : ""}>10</option>
            <option value="20" ${d.limit === 20 ? "selected" : ""}>20</option>
            <option value="50" ${d.limit === 50 ? "selected" : ""}>50</option>
          </select>
        </div>
        <div id="disc-pagination" class="pagination"></div>
      </div>
    </div>
    <div id="disc-cats" style="display:flex;gap:6px;flex-wrap:wrap;margin-bottom:8px;"></div>
    <div id="disc-active-filters" style="display:none;gap:6px;flex-wrap:wrap;align-items:center;margin-bottom:10px;"></div>
    <div id="disc-results" class="project-list">
      ${d.loading ? `<div class="empty-state">Searching catalog...</div>` : ""}
    </div>
  `;

  const searchInp = document.getElementById("disc-search");

  const instSel = document.getElementById("tb-inst-sel");
  if (instSel) {
    instSel.onchange = (e) => setDiscoverTargetInstance(e.target.value);
  }
  if (targetInst) {
    document.getElementById("tb-open-inst").onclick = () => navigate({ view: "instance", name: targetInst.name });
    document.getElementById("tb-clear").onclick = () => setDiscoverTargetInstance("");
    loadDiscoverInstalled();
  }

  stage.querySelectorAll("[data-dtype]").forEach((b) => {
    b.onclick = () => {
      const nextType = b.dataset.dtype;
      if (d.type !== nextType) {
        const validCats = new Set(getDiscoverCategoryOptions(nextType));
        d.categories = (d.categories || []).filter((c) => validCats.has(c));
      }
      d.type = nextType;
      d.page = 1;
      stage.querySelectorAll("[data-dtype]").forEach((p) => p.classList.toggle("active", p.dataset.dtype === d.type));
      searchInp.placeholder = `Search ${d.type}s...`;
      syncDiscoverFilterUI();
      renderTopbar();
      renderRightSidebar();
      runDiscoverSearch();
    };
  });

  searchInp.oninput = () => {
    d.query = searchInp.value;
    clearTimeout(discoverDebounce);
    discoverDebounce = setTimeout(() => {
      d.page = 1;
      runDiscoverSearch();
    }, 400);
  };
  searchInp.onkeydown = (e) => {
    if (e.key === "Enter") {
      clearTimeout(discoverDebounce);
      d.query = searchInp.value;
      d.page = 1;
      runDiscoverSearch();
    }
  };
  document.getElementById("disc-sort").onchange = (e) => {
    d.sort = e.target.value;
    d.page = 1;
    runDiscoverSearch();
  };
  document.getElementById("disc-limit").onchange = (e) => {
    d.limit = Number(e.target.value);
    d.page = 1;
    runDiscoverSearch();
  };

  syncDiscoverFilterUI();
  renderDiscoverPagination();

  if (!d.results._loaded) {
    await runDiscoverSearch();
  } else if (seq === state.renderSeq) {
    renderDiscoverResults();
  }
}

async function runDiscoverSearch() {
  const d = state.discover;
  const mySeq = ++state.discoverSeq;
  d.loading = true;
  const box = document.getElementById("disc-results");
  if (box) box.innerHTML = `<div class="empty-state">Searching catalog...</div>`;
  const res = await safeCall(
    () => api().search_modrinth(d.query, d.type, d.sort, d.limit, (d.page - 1) * d.limit, d.gameVersions, d.loaders, d.categories),
    "Search failed"
  );
  if (mySeq !== state.discoverSeq) return;
  d.loading = false;
  if (!res) {
    if (state.route.view === "discover" && document.getElementById("disc-results")) {
      document.getElementById("disc-results").innerHTML = `<div class="empty-state"><h3>Search failed</h3>Check your connection and try again.</div>`;
    }
    return;
  }
  res._loaded = true;
  d.results = res;
  if (state.route.view === "discover") {
    renderDiscoverPagination();
    renderDiscoverResults();
  }
}

function renderDiscoverResults() {
  const d = state.discover;
  const box = document.getElementById("disc-results");
  if (!box) return;
  let hits = d.results.hits || [];
  if (d.hideInstalled) {
    if (d.type === "modpack") {
      const installedIds = new Set(state.instances.map((i) => i.name.toLowerCase()));
      hits = hits.filter((h) => !installedIds.has((h.title || "").toLowerCase()));
    } else if (d.targetInstance) {
      hits = hits.filter((h) => !findInstalledMatch(h, d.type));
    }
  }
  if (hits.length === 0) {
    box.innerHTML = `<div class="empty-state"><h3>No results found</h3>Try adjusting your search or filters.</div>`;
    return;
  }
  box.innerHTML = hits.map((h) => renderProjectCardHTML(h, d.type)).join("");
  bindProjectCardEvents(box, d.type);
}

function renderProjectActionBar() {
  const bar = document.getElementById("proj-action-bar");
  const cur = state._activeProject;
  if (!bar || !cur) return;
  const { p, pid, pType } = cur;
  const effType = p.project_type || pType;
  const matched = findInstalledMatch(p, effType);
  const url = `https://modrinth.com/${effType}/${p.slug || pid}`;

  if (matched) {
    bar.innerHTML = `
      <div class="card-installed-ctrl" title="${esc(matched.filename)}">
        <span class="inst-state-pill ${matched.enabled ? "on" : "off"}">${matched.enabled ? "✓ Active" : "Disabled"} in ${esc(state.discover.targetInstance)}</span>
        <button id="proj-toggle" class="toggle ${matched.enabled ? "on" : ""}" title="Enable / Disable"></button>
      </div>
      <button id="proj-install" class="btn btn-secondary btn-sm">↻ Reinstall</button>
      <button id="proj-browser" class="btn btn-secondary">Open in Browser</button>
    `;
    document.getElementById("proj-toggle").onclick = () =>
      withBusyButton(document.getElementById("proj-toggle"), async () => {
        const res = await safeCall(
          () => api().toggle_content_item(state.discover.targetInstance, matched.type, matched.filename),
          "Toggle failed"
        );
        if (res && res.ok) {
          toast(`${matched.enabled ? "Disabled" : "Enabled"} ${matched.display_name || matched.name}`);
          await loadDiscoverInstalled();
        }
      });
  } else {
    bar.innerHTML = `
      <button id="proj-browser" class="btn btn-secondary">Open in Browser</button>
      <button id="proj-install" class="btn btn-primary">+ Install</button>
    `;
  }
  document.getElementById("proj-install").onclick = () =>
    handleInstallAction(pid, effType, p.title, null, document.getElementById("proj-install"), p.slug || "");
  document.getElementById("proj-browser").onclick = () =>
    safeCall(() => api().open_external_url(url), "Could not open URL");
}

async function renderProjectDetail(stage, pid, pType, seq) {
  let res = state.projectCache[pid];
  if (!res) {
    stage.innerHTML = `<div class="empty-state">Loading project...</div>`;
    res = await safeCall(() => api().get_modrinth_project(pid), "Failed to load project");
    if (seq !== state.renderSeq) return;
    if (res && res.project) state.projectCache[pid] = res;
  }
  if (!res || !res.project) {
    stage.innerHTML = `<div class="empty-state"><h3>Failed to load project</h3></div>`;
    return;
  }
  const p = res.project;
  const versions = res.versions || [];
  const icon = p.icon_url ? `<img class="project-icon" src="${esc(p.icon_url)}" alt="" />` : "";
  const gallery = (p.gallery || []).slice(0, 10);
  state._activeProject = { p, pid, pType };

  stage.innerHTML = `
    <div class="detail-header">
      <div class="detail-left">
        ${icon}
        <div style="min-width:0;">
          <div class="detail-title">${esc(p.title)}</div>
          <div class="detail-sub">${res.author ? `by ${esc(res.author)} · ` : ""}↓ ${fmtNum(p.downloads)} · ♡ ${fmtNum(p.followers)} · ${(p.loaders || []).join(", ")}</div>
        </div>
      </div>
      <div class="detail-actions" id="proj-action-bar"></div>
    </div>

    <div class="pill-group">
      <button class="pill-tab solid ${state.projectTab === "description" ? "active" : ""}" data-ptab="description">Description</button>
      ${gallery.length ? `<button class="pill-tab solid ${state.projectTab === "gallery" ? "active" : ""}" data-ptab="gallery">Gallery (${gallery.length})</button>` : ""}
      <button class="pill-tab solid ${state.projectTab === "versions" ? "active" : ""}" data-ptab="versions">Versions (${versions.length})</button>
    </div>

    <div id="proj-tab-body"></div>
  `;

  renderProjectActionBar();
  if (state.discover.targetInstance) loadDiscoverInstalled();

  const renderProjTabBody = () => {
    const bodyEl = document.getElementById("proj-tab-body");
    if (!bodyEl) return;
    if (state.projectTab === "description") {
      const strip = gallery.length
        ? `<div class="gallery-strip">${gallery.map((g) => `<img class="gallery-thumb" src="${esc(g.url)}" alt="" />`).join("")}</div>`
        : "";
      bodyEl.innerHTML = `${strip}<div class="markdown-body">${sanitizeAndRenderBody(p.body)}</div>`;
      bodyEl.querySelectorAll("a[data-ext]").forEach((a) => {
        a.onclick = () => safeCall(() => api().open_external_url(a.dataset.ext), "Could not open link");
      });
      bodyEl.querySelectorAll(".gallery-thumb").forEach((img) => {
        img.onclick = () => openLightbox(img.src);
      });
    } else if (state.projectTab === "gallery") {
      bodyEl.innerHTML = `<div class="shots-grid">${gallery.map((g) => `<div class="shot-card" data-url="${esc(g.url)}"><img src="${esc(g.url)}" alt="" /><div class="shot-meta">${esc(g.title || "Screenshot")}</div></div>`).join("")}</div>`;
      bodyEl.querySelectorAll(".shot-card").forEach((c) => {
        c.onclick = () => openLightbox(c.dataset.url);
      });
    } else {
      const targetInst = state.discover.targetInstance
        ? state.instances.find((i) => i.name === state.discover.targetInstance)
        : null;
      const allGvs = Array.from(new Set(versions.flatMap((v) => v.game_versions || [])));
      const allLds = Array.from(new Set(versions.flatMap((v) => v.loaders || [])));
      const defGv =
        targetInst && targetInst.mc_version && allGvs.includes(targetInst.mc_version)
          ? targetInst.mc_version
          : state.discover.gameVersions.find((g) => allGvs.includes(g)) || "";
      const defLd =
        targetInst && targetInst.loader && allLds.includes(targetInst.loader)
          ? targetInst.loader
          : state.discover.loaders.find((l) => allLds.includes(l)) || "";
      let verGv = defGv;
      let verLd = defLd;

      const renderVersionsFiltered = () => {
        const filtered = versions.filter((v) => {
          const gOk = !verGv || (v.game_versions || []).includes(verGv);
          const lOk = !verLd || (v.loaders || []).includes(verLd);
          return gOk && lOk;
        });
        bodyEl.innerHTML = `
          <div style="display:flex;gap:8px;flex-wrap:wrap;align-items:center;margin-bottom:10px;">
            <select id="pv-gv" class="select" style="width:160px;height:32px;">
              <option value="">All MC versions (${allGvs.length})</option>
              ${allGvs.map((g) => `<option value="${esc(g)}" ${verGv === g ? "selected" : ""}>${esc(g)}</option>`).join("")}
            </select>
            <select id="pv-ld" class="select" style="width:140px;height:32px;">
              <option value="">All loaders (${allLds.length})</option>
              ${allLds.map((l) => `<option value="${esc(l)}" ${verLd === l ? "selected" : ""}>${esc(l)}</option>`).join("")}
            </select>
            <span style="font-size:12px;color:var(--text-secondary);">Showing ${filtered.length} of ${versions.length} versions</span>
          </div>
          ${
            filtered.length
              ? filtered
                  .map((v) => {
                    const vt = String(v.version_type || "release").toLowerCase();
                    const vtColor = vt === "release" ? "var(--accent)" : vt === "beta" ? "#f59e0b" : "#ef4444";
                    return `
              <div class="content-row">
                <div class="content-info">
                  <div class="content-name">${esc(v.name || v.version_number)} <span class="badge" style="color:${vtColor};border-color:${vtColor};font-size:10px;">${esc(vt)}</span></div>
                  <div class="content-sub">${esc((v.loaders || []).join(", "))} · ${esc((v.game_versions || []).slice(0, 6).join(", "))}${(v.game_versions || []).length > 6 ? "..." : ""}</div>
                </div>
                <button class="btn btn-primary btn-sm inst-ver-btn" data-vid="${esc(v.id)}">Install</button>
              </div>`;
                  })
                  .join("")
              : `<div class="empty-state"><h3>No matching versions</h3>Try clearing the version or loader filter above.</div>`
          }
        `;
        document.getElementById("pv-gv").onchange = (e) => {
          verGv = e.target.value;
          renderVersionsFiltered();
        };
        document.getElementById("pv-ld").onchange = (e) => {
          verLd = e.target.value;
          renderVersionsFiltered();
        };
        bodyEl.querySelectorAll(".inst-ver-btn").forEach((b) => {
          b.onclick = () => handleInstallAction(pid, p.project_type || pType, p.title, b.dataset.vid, b, p.slug || "");
        });
      };
      renderVersionsFiltered();
    }
  };

  stage.querySelectorAll("[data-ptab]").forEach((b) => {
    b.onclick = () => {
      state.projectTab = b.dataset.ptab;
      stage.querySelectorAll("[data-ptab]").forEach((t) => t.classList.toggle("active", t.dataset.ptab === state.projectTab));
      renderProjTabBody();
    };
  });

  renderProjTabBody();
}

function renderLibrary(stage) {
  stage.innerHTML = `
    <div class="section-header">
      <h2>Library (${state.instances.length})</h2>
      <div style="display:flex;gap:8px;">
        <button id="lib-import" class="btn btn-secondary btn-sm">Import</button>
        <button id="lib-create" class="btn btn-primary btn-sm">+ Create instance</button>
      </div>
    </div>
    <div class="instances-grid" id="lib-grid"></div>
  `;
  document.getElementById("lib-create").onclick = () => openCreateModal("step1");
  document.getElementById("lib-import").onclick = () => openCreateModal("import");

  const grid = document.getElementById("lib-grid");
  if (state.instances.length === 0) {
    grid.innerHTML = `<div class="empty-state"><h3>No instances yet</h3>Create your first Minecraft instance to get started.</div>`;
    return;
  }
  grid.innerHTML = state.instances
    .map(
      (inst) => `
    <div class="instance-card${inst.running ? " is-running" : ""}" data-open="${esc(inst.name)}">
      <div class="inst-card-top">
        ${renderAvatar(inst)}
        <div style="min-width:0;flex:1;">
          <div class="inst-card-title">${esc(inst.name)}</div>
          <div class="inst-card-meta">${instanceMetaHtml(inst, ` · ${inst.worlds_count} worlds`)}</div>
        </div>
      </div>
      <div class="inst-card-foot">
        <span class="inst-card-time">${fmtPlayTime(inst.play_time_sec)}</span>
        <div style="display:flex;gap:6px;">
          <button class="btn btn-ghost btn-sm btn-square lib-cfg" data-name="${esc(inst.name)}" title="Instance settings">⚙</button>
          ${
            inst.running
              ? `<button class="btn btn-danger btn-sm lib-stop" data-name="${esc(inst.name)}">Stop</button>`
              : `<button class="btn btn-play btn-sm lib-play" data-name="${esc(inst.name)}">${PLAY_ICON_SVG}Play</button>`
          }
        </div>
      </div>
    </div>`
    )
    .join("");

  grid.querySelectorAll(".instance-card").forEach((c) => {
    c.onclick = (e) => {
      if (e.target.closest("button")) return;
      navigate({ view: "instance", name: c.dataset.open });
    };
    c.oncontextmenu = (e) => openInstanceContextMenu(e, c.dataset.open);
  });
  grid.querySelectorAll(".lib-cfg").forEach((b) => {
    b.onclick = () => openInstanceSettingsModal(b.dataset.name);
  });
  grid.querySelectorAll(".lib-play").forEach((b) => {
    b.onclick = () =>
      withBusyButton(b, async () => {
        const res = await safeCall(() => launchChecked(b.dataset.name, state.settings.username), "Launch failed");
        if (res && res.ok) {
          toast(`Launching ${b.dataset.name}...`);
          await refreshInstancesOnly();
          if (state.route.view === "library") renderLibrary(stage);
        } else if (res) {
          toast(res.error || "Launch failed", true);
        }
      });
  });
  grid.querySelectorAll(".lib-stop").forEach((b) => {
    b.onclick = () =>
      withBusyButton(b, async () => {
        const res = await safeCall(() => api().stop_instance(b.dataset.name), "Stop failed");
        if (res && res.ok) {
          await refreshInstancesOnly();
          if (state.route.view === "library") renderLibrary(stage);
        } else if (res) {
          toast(res.error || "Could not stop", true);
        }
      });
  });
}

async function renderInstanceDetail(stage, name, seq) {
  const inst = await safeCall(() => api().get_instance(name), "Failed to load instance");
  if (seq !== state.renderSeq) return;
  if (!inst) {
    navigate({ view: "home" });
    return;
  }

  stage.innerHTML = `
    <div class="detail-header">
      <div class="detail-left">
        ${renderAvatar(inst)}
        <div style="min-width:0;">
          <div class="detail-title">${esc(inst.name)}</div>
          <div class="detail-sub detail-sub-badged">${loaderBadge(inst.loader)}<span>${esc(inst.mc_version)} · ${fmtPlayTime(inst.play_time_sec)}</span></div>
        </div>
      </div>
      <div class="detail-actions">
        ${
          inst.running
            ? `<button id="inst-stop" class="btn btn-danger">Stop</button>`
            : `<button id="inst-play" class="btn btn-primary">▶ Play</button>`
        }
        <button id="inst-download-mods" class="btn btn-secondary">⬇ Download mods</button>
        <button id="inst-gear" class="btn btn-secondary btn-icon" title="Instance Settings">⚙</button>
        <button id="inst-more" class="btn btn-secondary btn-icon" title="More">⋮</button>
        <div id="inst-menu" class="dropdown-menu hidden">
          <button class="dropdown-item" id="m-open-dir">Open folder</button>
          <button class="dropdown-item" id="m-duplicate">Duplicate instance</button>
          <button class="dropdown-item" id="m-share">Copy pack code</button>
          <button class="dropdown-item" id="m-sync">Auto-updating pack...</button>
          <button class="dropdown-item" id="m-export">Export .zip</button>
          <button class="dropdown-item" id="m-repair">Repair installation</button>
          <button class="dropdown-item danger" id="m-delete">Delete instance</button>
        </div>
      </div>
    </div>

    <div class="pill-group">
      <button class="pill-tab solid ${state.instanceTab === "content" ? "active" : ""}" data-itab="content">Content</button>
      <button class="pill-tab solid ${state.instanceTab === "files" ? "active" : ""}" data-itab="files">Files</button>
      <button class="pill-tab solid ${state.instanceTab === "worlds" ? "active" : ""}" data-itab="worlds">Worlds</button>
      <button class="pill-tab solid ${state.instanceTab === "backups" ? "active" : ""}" data-itab="backups">Backups</button>
      <button class="pill-tab solid ${state.instanceTab === "server" ? "active" : ""}" data-itab="server">Server</button>
      <button class="pill-tab solid ${state.instanceTab === "logs" ? "active" : ""}" data-itab="logs">Logs</button>
    </div>

    <div id="inst-tab-body"></div>
  `;

  if (inst.running) {
    document.getElementById("inst-stop").onclick = () =>
      withBusyButton(document.getElementById("inst-stop"), async () => {
        await safeCall(() => api().stop_instance(name), "Stop failed");
        await refreshInstancesOnly();
        if (state.route.view === "instance" && state.route.name === name) renderAll();
      });
  } else {
    document.getElementById("inst-play").onclick = () =>
      withBusyButton(document.getElementById("inst-play"), async () => {
        const r = await safeCall(() => launchChecked(name, state.settings.username), "Launch failed");
        if (r && r.ok) {
          toast(`Launching ${name}...`);
          await refreshInstancesOnly();
          if (state.route.view === "instance" && state.route.name === name) renderAll();
        } else if (r) {
          toast(r.error || "Launch failed", true);
        }
      });
  }

  document.getElementById("inst-download-mods").onclick = () => openDiscoverForInstance(inst, "mod");
  document.getElementById("inst-gear").onclick = () => openInstanceSettingsModal(name);
  const menu = document.getElementById("inst-menu");
  document.getElementById("inst-more").onclick = (e) => {
    e.stopPropagation();
    menu.classList.toggle("hidden");
  };
  document.getElementById("m-open-dir").onclick = () => safeCall(() => api().open_instance_folder(name, ""), "Could not open folder");
  document.getElementById("m-duplicate").onclick = async () => {
    menu.classList.add("hidden");
    const res = await safeCall(() => api().duplicate_instance(name, null), "Duplicate failed");
    if (res && res.ok) {
      toast(`Duplicating as ${res.name}...`);
      pollLoop();
    } else if (res) {
      toast(res.error || "Duplicate failed", true);
    }
  };
  document.getElementById("m-share").onclick = async () => {
    menu.classList.add("hidden");
    toast("Making the pack code...");
    const res = await safeCall(() => api().create_share_code(name), "Could not make the code");
    if (!res) return;
    if (!res.ok) return toast(res.error || "Could not make the code", true);
    await copyTextToClipboard(res.code);
    const missing = (res.not_included || []).length;
    toast(missing ? `Pack code copied. ${missing} file(s) aren't on Modrinth and were left out.` : "Pack code copied. Paste it to your friends.");
  };
  document.getElementById("m-sync").onclick = () => {
    menu.classList.add("hidden");
    openPackSyncDialog(name);
  };
  document.getElementById("m-export").onclick = async () => {
    menu.classList.add("hidden");
    const res = await safeCall(() => api().export_instance_zip(name), "Export failed");
    if (res && res.ok) {
      toast(`Exporting ${name} to backups...`);
      pollLoop();
    } else if (res) {
      toast(res.error || "Export failed", true);
    }
  };
  document.getElementById("m-repair").onclick = async () => {
    menu.classList.add("hidden");
    const res = await safeCall(() => api().repair_instance(name), "Repair failed");
    if (res && res.ok) {
      toast(`Repairing ${name}...`);
      pollLoop();
    } else if (res) {
      toast(res.error || "Repair failed", true);
    }
  };
  document.getElementById("m-delete").onclick = async () => {
    menu.classList.add("hidden");
    const ok = await confirmModal({
      title: "Delete instance",
      message: `Delete instance "${name}" permanently? Worlds, mods and configs will be lost.`,
      confirmLabel: "Delete permanently"
    });
    if (!ok) return;
    const res = await safeCall(() => api().delete_instance(name), "Delete failed");
    if (res && res.ok) {
      toast(`Deleted ${name}`);
      await refreshInstancesOnly();
      navigate({ view: "home" });
    } else if (res) {
      toast(res.error || "Cannot delete", true);
    }
  };

  const renderTabBody = async () => {
    const body = document.getElementById("inst-tab-body");
    if (!body) return;
    if (state.instanceTab === "content") await renderInstanceContent(body, inst, seq);
    else if (state.instanceTab === "files") await renderInstanceFiles(body, inst, seq);
    else if (state.instanceTab === "worlds") await renderInstanceWorlds(body, inst, seq);
    else if (state.instanceTab === "backups") await renderInstanceBackups(body, inst, seq);
    else if (state.instanceTab === "server") await renderInstanceServerTab(body, inst, seq);
    else if (state.instanceTab === "logs") await renderInstanceLogs(body, inst, seq);
  };

  stage.querySelectorAll("[data-itab]").forEach((b) => {
    b.onclick = () => {
      if (b.dataset.itab === "server" && !isServerCreationAllowed()) {
        showRestrictedServerNotice();
        return;
      }
      state.instanceTab = b.dataset.itab;
      stage.querySelectorAll("[data-itab]").forEach((p) => p.classList.toggle("active", p.dataset.itab === state.instanceTab));
      renderTabBody();
    };
  });

  await renderTabBody();
}

async function renderInstanceContent(body, inst, seq) {
  let items = (await safeCall(() => api().list_instance_content(inst.name), "Failed to list content")) || [];
  if (seq !== state.renderSeq || !body.isConnected) return;

  body.innerHTML = `
    <div class="content-toolbar">
      <div class="search-wrap" style="flex:1;min-width:160px;">
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="11" cy="11" r="8"></circle><line x1="21" y1="21" x2="16.65" y2="16.65"></line></svg>
        <input id="c-search" class="input" style="height:32px;" value="${esc(state.contentSearch)}" placeholder="Filter installed content..." />
      </div>
      <select id="c-type" class="select" style="width:130px;height:32px;">
        <option value="all" ${state.contentFilter === "all" ? "selected" : ""}>All Types</option>
        <option value="mod" ${state.contentFilter === "mod" ? "selected" : ""}>Mods</option>
        <option value="resourcepack" ${state.contentFilter === "resourcepack" ? "selected" : ""}>Resource Packs</option>
        <option value="shader" ${state.contentFilter === "shader" ? "selected" : ""}>Shaders</option>
        <option value="datapack" ${state.contentFilter === "datapack" ? "selected" : ""}>Datapacks</option>
      </select>
      <button id="c-check" class="btn btn-secondary btn-sm" title="Look for missing, duplicated or wrong mods">Check for problems</button>
      <button id="c-updates" class="btn btn-secondary btn-sm" title="Look for newer versions on Modrinth">Check for updates</button>
      <button id="c-undo" class="btn btn-secondary btn-sm hidden" title="Put back the mod versions you had before the last update">Undo last update</button>
      <button id="c-upload" class="btn btn-secondary btn-sm">+ Import Local</button>
      <button id="c-browse" class="btn btn-primary btn-sm">Browse content</button>
    </div>
    <div id="c-summary-bar"></div>
    <div id="c-list"></div>
  `;

  const reloadContent = async () => {
    if (seq !== state.renderSeq || !body.isConnected) return;
    items = (await safeCall(() => api().list_instance_content(inst.name), "Reload failed")) || items;
    renderListOnly();
  };
  document.getElementById("c-check").onclick = () =>
    withBusyButton(document.getElementById("c-check"), async () => {
      const pf = await safeCall(() => api().preflight_check(inst.name), "Check failed");
      if (!pf || !pf.ok) return;
      if (!pf.issues.length) {
        toast("No problems found");
        return;
      }
      const choice = await preflightDialog(inst.name, pf.issues, true);
      if (choice !== "fix") return;
      const fx = await safeCall(() => api().apply_preflight_fixes(inst.name, pf.issues.filter((i) => i.fix).flatMap((i) => i.fix.actions)), "Could not fix");
      if (!fx) return;
      if (fx.failed && fx.failed.length) toast(`Could not fix: ${fx.failed.join("; ")}`, true);
      else toast(fx.done.join(", ") || "Done");
      for (const tid of fx.task_ids || []) await waitForTask(tid);
      await reloadContent();
    });
  document.getElementById("c-updates").onclick = () =>
    withBusyButton(document.getElementById("c-updates"), async () => {
      const res = await safeCall(() => api().check_content_updates(inst.name), "Update check failed");
      if (!res) return;
      if (!res.ok) return toast(res.error || "Update check failed", true);
      if (!res.updates.length) {
        toast(`Everything is up to date (${res.checked} checked${res.not_on_modrinth ? `, ${res.not_on_modrinth} not on Modrinth` : ""})`);
        return;
      }
      const chosen = await updatesDialog(inst.name, res);
      if (!chosen || !chosen.length) return;
      const a = await safeCall(() => api().apply_content_updates(inst.name, chosen), "Update failed");
      if (!a) return;
      if (!a.ok) return toast(a.error || "Update failed", true);
      toast(`Updating ${chosen.length} item(s)...`);
      pollLoop();
      const t = await waitForTask(a.task_id);
      if (t && t.error) toast(t.error, !t.cancelled);
      else toast("Updated");
      await reloadContent();
      refreshUndo();
    });
  const undoBtn = document.getElementById("c-undo");
  const refreshUndo = async () => {
    const u = await safeCall(() => api().get_update_undo(inst.name), "Undo check failed");
    if (u) undoBtn.classList.toggle("hidden", !u.count);
  };
  refreshUndo();
  undoBtn.onclick = () =>
    withBusyButton(undoBtn, async () => {
      const ok = await confirmModal({
        title: "Undo last update",
        message: `Put back the versions "${inst.name}" had before its last mod update?`,
        confirmLabel: "Undo update",
        danger: false
      });
      if (!ok) return;
      const r = await safeCall(() => api().undo_content_updates(inst.name), "Undo failed");
      if (r) toast(r.ok ? `Restored ${r.restored} item(s)${r.skipped.length ? `, ${r.skipped.length} skipped because you removed or changed them` : ""}` : r.error, !r.ok);
      await reloadContent();
      refreshUndo();
    });

  const typeLabelMap = {
    mod: "Mod",
    resourcepack: "Resource Pack",
    shader: "Shader",
    datapack: "Datapack"
  };

  const renderListOnly = () => {
    const listEl = document.getElementById("c-list");
    const sumEl = document.getElementById("c-summary-bar");
    if (!listEl) return;
    let filtered = items;
    if (state.contentFilter !== "all") filtered = filtered.filter((i) => i.type === state.contentFilter);
    if (state.contentSearch.trim()) {
      const q = state.contentSearch.trim().toLowerCase();
      filtered = filtered.filter(
        (i) => i.name.toLowerCase().includes(q) || (i.display_name && i.display_name.toLowerCase().includes(q))
      );
    }

    if (sumEl) {
      if (filtered.length > 0) {
        const enCount = filtered.filter((i) => i.enabled).length;
        const disCount = filtered.length - enCount;
        sumEl.innerHTML = `
          <div class="content-summary-bar">
            <span><strong>${enCount}</strong> active · <strong>${disCount}</strong> disabled (${filtered.length} total)</span>
            <div style="display:flex;gap:6px;">
              ${disCount > 0 ? `<button id="c-en-all" class="btn btn-secondary btn-sm" style="height:26px;font-size:11.5px;">Enable All</button>` : ""}
              ${enCount > 0 ? `<button id="c-dis-all" class="btn btn-secondary btn-sm" style="height:26px;font-size:11.5px;">Disable All</button>` : ""}
            </div>
          </div>
        `;
        const enBtn = document.getElementById("c-en-all");
        const disBtn = document.getElementById("c-dis-all");
        if (enBtn) {
          enBtn.onclick = () =>
            withBusyButton(enBtn, async () => {
              const r = await safeCall(() => api().set_all_content_enabled(inst.name, state.contentFilter, true), "Enable all failed");
              if (r && r.ok) {
                items = (await safeCall(() => api().list_instance_content(inst.name), "Reload failed")) || items;
                toast(`Enabled ${r.changed} item(s)`);
                renderListOnly();
              }
            });
        }
        if (disBtn) {
          disBtn.onclick = () =>
            withBusyButton(disBtn, async () => {
              const r = await safeCall(() => api().set_all_content_enabled(inst.name, state.contentFilter, false), "Disable all failed");
              if (r && r.ok) {
                items = (await safeCall(() => api().list_instance_content(inst.name), "Reload failed")) || items;
                toast(`Disabled ${r.changed} item(s)`);
                renderListOnly();
              }
            });
        }
      } else {
        sumEl.innerHTML = "";
      }
    }

    if (filtered.length === 0) {
      listEl.innerHTML = `
        <div class="empty-state">
          <h3>No content installed</h3>
          Browse online or import local files, .zip packs, or folders
          <div style="margin-top:14px;display:flex;justify-content:center;gap:10px;">
            <button class="btn btn-secondary" id="empty-upload">Import file / .zip / folder</button>
            <button class="btn btn-primary" id="empty-browse">Browse content</button>
          </div>
        </div>`;
      document.getElementById("empty-upload").onclick = () => document.getElementById("c-upload").click();
      document.getElementById("empty-browse").onclick = () => document.getElementById("c-browse").click();
      return;
    }

    listEl.innerHTML = filtered
      .map(
        (item) => {
          const title = item.display_name || item.name;
          const fileHint = title !== item.name ? ` · ${item.name}` : "";
          return `
      <div class="content-row ${item.enabled ? "" : "is-disabled"}">
        <div class="content-info">
          <div class="content-name">${esc(title)}${item.is_dir ? `<span class="content-dir-badge">Folder</span>` : ""}</div>
          <div class="content-sub">${esc(typeLabelMap[item.type] || item.type)}${esc(fileHint)} · ${fmtBytes(item.size_bytes)}</div>
        </div>
        <div class="content-actions">
          ${item.enabled ? "" : `<span class="content-state-lbl off">Disabled</span>`}
          <button class="toggle ${item.enabled ? "on" : ""} c-toggle" data-type="${esc(item.type)}" data-fn="${esc(item.filename)}" title="${item.enabled ? "Disable" : "Enable"}"></button>
          <button class="btn-icon-ghost danger c-del" data-type="${esc(item.type)}" data-fn="${esc(item.filename)}" title="Delete ${esc(title)}" aria-label="Delete ${esc(title)}">${TRASH_ICON_SVG}</button>
        </div>
      </div>`;
        }
      )
      .join("");

    listEl.querySelectorAll(".c-toggle").forEach((t) => {
      t.onclick = () =>
        withBusyButton(t, async () => {
          const r = await safeCall(() => api().toggle_content_item(inst.name, t.dataset.type, t.dataset.fn), "Toggle failed");
          if (r && r.ok) {
            items = (await safeCall(() => api().list_instance_content(inst.name), "Reload failed")) || items;
            renderListOnly();
          } else if (r && r.error) {
            toast(r.error, true);
          }
        });
    });
    listEl.querySelectorAll(".c-del").forEach((b) => {
      b.onclick = () =>
        withBusyButton(b, async () => {
          const ok = await confirmModal({ title: "Delete file?", message: `${b.dataset.fn} will be removed from this instance.`, confirmLabel: "Delete" });
          if (!ok) return;
          const r = await safeCall(() => api().delete_content_item(inst.name, b.dataset.type, b.dataset.fn), "Delete failed");
          if (r && r.ok) {
            items = (await safeCall(() => api().list_instance_content(inst.name), "Reload failed")) || items;
            renderListOnly();
          }
        });
    });
  };

  document.getElementById("c-search").oninput = (e) => {
    state.contentSearch = e.target.value;
    renderListOnly();
  };
  document.getElementById("c-type").onchange = (e) => {
    state.contentFilter = e.target.value;
    renderListOnly();
  };
  document.getElementById("c-upload").onclick = () => {
    const ctype = state.contentFilter === "all" ? "auto" : state.contentFilter;
    openImportContentModal(inst, ctype, async () => {
      items = (await safeCall(() => api().list_instance_content(inst.name), "Reload failed")) || items;
      renderListOnly();
    });
  };
  document.getElementById("c-browse").onclick = () => {
    const t = state.contentFilter === "all" ? "mod" : state.contentFilter;
    openDiscoverForInstance(inst, t);
  };

  renderListOnly();
}

function openImportContentModal(inst, defaultType = "auto", onImported = null) {
  const mySeq = ++state.modalSeq;
  const targets = [
    { id: "auto", label: "Auto-detect" },
    { id: "mod", label: "Mods" },
    { id: "shader", label: "Shaderpacks" },
    { id: "resourcepack", label: "Resource Packs" },
    { id: "datapack", label: "Datapacks" },
    { id: "config", label: "Config" }
  ];
  let targetType = targets.some((t) => t.id === defaultType) ? defaultType : "auto";
  let queuedPaths = [];
  let previews = [];

  const addPaths = async (newList) => {
    let added = false;
    for (const raw of newList || []) {
      const clean = String(raw || "").trim().replace(/^["']+|["']+$/g, "");
      if (clean && !queuedPaths.includes(clean)) {
        queuedPaths.push(clean);
        added = true;
      }
    }
    if (added) {
      await refreshPreview();
    }
  };

  const refreshPreview = async () => {
    if (!queuedPaths.length) {
      previews = [];
      render();
      return;
    }
    const res = await safeCall(() => api().inspect_local_content(queuedPaths, targetType), "Inspect failed");
    if (state.modalSeq !== mySeq) return;
    previews = Array.isArray(res) ? res : [];
    render();
  };

  const kindIcon = (k) => {
    if (k === "folder") return UI_ICONS.folder;
    if (k === "zip") return UI_ICONS.zip;
    if (k === "missing") return UI_ICONS.warn;
    return UI_ICONS.file;
  };

  const render = () => {
    const queueHtml = previews.length
      ? previews
          .map(
            (item, idx) => `
          <div class="import-queue-row">
            <div class="import-queue-ico">${kindIcon(item.source_kind)}</div>
            <div class="import-queue-info">
              <div class="import-queue-name">${esc(item.name)}</div>
              <div class="import-queue-path" title="${esc(item.path)}">${esc(item.path)}</div>
            </div>
            <span class="${item.warn ? "import-badge-warn" : "import-badge"}" title="${esc(item.detail)}">${esc(item.badge)} · ${esc(item.detail)}</span>
            <button class="icon-circle-btn imp-rm" data-idx="${idx}" title="Remove" style="width:26px;height:26px;font-size:12px;">✕</button>
          </div>`
          )
          .join("")
      : `<div class="settings-box" style="text-align:center;font-size:12.5px;color:var(--text-muted);padding:18px;">No files, .zip archives, or folders queued yet. Pick one above or paste a path.</div>`;

    showModal(`
      <div class="modal-header">
        <div style="display:flex;align-items:center;gap:10px;flex-wrap:wrap;">
          <h2>Import Local Content</h2>
          <span class="badge">${esc(inst.name)}</span>
        </div>
        <button class="icon-circle-btn" data-close-modal>✕</button>
      </div>
      <div class="modal-body" style="max-height:74vh;overflow-y:auto;">
        <div class="setting-block">
          <h4>Destination</h4>
          <div class="pill-group" style="flex-wrap:wrap;">
            ${targets.map((t) => `<button class="pill-tab ${targetType === t.id ? "active" : ""}" data-imp-t="${t.id}">${targetType === t.id ? "✓ " : ""}${esc(t.label)}</button>`).join("")}
          </div>
          <p class="setting-desc" style="margin-top:8px;">Auto-detect routes <b>.jar</b> mods, shader/resource/datapack <b>.zip</b>s &amp; folders, and bundle <b>.zip</b>s/folders containing <b>mods/</b>, <b>shaderpacks/</b>, <b>resourcepacks/</b>, <b>datapacks/</b>, or <b>config/</b>.</p>
        </div>

        <div class="import-picker-grid">
          <button class="import-picker-card" id="imp-pick-files">
            <span class="import-picker-ico">${UI_ICONS.file}</span>
            <span class="import-picker-title">Select File(s)</span>
            <span class="import-picker-sub">.jar, .zip, configs</span>
          </button>
          <button class="import-picker-card" id="imp-pick-zips">
            <span class="import-picker-ico">${UI_ICONS.zip}</span>
            <span class="import-picker-title">Select .zip Archive</span>
            <span class="import-picker-sub">Pack or mod bundle</span>
          </button>
          <button class="import-picker-card" id="imp-pick-folder">
            <span class="import-picker-ico">${UI_ICONS.folder}</span>
            <span class="import-picker-title">Select Folder</span>
            <span class="import-picker-sub">Mods or unpacked pack</span>
          </button>
        </div>

        <div class="import-path-row">
          <input id="imp-path-inp" class="input" placeholder="Or paste a local file, .zip, or folder path..." />
          <button id="imp-path-add" class="btn btn-secondary btn-sm">Add Path</button>
        </div>

        <div style="display:flex;align-items:center;justify-content:space-between;margin:12px 0 6px;">
          <span style="font-size:12.5px;font-weight:700;color:var(--text-secondary);">Queued items (${queuedPaths.length})</span>
          ${queuedPaths.length ? `<button id="imp-clear" class="btn btn-ghost btn-sm">Clear all</button>` : ""}
        </div>
        <div id="imp-queue" class="import-queue">${queueHtml}</div>
      </div>
      <div class="modal-footer">
        <button class="btn btn-secondary" data-close-modal>Cancel</button>
        <button class="btn btn-primary" id="imp-go" ${queuedPaths.length === 0 ? "disabled" : ""}>Import to ${esc(inst.name)}</button>
      </div>
    `, true);

    state.modalSeq = mySeq;

    document.querySelectorAll("[data-imp-t]").forEach((b) => {
      b.onclick = () => {
        targetType = b.dataset.impT;
        refreshPreview();
      };
    });

    document.getElementById("imp-pick-files").onclick = async () => {
      const picked = await safeCall(
        () => api().pick_files("Select content files", ["Minecraft Content (*.jar;*.zip;*.toml;*.json;*.cfg;*.properties)", "All files (*.*)"]),
        "File picker failed"
      );
      if (state.modalSeq !== mySeq) return;
      if (picked && picked.length) await addPaths(picked);
    };

    document.getElementById("imp-pick-zips").onclick = async () => {
      const picked = await safeCall(
        () => api().pick_files("Select .zip archives", ["Zip Archives (*.zip)", "All files (*.*)"]),
        "Zip picker failed"
      );
      if (state.modalSeq !== mySeq) return;
      if (picked && picked.length) await addPaths(picked);
    };

    document.getElementById("imp-pick-folder").onclick = async () => {
      const picked = await safeCall(() => api().pick_folder("Select content folder"), "Folder picker failed");
      if (state.modalSeq !== mySeq) return;
      if (picked) await addPaths([picked]);
    };

    const pathInp = document.getElementById("imp-path-inp");
    const addTypedPath = async () => {
      const v = pathInp.value.trim();
      if (!v) return;
      pathInp.value = "";
      await addPaths([v]);
    };
    document.getElementById("imp-path-add").onclick = addTypedPath;
    pathInp.onkeydown = (e) => {
      if (e.key === "Enter") {
        e.preventDefault();
        addTypedPath();
      }
    };

    const clearBtn = document.getElementById("imp-clear");
    if (clearBtn) {
      clearBtn.onclick = () => {
        queuedPaths = [];
        previews = [];
        render();
      };
    }

    document.querySelectorAll(".imp-rm").forEach((b) => {
      b.onclick = () => {
        const idx = Number(b.dataset.idx);
        queuedPaths.splice(idx, 1);
        refreshPreview();
      };
    });

    document.getElementById("imp-go").onclick = () =>
      withBusyButton(document.getElementById("imp-go"), async () => {
        const res = await safeCall(() => api().import_local_content(inst.name, queuedPaths, targetType), "Import failed");
        if (!res) return;
        if (!res.ok) {
          toast(res.error || "Import failed", true);
          return;
        }
        const b = res.breakdown || {};
        const labels = [
          ["mod", "mod"],
          ["shader", "shader"],
          ["resourcepack", "resourcepack"],
          ["datapack", "datapack"],
          ["config", "config file"]
        ];
        const parts = [];
        for (const [key, lbl] of labels) {
          const n = b[key] || 0;
          if (n > 0) parts.push(`${n} ${lbl}${n === 1 ? "" : "s"}`);
        }
        if (res.added > 0) {
          toast(`Imported ${parts.join(", ")} into ${inst.name}`);
          if (res.skipped && res.skipped.length) {
            toast(`Skipped ${res.skipped.length} item(s): ${res.skipped[0].name} (${res.skipped[0].reason})`, true);
          }
          closeModal();
          if (onImported) await onImported(res);
        } else {
          const firstReason = res.skipped && res.skipped.length ? `${res.skipped[0].name}: ${res.skipped[0].reason}` : "No matching content found";
          toast(firstReason, true);
        }
      });
  };

  render();
}

async function renderInstanceFiles(body, inst, seq) {
  if (state.editingFile) {
    const res = await safeCall(() => api().read_instance_file(inst.name, state.editingFile), "Cannot read file");
    if (seq !== state.renderSeq || !body.isConnected) return;
    if (!res || !res.ok) {
      toast((res && res.error) || "Cannot open file", true);
      state.editingFile = null;
      return renderInstanceFiles(body, inst, seq);
    }
    body.innerHTML = `
      <div class="content-toolbar">
        <button id="f-back" class="btn btn-secondary btn-sm">← Back</button>
        <span style="font-weight:700;flex:1;">${esc(state.editingFile)}</span>
        <button id="f-save" class="btn btn-primary btn-sm">Save File</button>
      </div>
      <textarea id="f-editor" class="textarea" style="height:400px;">${esc(res.content)}</textarea>
    `;
    document.getElementById("f-back").onclick = () => {
      state.editingFile = null;
      renderInstanceFiles(body, inst, seq);
    };
    document.getElementById("f-save").onclick = () =>
      withBusyButton(document.getElementById("f-save"), async () => {
        const r = await safeCall(
          () => api().save_instance_file(inst.name, state.editingFile, document.getElementById("f-editor").value),
          "Save failed"
        );
        if (r && r.ok) toast("File saved");
      });
    return;
  }

  const entries = (await safeCall(() => api().list_instance_files(inst.name, state.currentSubPath), "Cannot list files")) || [];
  if (seq !== state.renderSeq || !body.isConnected) return;
  const parts = state.currentSubPath ? state.currentSubPath.split("/") : [];
  body.innerHTML = `
    <div class="content-toolbar">
      ${parts.length ? `<button id="f-up" class="btn btn-secondary btn-sm">↑ Up</button>` : ""}
      <span style="font-weight:700;flex:1;">/${esc(state.currentSubPath)}</span>
      <button id="f-open-exp" class="btn btn-secondary btn-sm">Open in Explorer</button>
    </div>
    <div id="f-list"></div>
  `;
  if (parts.length) {
    document.getElementById("f-up").onclick = () => {
      parts.pop();
      state.currentSubPath = parts.join("/");
      renderInstanceFiles(body, inst, seq);
    };
  }
  document.getElementById("f-open-exp").onclick = () => safeCall(() => api().open_instance_folder(inst.name, state.currentSubPath), "Open folder failed");

  const listEl = document.getElementById("f-list");
  listEl.innerHTML = entries
    .map(
      (e) => `
    <div class="content-row">
      <div class="content-info" style="cursor:pointer;" data-open-rel="${esc(e.rel_path)}" data-isdir="${e.is_dir}">
        <div class="content-name with-ico">${e.is_dir ? UI_ICONS.folder : UI_ICONS.file}<span>${esc(e.name)}</span></div>
        <div class="content-sub">${e.is_dir ? "Folder" : fmtBytes(e.size_bytes)}</div>
      </div>
      <button class="btn btn-danger btn-sm f-del" data-rel="${esc(e.rel_path)}">Delete</button>
    </div>`
    )
    .join("");

  listEl.querySelectorAll("[data-open-rel]").forEach((el) => {
    el.onclick = () => {
      if (el.dataset.isdir === "true") {
        state.currentSubPath = el.dataset.openRel;
        renderInstanceFiles(body, inst, seq);
      } else {
        state.editingFile = el.dataset.openRel;
        renderInstanceFiles(body, inst, seq);
      }
    };
  });
  listEl.querySelectorAll(".f-del").forEach((b) => {
    b.onclick = async () => {
      const ok = await confirmModal({
        title: "Delete file or folder",
        message: `Delete "${b.dataset.rel}" permanently?`,
        confirmLabel: "Delete"
      });
      if (!ok) return;
      const r = await safeCall(() => api().delete_instance_file(inst.name, b.dataset.rel), "Delete failed");
      if (r && r.ok) renderInstanceFiles(body, inst, seq);
      else if (r) toast(r.error || "Delete failed", true);
    };
  });
}

async function renderInstanceWorlds(body, inst, seq) {
  const [worldsRes, backupsRes] = await Promise.all([
    safeCall(() => api().list_instance_worlds(inst.name), "Failed to load worlds"),
    safeCall(() => api().list_backups(inst.name), "Failed to load backups")
  ]);
  const worlds = worldsRes || [];
  const worldBackups = (backupsRes || []).filter((b) => b.type === "world");
  if (seq !== state.renderSeq || !body.isConnected) return;
  body.innerHTML = `
    <div class="content-toolbar">
      <input id="w-src" class="input" style="flex:1;height:34px;" placeholder="Drive link, .zip or folder path..." />
      <button id="w-zip" class="btn btn-secondary btn-sm">.zip</button>
      <button id="w-dir" class="btn btn-secondary btn-sm">Folder</button>
      <button id="w-add" class="btn btn-primary btn-sm">Install World</button>
    </div>
    <div id="w-list"></div>
    <div class="section-header" style="margin-top:22px;">
      <h2 style="font-size:16px;">World Backups (${worldBackups.length})</h2>
      <button id="wb-open-dir" class="btn btn-secondary btn-sm">Open Backups Folder</button>
    </div>
    <div id="wb-list"></div>
  `;

  document.getElementById("wb-open-dir").onclick = () => safeCall(() => api().open_backups_folder(), "Open failed");
  document.getElementById("w-zip").onclick = async () => {
    const p = await safeCall(() => api().pick_file("Pick world zip", ["Zip files (*.zip)"]), "File picker failed");
    if (p && document.getElementById("w-src")) document.getElementById("w-src").value = p;
  };
  document.getElementById("w-dir").onclick = async () => {
    const p = await safeCall(() => api().pick_folder("Pick world folder"), "Folder picker failed");
    if (p && document.getElementById("w-src")) document.getElementById("w-src").value = p;
  };
  document.getElementById("w-add").onclick = () =>
    withBusyButton(document.getElementById("w-add"), async () => {
      const src = document.getElementById("w-src").value.trim();
      if (!src) return toast("Enter a world path or link first", true);
      const res = await safeCall(() => api().install_world(inst.name, src), "World install failed");
      if (res && res.ok) {
        toast("Installing world...");
        pollLoop();
      } else if (res) {
        toast(res.error || "Install failed", true);
      }
    });

  const listEl = document.getElementById("w-list");
  if (worlds.length === 0) {
    listEl.innerHTML = `<div class="empty-state"><h3>No worlds found</h3>Install a world zip/folder or create one in-game.</div>`;
  } else {
    listEl.innerHTML = worlds
      .map(
        (w) => `
      <div class="content-row world-card">
        <div style="display:flex;align-items:center;gap:10px;min-width:0;flex:1;">
          ${w.icon ? `<img src="${w.icon}" style="width:42px;height:42px;border-radius:8px;object-fit:cover;" />` : `<div style="width:42px;height:42px;border-radius:8px;background:var(--bg-surface-2);display:flex;align-items:center;justify-content:center;color:var(--text-muted);">${UI_ICONS.world}</div>`}
          <div class="content-info">
            <div class="content-name">${esc(w.name)}</div>
            <div class="content-sub">${fmtBytes(w.size_bytes)} · ${w.has_level_dat ? "Valid level.dat" : "Missing level.dat"}</div>
          </div>
        </div>
        <div class="content-actions">
          <button class="btn btn-secondary btn-sm w-bak" data-w="${esc(w.name)}">Backup</button>
          <button class="btn btn-danger btn-sm w-del" data-w="${esc(w.name)}">Delete</button>
        </div>
      </div>`
      )
      .join("");

    listEl.querySelectorAll(".w-bak").forEach((b) => {
      b.onclick = () =>
        withBusyButton(b, async () => {
          const res = await safeCall(() => api().backup_world(inst.name, b.dataset.w), "Backup failed");
          if (res && res.ok) {
            toast(`Backing up ${b.dataset.w}...`);
            pollLoop();
          } else if (res) {
            toast(res.error || "Backup failed", true);
          }
        });
    });
    listEl.querySelectorAll(".w-del").forEach((b) => {
      b.onclick = async () => {
        const ok = await confirmModal({
          title: "Delete world",
          message: `Delete world "${b.dataset.w}" permanently?`,
          confirmLabel: "Delete world"
        });
        if (!ok) return;
        const r = await safeCall(() => api().delete_world(inst.name, b.dataset.w), "Delete world failed");
        if (r && r.ok) renderInstanceWorlds(body, inst, seq);
        else if (r) toast(r.error || "Delete failed", true);
      };
    });
  }

  const wbList = document.getElementById("wb-list");
  if (!worldBackups.length) {
    wbList.innerHTML = `<div class="settings-box" style="font-size:12.5px;color:var(--text-muted);">No world backups yet. One is made by itself when you close the game (the last 3 of each world are kept), or click "Backup" on any world above.</div>`;
    return;
  }
  wbList.innerHTML = worldBackups
    .map(
      (b) => `
    <div class="content-row">
      <div class="content-info">
        <div class="content-name">${esc(b.world || b.filename)} ${b.auto ? `<span class="backup-badge">Automatic</span> ` : ""}<span class="backup-badge">${esc(new Date(b.created_at * 1000).toLocaleString())}</span></div>
        <div class="content-sub">${esc(b.filename)} · ${fmtBytes(b.size_bytes)}</div>
      </div>
      <div class="content-actions">
        <button class="btn btn-primary btn-sm wb-rest" data-fn="${esc(b.filename)}" data-w="${esc(b.world || "world")}">↺ Restore</button>
        <button class="btn btn-danger btn-sm wb-del" data-fn="${esc(b.filename)}">Delete</button>
      </div>
    </div>`
    )
    .join("");

  wbList.querySelectorAll(".wb-rest").forEach((b) => {
    b.onclick = async () => {
      const ok = await confirmModal({
        title: "Restore world backup",
        message: `Replace current world "${b.dataset.w}" in "${inst.name}" with backup "${b.dataset.fn}"?`,
        confirmLabel: "Replace & Restore"
      });
      if (!ok) return;
      const res = await safeCall(() => api().restore_backup(b.dataset.fn, inst.name), "Restore failed");
      if (res && res.ok) {
        toast(`Restoring ${b.dataset.w}...`);
        pollLoop();
      } else if (res) toast(res.error || "Restore failed", true);
    };
  });
  wbList.querySelectorAll(".wb-del").forEach((b) => {
    b.onclick = async () => {
      const ok = await confirmModal({
        title: "Delete backup",
        message: `Delete backup "${b.dataset.fn}" permanently?`,
        confirmLabel: "Delete backup"
      });
      if (!ok) return;
      const res = await safeCall(() => api().delete_backup(b.dataset.fn), "Delete failed");
      if (res && res.ok) {
        toast("Backup deleted");
        renderInstanceWorlds(body, inst, seq);
      } else if (res) toast(res.error || "Delete failed", true);
    };
  });
}

async function renderInstanceBackups(body, inst, seq) {
  const backups = (await safeCall(() => api().list_backups(inst.name), "Failed to load backups")) || [];
  if (seq !== state.renderSeq || !body.isConnected) return;
  body.innerHTML = `
    <div class="card" style="margin-bottom:14px;">
      <div style="display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap;">
        <div>
          <h3 style="margin-bottom:4px;">Backups &amp; Export for "${esc(inst.name)}"</h3>
          <p class="setting-desc" style="margin:0;">Create snapshots of your mods, configs, and worlds, restore an older backup, or export a shareable .zip.</p>
        </div>
        <div style="display:flex;gap:8px;align-items:center;flex-wrap:wrap;">
          <button id="bk-create" class="btn btn-primary btn-sm">+ Create Full Backup</button>
          <button id="bk-export" class="btn btn-secondary btn-sm">Export Share .zip</button>
          <button id="bk-folder" class="btn btn-secondary btn-sm">Open Folder</button>
        </div>
      </div>
    </div>
    <div id="bk-list"></div>
  `;
  document.getElementById("bk-create").onclick = () =>
    withBusyButton(document.getElementById("bk-create"), async () => {
      const res = await safeCall(() => api().create_instance_backup(inst.name, true), "Backup failed");
      if (res && res.ok) {
        toast(`Backing up ${inst.name}...`);
        pollLoop();
      } else if (res) toast(res.error || "Failed", true);
    });
  document.getElementById("bk-export").onclick = () =>
    withBusyButton(document.getElementById("bk-export"), async () => {
      const res = await safeCall(() => api().export_instance_zip(inst.name), "Export failed");
      if (res && res.ok) {
        toast(`Exporting ${inst.name}...`);
        pollLoop();
      } else if (res) toast(res.error || "Failed", true);
    });
  document.getElementById("bk-folder").onclick = () => safeCall(() => api().open_backups_folder(), "Open failed");

  const listEl = document.getElementById("bk-list");
  if (!backups.length) {
    listEl.innerHTML = `<div class="empty-state"><h3>No backups for ${esc(inst.name)} yet</h3>Click "+ Create Full Backup" above or backup individual worlds.</div>`;
    return;
  }
  listEl.innerHTML = backups
    .map(
      (b) => `
    <div class="content-row">
      <div class="content-info">
        <div class="content-name">${b.type === "world" ? `${esc(b.world || b.filename)}` : `${esc(b.filename)}`} <span class="backup-badge">${b.type === "world" ? "World" : "Instance"}</span></div>
        <div class="content-sub">${esc(b.filename)} · ${fmtBytes(b.size_bytes)} · ${esc(new Date(b.created_at * 1000).toLocaleString())}</div>
      </div>
      <div class="content-actions">
        <button class="btn btn-primary btn-sm bk-rest" data-fn="${esc(b.filename)}" data-type="${esc(b.type)}">↺ Restore (Replace)</button>
        <button class="btn btn-danger btn-sm bk-del" data-fn="${esc(b.filename)}">Delete</button>
      </div>
    </div>`
    )
    .join("");

  listEl.querySelectorAll(".bk-rest").forEach((b) => {
    b.onclick = async () => {
      const ok = await confirmModal({
        title: "Restore backup",
        message: `Replace current ${b.dataset.type === "world" ? "world" : "instance files"} in "${inst.name}" with "${b.dataset.fn}"?`,
        confirmLabel: "Replace & Restore"
      });
      if (!ok) return;
      const res = await safeCall(() => api().restore_backup(b.dataset.fn, inst.name), "Restore failed");
      if (res && res.ok) {
        toast(`Restoring backup into ${inst.name}...`);
        pollLoop();
      } else if (res) toast(res.error || "Restore failed", true);
    };
  });
  listEl.querySelectorAll(".bk-del").forEach((b) => {
    b.onclick = async () => {
      const ok = await confirmModal({
        title: "Delete backup",
        message: `Delete backup "${b.dataset.fn}" permanently?`,
        confirmLabel: "Delete"
      });
      if (!ok) return;
      const res = await safeCall(() => api().delete_backup(b.dataset.fn), "Delete failed");
      if (res && res.ok) {
        toast("Backup deleted");
        renderInstanceBackups(body, inst, seq);
      } else if (res) toast(res.error || "Delete failed", true);
    };
  });
}

async function renderInstanceLogs(body, inst, seq) {
  const res = (await safeCall(() => api().get_instance_logs(inst.name), "Failed to load logs")) || { lines: [], live: false };
  if (seq !== state.renderSeq || !body.isConnected) return;
  let lines = res.lines || [];
  body.innerHTML = `
    <div class="content-toolbar">
      <span id="log-status-lbl" style="font-size:12.5px;color:var(--text-secondary);flex:1;">${res.live ? "Live game logs" : "Latest log"} (${lines.length} lines)</span>
      <button id="log-refresh" class="btn btn-secondary btn-sm">Refresh</button>
      <button id="log-copy" class="btn btn-secondary btn-sm">Copy</button>
    </div>
    <div id="log-box" class="log-box">${lines.length ? lines.map((l) => `<div class="log-line ${/error|exception|fatal/i.test(l) ? "err" : ""}">${esc(l)}</div>`).join("") : "No logs recorded yet."}</div>
  `;
  const box = document.getElementById("log-box");
  box.scrollTop = box.scrollHeight;
  document.getElementById("log-refresh").onclick = () => renderInstanceLogs(body, inst, seq);
  document.getElementById("log-copy").onclick = async () => {
    const ok = await copyText(lines.join("\n"));
    toast(ok ? "Logs copied to clipboard" : "Could not copy logs", !ok);
  };
}

function renderInstanceShare(body, inst) {
  body.innerHTML = `
    <div class="card">
      <h3 style="margin-bottom:6px;">Share or Export "${esc(inst.name)}"</h3>
      <p class="setting-desc">Bundle your mods, configs, resource packs, and shaders into a clean .zip ready to upload to Google Drive or share with friends.</p>
      <div style="display:flex;gap:10px;margin-top:12px;">
        <button id="sh-export" class="btn btn-primary">Export .zip to Backups</button>
        <button id="sh-folder" class="btn btn-secondary">Open Instance Folder</button>
      </div>
    </div>
  `;
  document.getElementById("sh-export").onclick = () =>
    withBusyButton(document.getElementById("sh-export"), async () => {
      const res = await safeCall(() => api().export_instance_zip(inst.name), "Export failed");
      if (res && res.ok) {
        toast(`Exporting ${inst.name} to backups...`);
        pollLoop();
      } else if (res) {
        toast(res.error || "Export failed", true);
      }
    });
  document.getElementById("sh-folder").onclick = () => safeCall(() => api().open_instance_folder(inst.name, ""), "Could not open folder");
}

async function renderScreenshots(stage, seq) {
  stage.innerHTML = `<div class="section-header"><h2>Screenshots</h2></div><div id="shots-wrap" class="shots-grid"><div style="color:var(--text-secondary);">Scanning screenshots...</div></div>`;
  const shots = (await safeCall(() => api().list_all_screenshots(), "Failed to scan screenshots")) || [];
  if (seq !== state.renderSeq) return;
  const wrap = document.getElementById("shots-wrap");
  if (!wrap) return;
  if (shots.length === 0) {
    wrap.className = "";
    wrap.innerHTML = `<div class="empty-state"><h3>No screenshots yet</h3>Press F2 inside Minecraft to capture screenshots.</div>`;
    return;
  }
  wrap.innerHTML = shots
    .map(
      (s) => `
    <div class="shot-card" data-path="${esc(s.path)}">
      <img src="${s.thumb}" alt="" />
      <div class="shot-meta"><strong>${esc(s.instance)}</strong> · ${esc(s.filename)}</div>
    </div>`
    )
    .join("");
  wrap.querySelectorAll(".shot-card").forEach((c) => {
    c.onclick = async () => {
      const full = await safeCall(() => api().get_screenshot_full(c.dataset.path), "Failed to open screenshot");
      if (full) openLightbox(full);
    };
  });
}

function openCopyServerDialog(fromInstance, srv, allInstanceNames) {
  const root = document.getElementById("dialog-root");
  const others = allInstanceNames.filter((n) => n !== fromInstance);
  if (!others.length) {
    toast("No other instances available", true);
    return;
  }
  root.classList.remove("hidden");
  root.innerHTML = `
    <div class="modal-box" style="max-width:440px;">
      <div class="modal-header">
        <h2>Copy "${esc(srv.name)}"</h2>
        <button class="icon-circle-btn" id="cs-x">✕</button>
      </div>
      <div class="modal-body">
        <p class="setting-desc">Copy <strong>${esc(srv.ip)}</strong> into another instance's <code>servers.dat</code>:</p>
        <button class="option-card cs-pick" data-to="__ALL__">
          <div class="option-icon">✨</div>
          <div>
            <div style="font-weight:700;">All other instances (${others.length})</div>
            <div style="font-size:12px;color:var(--text-secondary);">Sync this server everywhere at once</div>
          </div>
        </button>
        ${others
          .map((n) => {
            const instObj = state.instances.find((i) => i.name === n) || { name: n, icon_seed: 0 };
            return `
          <button class="option-card cs-pick" data-to="${esc(n)}">
            ${renderAvatar(instObj)}
            <div>
              <div style="font-weight:700;">${esc(n)}</div>
              <div style="font-size:12px;color:var(--text-secondary);">${esc(instObj.loader || "")} ${esc(instObj.mc_version || "")}</div>
            </div>
          </button>`;
          })
          .join("")}
      </div>
    </div>
  `;
  root.onclick = (e) => {
    if (e.target === root) closeDialog();
  };
  document.getElementById("cs-x").onclick = closeDialog;
  root.querySelectorAll(".cs-pick").forEach((b) => {
    b.onclick = async () => {
      const toInst = b.dataset.to;
      closeDialog();
      const res = await safeCall(() => api().copy_server_to_instance(fromInstance, toInst, srv.ip, srv.name), "Copy failed");
      if (res && res.ok) {
        toast(toInst === "__ALL__" ? `Copied to ${res.copied_count} instance(s)` : `Copied to ${toInst}`);
        if (state.route.view === "servers") renderServers(document.getElementById("content-stage"), state.renderSeq);
      } else if (res) {
        toast(res.error || "Copy failed", true);
      }
    };
  });
}

async function renderServers(stage, seq) {
  const srvTab = state.serversPageTab || "saved";
  stage.innerHTML = `
    <div class="section-header">
      <h2>Servers</h2>
      <div class="pill-group" style="margin-bottom:0;">
        <button class="pill-tab solid ${srvTab === "saved" ? "active" : ""}" data-srvpage="saved">Saved Servers</button>
        <button class="pill-tab solid ${srvTab === "hosted" ? "active" : ""}" data-srvpage="hosted">Hosted Servers</button>
      </div>
    </div>
    <div id="srv-page-body"></div>
  `;
  stage.querySelectorAll("[data-srvpage]").forEach((b) => {
    b.onclick = () => {
      if (b.dataset.srvpage === "hosted" && !isServerCreationAllowed()) {
        showRestrictedServerNotice();
        return;
      }
      state.serversPageTab = b.dataset.srvpage;
      if (state.serversPageTab === "hosted") state.selectedHostedServer = null;
      renderServers(stage, state.renderSeq);
    };
  });

  const body = document.getElementById("srv-page-body");
  if (srvTab === "hosted") {
    await renderHostedServersHub(body, seq);
    return;
  }

  const data = (await safeCall(() => api().list_all_instance_servers(), "Failed to load servers")) || {
    instances: [],
    has_vanilla_servers: false,
    vanilla_servers_count: 0
  };
  if (seq !== state.renderSeq || !body.isConnected) return;
  const groups = data.instances || [];
  const allInstNames = groups.map((g) => g.instance);
  if (state.serversFilter !== "__ALL__" && !allInstNames.includes(state.serversFilter)) {
    state.serversFilter = "__ALL__";
  }
  const defaultTarget =
    state.serversFilter !== "__ALL__" ? state.serversFilter : allInstNames[0] || "__ALL__";
  const totalCount = groups.reduce((acc, g) => acc + g.servers.length, 0);

  body.innerHTML = `
    <div style="display:flex;align-items:center;justify-content:space-between;margin-bottom:10px;">
      <span style="font-size:13px;font-weight:700;color:var(--text-secondary);">${totalCount} saved server(s) across ${groups.length} instance(s)</span>
      ${
        data.has_vanilla_servers
          ? `<button id="sv-import-mc" class="btn btn-secondary btn-sm">Import .minecraft (${data.vanilla_servers_count})</button>`
          : ""
      }
    </div>
    <div class="card" style="margin-bottom:14px;">
      <div style="display:flex;gap:8px;flex-wrap:wrap;align-items:center;">
        <input id="sv-name" class="input" style="flex:1;min-width:130px;" placeholder="Server name (e.g. Survival)" />
        <input id="sv-ip" class="input" style="flex:1;min-width:160px;" placeholder="IP / Address" />
        <select id="sv-inst" class="select" style="width:190px;">
          <option value="__ALL__" ${defaultTarget === "__ALL__" ? "selected" : ""}>All instances (${allInstNames.length})</option>
          ${allInstNames.map((n) => `<option value="${esc(n)}" ${defaultTarget === n ? "selected" : ""}>${esc(n)}</option>`).join("")}
        </select>
        <button id="sv-add" class="btn btn-primary">+ Save Server</button>
      </div>
    </div>
    ${
      groups.length
        ? `<div class="pill-group" id="sv-filter-pills">
            <button class="pill-tab solid ${state.serversFilter === "__ALL__" ? "active" : ""}" data-sfilt="__ALL__">All (${totalCount})</button>
            ${groups.map((g) => `<button class="pill-tab solid ${state.serversFilter === g.instance ? "active" : ""}" data-sfilt="${esc(g.instance)}">${esc(g.instance)} (${g.servers.length})</button>`).join("")}
          </div>`
        : ""
    }
    <div id="sv-list"></div>
  `;

  if (data.has_vanilla_servers) {
    document.getElementById("sv-import-mc").onclick = () =>
      withBusyButton(document.getElementById("sv-import-mc"), async () => {
        const target = document.getElementById("sv-inst").value || "__ALL__";
        const res = await safeCall(() => api().import_vanilla_servers(target), "Import failed");
        if (res && res.ok) {
          toast(`Imported ${res.imported} server entry(s)`);
          renderServers(stage, state.renderSeq);
        } else if (res) {
          toast(res.error || "Import failed", true);
        }
      });
  }

  document.getElementById("sv-add").onclick = () =>
    withBusyButton(document.getElementById("sv-add"), async () => {
      const ip = document.getElementById("sv-ip").value.trim();
      const sname = document.getElementById("sv-name").value.trim();
      const target = document.getElementById("sv-inst").value;
      if (!ip) return toast("Enter a server IP", true);
      const res = await safeCall(() => api().add_instance_server(target, sname, ip), "Failed to save server");
      if (res && res.ok) {
        toast(target === "__ALL__" ? `Saved to all ${res.added_count} instances` : `Saved server to ${target}`);
        renderServers(stage, state.renderSeq);
      } else if (res) {
        toast(res.error || "Save failed", true);
      }
    });

  body.querySelectorAll("[data-sfilt]").forEach((b) => {
    b.onclick = () => {
      state.serversFilter = b.dataset.sfilt;
      renderServers(stage, state.renderSeq);
    };
  });

  const list = document.getElementById("sv-list");
  if (!groups.length) {
    list.innerHTML = `<div class="empty-state"><h3>No instances yet</h3>Create an instance first to save servers to it.</div>`;
    return;
  }

  const shownGroups =
    state.serversFilter === "__ALL__" ? groups : groups.filter((g) => g.instance === state.serversFilter);

  list.innerHTML = shownGroups
    .map((g) => {
      const avatarObj = { name: g.instance, icon: g.icon, icon_seed: g.icon_seed };
      const rowsHtml = g.servers.length
        ? g.servers
            .map(
              (srv) => `
          <div class="content-row server-card">
            <div style="display:flex;align-items:center;gap:11px;min-width:0;flex:1;">
              <div class="server-icon-box">
                ${srv.icon ? `<img src="${srv.icon}" alt="" />` : `<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><rect x="2" y="3" width="20" height="8" rx="2"></rect><rect x="2" y="13" width="20" height="8" rx="2"></rect><line x1="6" y1="7" x2="6.01" y2="7"></line><line x1="6" y1="17" x2="6.01" y2="17"></line></svg>`}
              </div>
              <div class="content-info">
                <div class="content-name">${esc(srv.name)}</div>
                <div class="content-sub">${esc(srv.ip)}</div>
              </div>
            </div>
            <div class="content-actions">
              <button class="btn btn-primary btn-sm sv-join" data-inst="${esc(g.instance)}" data-ip="${esc(srv.ip)}" data-name="${esc(srv.name)}">▶ Join</button>
              <button class="btn btn-secondary btn-sm sv-copy" data-ip="${esc(srv.ip)}">Copy IP</button>
              ${allInstNames.length > 1 ? `<button class="btn btn-secondary btn-sm sv-copyto" data-inst="${esc(g.instance)}" data-idx="${srv.index}">Copy to...</button>` : ""}
              <button class="btn btn-danger btn-sm sv-del" data-inst="${esc(g.instance)}" data-ip="${esc(srv.ip)}" data-idx="${srv.index}">Remove</button>
            </div>
          </div>`
            )
            .join("")
        : `<div class="settings-box" style="color:var(--text-muted);font-size:12.5px;">No servers saved in <strong>${esc(g.instance)}</strong> yet.</div>`;

      return `
        <div class="server-group">
          <div class="server-group-head">
            <div class="server-group-title">
              <div style="transform:scale(0.68);margin:-8px;">${renderAvatar(avatarObj)}</div>
              <div>
                <div style="font-weight:600;font-size:14.5px;">${esc(g.instance)}</div>
                <div style="font-size:11.5px;color:var(--text-secondary);">${esc(g.loader)} ${esc(g.mc_version)} · ${g.servers.length} server(s)</div>
              </div>
            </div>
          </div>
          ${rowsHtml}
        </div>`;
    })
    .join("");

  list.querySelectorAll(".sv-join").forEach((b) => {
    b.onclick = () =>
      withBusyButton(b, async () => {
        const res = await safeCall(
          () => launchChecked(b.dataset.inst, state.settings.username, b.dataset.ip, b.dataset.name),
          "Launch failed"
        );
        if (res && res.ok) {
          toast(`Joining ${b.dataset.name} on ${b.dataset.inst}...`);
          await refreshInstancesOnly();
        } else if (res) {
          toast(res.error || "Launch failed", true);
        }
      });
  });
  list.querySelectorAll(".sv-copy").forEach((b) => {
    b.onclick = async () => {
      const ok = await copyText(b.dataset.ip);
      toast(ok ? `Copied ${b.dataset.ip}` : "Copy failed", !ok);
    };
  });
  list.querySelectorAll(".sv-copyto").forEach((b) => {
    b.onclick = () => {
      const grp = groups.find((x) => x.instance === b.dataset.inst);
      const srv = grp && grp.servers.find((s) => String(s.index) === b.dataset.idx);
      if (srv) openCopyServerDialog(b.dataset.inst, srv, allInstNames);
    };
  });
  list.querySelectorAll(".sv-del").forEach((b) => {
    b.onclick = async () => {
      const ok = await confirmModal({
        title: "Remove server",
        message: `Remove "${b.dataset.ip}" from "${b.dataset.inst}"?`,
        confirmLabel: "Remove"
      });
      if (!ok) return;
      const res = await safeCall(
        () => api().delete_instance_server(b.dataset.inst, b.dataset.ip, Number(b.dataset.idx)),
        "Delete failed"
      );
      if (res && res.ok) renderServers(stage, state.renderSeq);
    };
  });
}

async function renderHostServersPage(stage, seq) {
  stage.innerHTML = `
    <div class="section-header">
      <h2>Create &amp; Host Servers</h2>
      <div style="display:flex;gap:8px;align-items:center;">
        <button id="hs-go-saved" class="btn btn-secondary btn-sm">Saved Servers</button>
      </div>
    </div>
    <div id="host-srv-body"></div>
  `;
  document.getElementById("hs-go-saved").onclick = () => navigate({ view: "servers" });
  await renderHostedServersHub(document.getElementById("host-srv-body"), seq);
}

async function renderModpacksPage(stage, seq) {
  const tab = state.modpackTab || "export";
  stage.innerHTML = `
    <div class="section-header">
      <h2>Modpacks (Export &amp; Import)</h2>
      <div class="pill-group" style="margin-bottom:0;">
        <button class="pill-tab solid ${tab === "export" ? "active" : ""}" data-mptab="export">Share / Export</button>
        <button class="pill-tab solid ${tab === "import" ? "active" : ""}" data-mptab="import">Import (code or file)</button>
      </div>
    </div>
    <div id="mp-page-body"></div>
  `;
  stage.querySelectorAll("[data-mptab]").forEach((b) => {
    b.onclick = () => {
      state.modpackTab = b.dataset.mptab;
      renderModpacksPage(stage, state.renderSeq);
    };
  });

  const body = document.getElementById("mp-page-body");
  if (tab === "export") {
    if (!state.instances.length) {
      body.innerHTML = `<div class="empty-state"><h3>No instances to export</h3>Create or import an instance first, then package it into a shareable modpack .zip.</div>`;
      return;
    }
    let selectedInst = state.instances[0].name;
    if (!state.exportFormat) state.exportFormat = "mrpack";
    const outPathFor = (p) => {
      const base = String(p || "").replace(/(_modpack)?\.(zip|mrpack)$/i, "");
      return state.exportFormat === "mrpack" ? `${base}.mrpack` : `${base}_modpack.zip`;
    };
    let incState = {
      mods: true,
      include_disabled_mods: false,
      config: true,
      shaderpacks: true,
      resourcepacks: true,
      datapacks: true,
      servers: true,
      options: true,
      worlds: false
    };

    const loadAndRenderExport = async () => {
      const summary = await safeCall(() => api().get_instance_export_summary(selectedInst), "Failed to inspect instance");
      if (seq !== state.renderSeq || !body.isConnected) return;
      if (!summary || !summary.ok) {
        body.innerHTML = `<div class="empty-state"><h3>Cannot load instance</h3>${esc((summary && summary.error) || "Unknown error")}</div>`;
        return;
      }
      const c = summary.counts || {};
      const checkItems = [
        { key: "mods", label: "Mods", count: `${c.mods || 0} .jar`, available: (c.mods || 0) > 0 },
        { key: "include_disabled_mods", label: "Include disabled mods", count: `${c.disabled_mods || 0} .disabled`, available: (c.disabled_mods || 0) > 0 },
        { key: "config", label: "Configs", count: `${c.configs || 0} file(s)`, available: (c.configs || 0) > 0 },
        { key: "shaderpacks", label: "Shaderpacks", count: `${c.shaderpacks || 0} pack(s)`, available: (c.shaderpacks || 0) > 0 },
        { key: "resourcepacks", label: "Resource Packs", count: `${c.resourcepacks || 0} pack(s)`, available: (c.resourcepacks || 0) > 0 },
        { key: "datapacks", label: "Datapacks", count: `${c.datapacks || 0} pack(s)`, available: (c.datapacks || 0) > 0 },
        { key: "servers", label: "Saved Servers", count: summary.has_servers ? "servers.dat" : "None", available: summary.has_servers },
        { key: "options", label: "Game Options", count: summary.has_options ? "options.txt" : "None", available: summary.has_options },
        { key: "worlds", label: "Singleplayer Worlds", count: `${c.worlds || 0} world(s)`, available: (c.worlds || 0) > 0 }
      ];

      const isLight = state.exportFormat === "mrpack";
      body.innerHTML = `
        <div class="setting-block share-inst-row">
          <h4>Instance to share</h4>
          <select id="mp-ex-inst" class="select">
            ${state.instances.map((i) => `<option value="${esc(i.name)}" ${i.name === selectedInst ? "selected" : ""}>${esc(i.name)} (${esc(LOADER_LABELS[i.loader] || i.loader)} ${esc(i.mc_version)})</option>`).join("")}
          </select>
        </div>
        <div class="card share-card">
          <div class="share-card-text">
            <h3>Share with a pack code</h3>
            <p class="setting-desc">Copies a short text with the mod list. Paste it in Discord or WhatsApp; your friends paste it in <b>Import</b> and get the same mods. Only mods from Modrinth go in the code, configs don't.</p>
          </div>
          <button id="mp-code-go" class="btn btn-primary">Copy pack code</button>
          <div id="mp-code-result" class="share-result"></div>
        </div>
        <div class="card" id="mp-sync-card"></div>

        <div class="card">
          <div style="margin-bottom:14px;">
            <h3 style="margin-bottom:4px;">Export as a file</h3>
            <p class="setting-desc" style="margin:0;">For packs with configs or mods that aren't on Modrinth. Send the file and your friends open it from <b>Import</b>.</p>
          </div>

          <div class="format-pick">
            <button type="button" class="format-card ${isLight ? "active" : ""}" data-fmt="mrpack">
              <div class="format-title">Light pack (.mrpack) <span class="tag">Recommended</span></div>
              <div class="format-sub">Tiny file. Mods download from Modrinth when imported. Mods not on Modrinth and configs go inside. Also opens in Prism and the Modrinth App.</div>
            </button>
            <button type="button" class="format-card ${!isLight ? "active" : ""}" data-fmt="zip">
              <div class="format-title">Full pack (.zip)</div>
              <div class="format-sub">Everything inside the file. Big, but works without Modrinth.</div>
            </button>
          </div>

          <div class="mp-grid">
            <div class="setting-block">
              <h4>Modpack Name</h4>
              <input id="mp-ex-name" class="input" value="${esc(selectedInst)}" />
            </div>
            <div class="setting-block">
              <h4>Pack Version</h4>
              <input id="mp-ex-ver" class="input" value="1.0.0" placeholder="1.0.0" />
            </div>
            <div class="setting-block">
              <h4>Author</h4>
              <input id="mp-ex-author" class="input" value="${esc(state.settings.username || "")}" placeholder="Author name" />
            </div>
          </div>

          <div class="setting-block">
            <h4>Description (optional)</h4>
            <input id="mp-ex-desc" class="input" placeholder="Short summary of what this modpack includes..." />
          </div>

          <div class="setting-block">
            <h4>Content to Include</h4>
            <div class="mp-check-grid">
              ${checkItems
                .map(
                  (ci) => `
                <button type="button" class="mp-check-card ${incState[ci.key] ? "active" : ""}" data-mpk="${ci.key}">
                  <div>
                    <div class="mp-check-title">${esc(ci.label)}</div>
                    <div class="mp-check-sub">${esc(ci.count)}</div>
                  </div>
                  <span style="font-weight:600;color:${incState[ci.key] ? "var(--accent)" : "var(--text-muted)"};">${incState[ci.key] ? "✓" : "○"}</span>
                </button>`
                )
                .join("")}
            </div>
          </div>

          <div class="setting-block">
            <h4>Save to</h4>
            <div style="display:flex;gap:8px;">
              <input id="mp-ex-out" class="input" value="${esc(outPathFor(summary.default_output_path || ""))}" style="flex:1;" />
              <button id="mp-ex-browse" class="btn btn-secondary btn-sm">Save As...</button>
            </div>
          </div>

          <div style="display:flex;justify-content:flex-end;gap:10px;margin-top:8px;">
            <button id="mp-ex-go" class="btn btn-primary">${isLight ? "Export light pack" : "Export full pack"}</button>
          </div>
          ${
            state.modpackExportResult
              ? `<div class="settings-box" style="margin-top:14px;display:flex;align-items:center;justify-content:space-between;gap:10px;flex-wrap:wrap;">
                  <div style="min-width:0;">
                    <div style="font-weight:700;font-size:13px;">Last Export Destination</div>
                    <div style="font-size:12px;color:var(--text-secondary);word-break:break-all;">${esc(state.modpackExportResult)}</div>
                  </div>
                  <button id="mp-ex-open-dir" class="btn btn-secondary btn-sm">Open in Explorer</button>
                </div>`
              : ""
          }
        </div>
      `;

      document.getElementById("mp-ex-inst").onchange = (e) => {
        selectedInst = e.target.value;
        loadAndRenderExport();
      };
      renderPackSyncCard(document.getElementById("mp-sync-card"), selectedInst);
      body.querySelectorAll("[data-fmt]").forEach((btn) => {
        btn.onclick = () => {
          state.exportFormat = btn.dataset.fmt;
          const outEl = document.getElementById("mp-ex-out");
          const kept = outEl ? outEl.value : "";
          loadAndRenderExport().then(() => {
            const el = document.getElementById("mp-ex-out");
            if (el && kept) el.value = outPathFor(kept);
          });
        };
      });
      document.getElementById("mp-code-go").onclick = () =>
        withBusyButton(document.getElementById("mp-code-go"), async () => {
          const box = document.getElementById("mp-code-result");
          box.innerHTML = `<span class="setting-desc">Looking up mods on Modrinth...</span>`;
          const res = await safeCall(() => api().create_share_code(selectedInst), "Could not make the code");
          if (!res || !res.ok) {
            box.innerHTML = `<span class="share-bad">${esc((res && res.error) || "Could not make the code")}</span>`;
            return;
          }
          await copyTextToClipboard(res.code);
          const inc = res.included || {};
          const parts = [["mods", "mods"], ["resourcepacks", "resource packs"], ["shaderpacks", "shaders"]]
            .filter(([k]) => inc[k]).map(([k, l]) => `${inc[k]} ${l}`);
          const missing = res.not_included || [];
          box.innerHTML = `
            <div class="share-ok">Copied! ${esc(parts.join(", ") || "Nothing")} in the code (${res.length} characters).</div>
            ${res.length > 2000 ? `<div class="share-warn">It's longer than a normal Discord message (2000). Send it in WhatsApp, or export a light pack file instead.</div>` : ""}
            ${missing.length ? `<div class="share-warn">${missing.length} file(s) are not on Modrinth and are NOT in the code: ${esc(missing.slice(0, 6).map((m) => m.split("/").pop()).join(", "))}${missing.length > 6 ? "..." : ""}. Export a light pack file to include them.</div>` : ""}
            ${res.disabled_skipped ? `<div class="setting-desc">${res.disabled_skipped} disabled file(s) were left out.</div>` : ""}
            <textarea class="input share-code-box" readonly rows="2">${esc(res.code)}</textarea>`;
          toast("Pack code copied");
        });
      body.querySelectorAll("[data-mpk]").forEach((btn) => {
        btn.onclick = () => {
          const k = btn.dataset.mpk;
          incState[k] = !incState[k];
          btn.classList.toggle("active", incState[k]);
          const mark = btn.lastElementChild;
          mark.textContent = incState[k] ? "✓" : "○";
          mark.style.color = incState[k] ? "var(--accent)" : "var(--text-muted)";
        };
      });
      document.getElementById("mp-ex-browse").onclick = async () => {
        const pn = outPathFor(document.getElementById("mp-ex-name").value.trim() || selectedInst);
        const ft = state.exportFormat === "mrpack" ? ["Light pack (*.mrpack)", "All files (*.*)"] : ["Modpack Archive (*.zip)", "All files (*.*)"];
        const p = await safeCall(() => api().pick_save_file(pn, ft), "Dialog failed");
        if (p) document.getElementById("mp-ex-out").value = p;
      };
      document.getElementById("mp-ex-go").onclick = () =>
        withBusyButton(document.getElementById("mp-ex-go"), async () => {
          const packName = document.getElementById("mp-ex-name").value.trim() || selectedInst;
          const outPath = document.getElementById("mp-ex-out").value.trim();
          const res = await safeCall(
            () =>
              api().export_modpack_zip({
                instance_name: selectedInst,
                pack_name: packName,
                version: document.getElementById("mp-ex-ver").value.trim() || "1.0.0",
                author: document.getElementById("mp-ex-author").value.trim(),
                description: document.getElementById("mp-ex-desc").value.trim(),
                output_path: outPath,
                format: state.exportFormat,
                include: incState
              }),
            "Export failed"
          );
          if (res && res.ok) {
            state.modpackExportResult = res.path;
            toast(`Exporting modpack "${packName}"...`);
            pollLoop();
            loadAndRenderExport();
          } else if (res) {
            toast(res.error || "Export failed", true);
          }
        });
      const openDirBtn = document.getElementById("mp-ex-open-dir");
      if (openDirBtn) {
        openDirBtn.onclick = () => safeCall(() => api().open_in_explorer(state.modpackExportResult), "Cannot open file");
      }
    };

    await loadAndRenderExport();
  } else {
    let mpVerSearch = "";
    let mpShowSnaps = false;
    let mpOverrideMeta = false;

    const getImportVersList = () => {
      const base = mpShowSnaps && state.mcAllVersions.length
        ? state.mcAllVersions.map((x) => x.id)
        : (state.mcVersions.length ? state.mcVersions : FALLBACK_MC_VERSIONS);
      const q = mpVerSearch.trim().toLowerCase();
      return q ? base.filter((v) => v.toLowerCase().includes(q)) : base;
    };

    const inspectPath = async (archivePath) => {
      const clean = String(archivePath || "").trim().replace(/^["']+|["']+$/g, "");
      if (!clean) return;
      const res = await safeCall(() => api().inspect_modpack_archive(clean), "Inspect failed");
      if (seq !== state.renderSeq || !body.isConnected) return;
      if (res && res.ok) {
        state.modpackImportPreview = res;
        mpOverrideMeta = false;
        renderImportView();
      } else if (res) {
        toast(res.error || "Invalid modpack archive", true);
      }
    };

    const renderImportView = () => {
      const prev = state.modpackImportPreview;
      const fmtMap = {
        daniels: "Daniel's Modpack",
        mrpack: "Modrinth .mrpack",
        curseforge: "CurseForge .zip",
        multimc: "Prism / MultiMC",
        folder: "Local Folder",
        url: "Remote URL",
        generic: "Generic .zip"
      };
      const fmtBadge = prev ? (prev.source_kind === "share_code" ? "Pack code" : (fmtMap[prev.format] || "Modpack Archive")) : "";
      const versList = getImportVersList();
      const rawPrevVer = prev && prev.mc_version ? prev.mc_version : "";
      const selVer = rawPrevVer || versList[0] || "1.20.1";
      const verOptions = versList.includes(selVer) ? versList : [selVer, ...versList];
      const selLoader = (prev && prev.loader) || "forge";
      const c = (prev && prev.counts) || {};
      const lockInputs = prev && prev.format === "mrpack" && !mpOverrideMeta && !prev.needs_version_input;

      body.innerHTML = `
        <div class="card">
          <div style="margin-bottom:14px;">
            <h3 style="margin-bottom:4px;">Import a modpack</h3>
            <p class="setting-desc" style="margin:0;">Paste a <b>pack code</b> a friend sent you, or pick a file: <code>.mrpack</code>, Daniel's Launcher or CurseForge <code>.zip</code>, Prism/MultiMC packs, a folder, or a Google Drive / download link.</p>
          </div>

          <div style="display:flex;gap:8px;align-items:center;flex-wrap:wrap;margin-bottom:12px;">
            <button id="mp-im-pick" class="btn btn-primary">Select .zip / .mrpack</button>
            <button id="mp-im-pick-dir" class="btn btn-secondary">Pick Folder</button>
            <input id="mp-im-path" class="input" style="flex:1;min-width:220px;" value="${esc(prev && prev.source_kind !== "share_code" ? prev.path : "")}" placeholder="Paste a pack code, a link, or a file path..." />
            <button id="mp-im-inspect" class="btn btn-secondary">Inspect</button>
          </div>

          ${
            prev
              ? `<div class="mp-preview-card">
                  <div style="display:flex;align-items:flex-start;gap:14px;flex-wrap:wrap;margin-bottom:14px;">
                    ${
                      prev.icon
                        ? `<img src="${prev.icon}" style="width:60px;height:60px;border-radius:12px;object-fit:cover;" />`
                        : `<div class="inst-avatar" style="width:60px;height:60px;background:${AVATAR_GRADIENTS[0]};">${esc((prev.name || "M")[0].toUpperCase())}</div>`
                    }
                    <div style="flex:1;min-width:200px;">
                      <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;">
                        <h3 style="margin:0;">${esc(prev.name)}</h3>
                        <span class="tag">${esc(fmtBadge)}</span>
                        <span class="badge">v${esc(prev.version || "1.0.0")}</span>
                        ${prev.size_bytes ? `<span style="font-size:12px;color:var(--text-muted);">${fmtBytes(prev.size_bytes)}</span>` : ""}
                      </div>
                      ${prev.author ? `<div style="font-size:12px;color:var(--text-secondary);margin-top:2px;">By ${esc(prev.author)}</div>` : ""}
                      ${prev.description ? `<div style="font-size:12.5px;color:var(--text-secondary);margin-top:6px;">${esc(prev.description)}</div>` : ""}
                      <div style="display:flex;gap:6px;flex-wrap:wrap;margin-top:10px;">
                        <span class="tag">${c.mods || 0} Mod(s)</span>
                        ${c.shaderpacks ? `<span class="tag">${c.shaderpacks} Shader(s)</span>` : ""}
                        ${c.resourcepacks ? `<span class="tag">${c.resourcepacks} Resource Pack(s)</span>` : ""}
                        ${c.datapacks ? `<span class="tag">${c.datapacks} Datapack(s)</span>` : ""}
                        ${c.configs ? `<span class="tag">${c.configs} Config(s)</span>` : ""}
                        ${c.worlds ? `<span class="tag">${c.worlds} World(s)</span>` : ""}
                        ${prev.has_servers ? `<span class="tag">Saved Servers</span>` : ""}
                        ${prev.has_options ? `<span class="tag">Options</span>` : ""}
                      </div>
                    </div>
                  </div>

                  <div class="mp-grid">
                    <div class="setting-block">
                      <h4>New Instance Name</h4>
                      <input id="mp-im-name" class="input" value="${esc(prev.suggested_instance_name || prev.name)}" />
                    </div>
                    <div class="setting-block">
                      <h4>Loader</h4>
                      <select id="mp-im-loader" class="select" ${lockInputs ? "disabled" : ""}>
                        ${prev.format === "url" ? `<option value="" selected>Auto-detect from URL</option>` : ""}
                        ${["fabric", "forge", "neoforge", "quilt", "vanilla"]
                          .map((l) => `<option value="${l}" ${selLoader === l && prev.format !== "url" ? "selected" : ""}>${l[0].toUpperCase() + l.slice(1)}</option>`)
                          .join("")}
                      </select>
                    </div>
                    <div class="setting-block">
                      <h4>Minecraft Version ${prev.needs_version_input ? `<span style="color:var(--warning);font-size:11px;">(Auto-check)</span>` : ""}</h4>
                      <select id="mp-im-ver" class="select" ${lockInputs ? "disabled" : ""}>
                        ${prev.format === "url" ? `<option value="" selected>Auto-detect from archive</option>` : ""}
                        ${verOptions.map((v) => `<option value="${esc(v)}" ${prev.format !== "url" && v === selVer ? "selected" : ""}>${esc(v)}</option>`).join("")}
                      </select>
                    </div>
                  </div>

                  <div style="display:flex;gap:10px;align-items:center;flex-wrap:wrap;margin-top:6px;">
                    <input id="mp-im-ver-search" class="input" style="width:180px;height:30px;font-size:12px;" value="${esc(mpVerSearch)}" placeholder="Filter MC versions..." ${lockInputs ? "disabled" : ""} />
                    <label style="display:flex;align-items:center;gap:5px;font-size:12px;color:var(--text-secondary);cursor:pointer;">
                      <input type="checkbox" id="mp-im-snaps" ${mpShowSnaps ? "checked" : ""} ${lockInputs ? "disabled" : ""} /> Show snapshots &amp; old versions
                    </label>
                    ${
                      prev.format === "mrpack"
                        ? `<label style="display:flex;align-items:center;gap:5px;font-size:12px;color:var(--text-secondary);cursor:pointer;">
                             <input type="checkbox" id="mp-im-ov" ${mpOverrideMeta ? "checked" : ""} /> Override detected loader/version
                           </label>`
                        : ""
                    }
                  </div>

                  <div style="display:flex;justify-content:flex-end;gap:10px;margin-top:12px;">
                    <button id="mp-im-clear" class="btn btn-secondary">Clear</button>
                    <button id="mp-im-go" class="btn btn-primary">⬇ Install as New Version</button>
                  </div>
                </div>`
              : `<div class="settings-box" style="text-align:center;padding:28px;color:var(--text-muted);font-size:13px;">Pick any modpack <code>.zip</code>, <code>.mrpack</code>, folder, or URL above to inspect its contents and install it with full failsafes.</div>`
          }
        </div>
      `;

      document.getElementById("mp-im-pick").onclick = async () => {
        const picked = await safeCall(
          () => api().pick_file("Select Modpack Archive", ["Modpacks (*.zip;*.mrpack)", "All files (*.*)"]),
          "File picker failed"
        );
        if (picked) await inspectPath(picked);
      };
      document.getElementById("mp-im-pick-dir").onclick = async () => {
        const picked = await safeCall(() => api().pick_folder("Select Modpack Folder"), "Folder picker failed");
        if (picked) await inspectPath(picked);
      };
      const pathEl = document.getElementById("mp-im-path");
      document.getElementById("mp-im-inspect").onclick = () => inspectPath(pathEl.value);
      pathEl.onkeydown = (e) => {
        if (e.key === "Enter") {
          e.preventDefault();
          inspectPath(pathEl.value);
        }
      };
      pathEl.onpaste = () =>
        setTimeout(() => {
          if (/DLPACK-/.test(pathEl.value)) inspectPath(pathEl.value);
        }, 0);

      if (prev) {
        const vsEl = document.getElementById("mp-im-ver-search");
        if (vsEl) {
          vsEl.oninput = (e) => {
            mpVerSearch = e.target.value;
            const selEl = document.getElementById("mp-im-ver");
            if (selEl) {
              const filtered = getImportVersList();
              selEl.innerHTML = (prev.format === "url" ? `<option value="">Auto-detect from archive</option>` : "") + filtered.map((v) => `<option value="${esc(v)}">${esc(v)}</option>`).join("");
            }
          };
        }
        const snapsEl = document.getElementById("mp-im-snaps");
        if (snapsEl) {
          snapsEl.onchange = async (e) => {
            mpShowSnaps = !!e.target.checked;
            await ensureMcVersionsLoaded();
            renderImportView();
          };
        }
        const ovEl = document.getElementById("mp-im-ov");
        if (ovEl) {
          ovEl.onchange = (e) => {
            mpOverrideMeta = !!e.target.checked;
            renderImportView();
          };
        }
        document.getElementById("mp-im-clear").onclick = () => {
          state.modpackImportPreview = null;
          renderImportView();
        };
        document.getElementById("mp-im-go").onclick = () =>
          withBusyButton(document.getElementById("mp-im-go"), async () => {
            const instName = document.getElementById("mp-im-name").value.trim();
            if (!instName) return toast("Enter an instance name", true);
            const chosenVer = document.getElementById("mp-im-ver").value;
            const chosenLdr = document.getElementById("mp-im-loader").value;
            let lvToUse = prev.loader_version || "";
            if ((chosenVer && chosenVer !== (prev.mc_version || "")) || (chosenLdr && chosenLdr !== (prev.loader || ""))) {
              lvToUse = "";
            }
            const res = await safeCall(
              () =>
                api().import_modpack_archive({
                  archive_path: prev.path,
                  instance_name: instName,
                  mc_version: lockInputs ? "" : chosenVer,
                  loader: lockInputs ? "" : chosenLdr,
                  loader_version: lvToUse
                }),
              "Import failed"
            );
            if (res && res.ok) {
              toast(`Installing "${res.name}" from modpack...`);
              state.modpackImportPreview = null;
              pollLoop();
              renderImportView();
            } else if (res) {
              toast(res.error || "Import failed", true);
            }
          });
      }
    };

    renderImportView();
    if (!state.mcVersions.length) {
      ensureMcVersionsLoaded().then(() => {
        if (seq === state.renderSeq && body.isConnected) renderImportView();
      });
    }
  }
}

function renderRightSidebar() {
  const sb = document.getElementById("right-sidebar");
  if (state.route.view === "discover") {
    const d = state.discover;
    const targetInst = d.targetInstance ? state.instances.find((i) => i.name === d.targetInstance) : null;
    const catPool = state.discoverShowSnapshots && state.mcAllVersions.length
      ? state.mcAllVersions.map((x) => x.id)
      : (state.mcVersions.length ? state.mcVersions : ["1.21.4", "1.21.1", "1.20.4", "1.20.1", "1.19.2", "1.18.2", "1.16.5", "1.12.2"]);
    const baseVers = Array.from(new Set([...(targetInst && targetInst.mc_version ? [targetInst.mc_version] : []), ...(d.gameVersions || []), ...catPool]));
    const vq = (state.discoverMcVerSearch || "").trim().toLowerCase();
    const vers = vq ? baseVers.filter((v) => v.toLowerCase().includes(vq)).slice(0, 60) : baseVers.slice(0, state.discoverShowSnapshots ? 40 : 18);
    const ldrs = ["fabric", "forge", "neoforge", "quilt"];
    const cats = getDiscoverCategoryOptions(d.type);

    sb.innerHTML = `
      ${d.type !== "modpack" ? `<div class="sidebar-card" id="disc-installed-card"></div>` : ""}
      <div class="sidebar-card">
        <div class="setting-row-between" style="border:none;padding:0;margin:0;">
          <span style="font-weight:700;font-size:13px;">Hide already installed</span>
          <button id="f-hide-inst" class="toggle ${d.hideInstalled ? "on" : ""}"></button>
        </div>
      </div>
      <div class="sidebar-card">
        <div class="filter-group">
          <div class="sidebar-title" style="display:flex;justify-content:space-between;align-items:center;">
            <span>Game version</span>
            <label style="font-size:11px;font-weight:500;cursor:pointer;display:flex;align-items:center;gap:4px;"><input type="checkbox" id="f-gv-snaps" ${state.discoverShowSnapshots ? "checked" : ""} />All</label>
          </div>
          <input id="f-gv-search" class="input" value="${esc(state.discoverMcVerSearch || "")}" placeholder="Search version..." style="height:28px;font-size:12px;margin-bottom:6px;" />
          <div id="f-gv-list" style="max-height:190px;overflow-y:auto;">
            ${vers.map((v) => `<div class="filter-check ${d.gameVersions.includes(v) ? "active" : ""}" data-gv="${esc(v)}"><span class="fc-box"></span>${esc(v)}</div>`).join("")}
          </div>
        </div>
        ${
          d.type === "mod" || d.type === "modpack"
            ? `<div class="filter-group">
          <div class="sidebar-title">Loader</div>
          ${ldrs.map((l) => `<div class="filter-check ${d.loaders.includes(l) ? "active" : ""}" data-ld="${l}"><span class="fc-box"></span>${l}</div>`).join("")}
        </div>`
            : ""
        }
        <div>
          <div class="sidebar-title">Category</div>
          ${cats.map((c) => `<div class="filter-check ${d.categories.includes(c) ? "active" : ""}" data-cat="${c}"><span class="fc-box"></span>${c.replace("-", " ")}</div>`).join("")}
        </div>
      </div>
    `;
    if (d.type !== "modpack") {
      renderDiscoverInstalledSideCard();
    }
    const gvSearch = document.getElementById("f-gv-search");
    if (gvSearch) {
      gvSearch.oninput = (e) => {
        state.discoverMcVerSearch = e.target.value;
        const nq = state.discoverMcVerSearch.trim().toLowerCase();
        const filtered = nq ? baseVers.filter((v) => v.toLowerCase().includes(nq)).slice(0, 60) : baseVers.slice(0, state.discoverShowSnapshots ? 40 : 18);
        const listEl = document.getElementById("f-gv-list");
        if (listEl) {
          listEl.innerHTML = filtered.map((v) => `<div class="filter-check ${d.gameVersions.includes(v) ? "active" : ""}" data-gv="${esc(v)}"><span class="fc-box"></span>${esc(v)}</div>`).join("");
          listEl.querySelectorAll("[data-gv]").forEach((el) => {
            el.onclick = () => {
              const v = el.dataset.gv;
              d.gameVersions = d.gameVersions.includes(v) ? d.gameVersions.filter((x) => x !== v) : [...d.gameVersions, v];
              d.page = 1;
              syncDiscoverFilterUI();
              renderRightSidebar();
              runDiscoverSearch();
            };
          });
        }
      };
    }
    const gvSnaps = document.getElementById("f-gv-snaps");
    if (gvSnaps) {
      gvSnaps.onchange = async (e) => {
        state.discoverShowSnapshots = !!e.target.checked;
        await ensureMcVersionsLoaded();
        renderRightSidebar();
      };
    }
    document.getElementById("f-hide-inst").onclick = () => {
      d.hideInstalled = !d.hideInstalled;
      renderRightSidebar();
      renderDiscoverResults();
    };
    sb.querySelectorAll("[data-gv]").forEach((el) => {
      el.onclick = () => {
        const v = el.dataset.gv;
        d.gameVersions = d.gameVersions.includes(v) ? d.gameVersions.filter((x) => x !== v) : [...d.gameVersions, v];
        d.page = 1;
        syncDiscoverFilterUI();
        renderRightSidebar();
        runDiscoverSearch();
      };
    });
    sb.querySelectorAll("[data-ld]").forEach((el) => {
      el.onclick = () => {
        const l = el.dataset.ld;
        d.loaders = d.loaders.includes(l) ? d.loaders.filter((x) => x !== l) : [...d.loaders, l];
        d.page = 1;
        syncDiscoverFilterUI();
        renderRightSidebar();
        runDiscoverSearch();
      };
    });
    sb.querySelectorAll("[data-cat]").forEach((el) => {
      el.onclick = () => {
        const c = el.dataset.cat;
        d.categories = d.categories.includes(c) ? d.categories.filter((x) => x !== c) : [...d.categories, c];
        d.page = 1;
        syncDiscoverFilterUI();
        renderRightSidebar();
        runDiscoverSearch();
      };
    });
    return;
  }

  const hasInst = state.instances.length > 0;
  const hasUser = Boolean(state.settings.username && state.settings.username !== "Player");
  const glassOn = Boolean(state.settings.liquid_glass);
  const hasAppearance = Boolean(
    glassOn || state.settings.tried_appearance || (state.settings.theme && state.settings.theme !== "modrinth-dark")
  );
  const allDone = hasInst && hasUser && hasAppearance;
  if (allDone && !state.settings.getting_started_done) {
    state.settings.getting_started_done = true;
    api().save_settings({ getting_started_done: true }).catch(() => {});
  }
  const showGettingStarted = !allDone && !state.settings.getting_started_done;
  const collapsed = Boolean(state.settings.getting_started_collapsed);

  sb.innerHTML = `
    <div class="sidebar-card" id="running-sidebar-card"></div>
    ${
      showGettingStarted
        ? `<div class="sidebar-card">
      <div class="sidebar-title" id="gs-toggle">
        <span>Getting started</span>
        <span>${collapsed ? "▾" : "▴"}</span>
      </div>
      <div id="gs-body" class="${collapsed ? "hidden" : ""}">
        <button class="checklist-item ${hasInst ? "done" : ""}" id="gs-inst">
          <span class="check-circle">${hasInst ? "✓" : ""}</span>
          <span>Create first instance</span>
        </button>
        <button class="checklist-item ${hasUser ? "done" : ""}" id="gs-user">
          <span class="check-circle">${hasUser ? "✓" : ""}</span>
          <span>Set Minecraft username</span>
        </button>
        <button class="checklist-item ${hasAppearance ? "done" : ""}" id="gs-theme">
          <span class="check-circle">${hasAppearance ? "✓" : ""}</span>
          <span>Try Liquid Glass & Themes</span>
        </button>
      </div>
    </div>`
        : ""
    }

    <div class="sidebar-card">
      <div class="sidebar-title" style="cursor:default;">Theme</div>
      <div class="theme-dots-mini" style="margin-bottom:10px;">
        ${THEMES.map((t) => `<button class="mini-dot-btn ${state.settings.theme === t.id ? "active" : ""}" data-qtheme="${t.id}" title="${t.name}" style="background:${t.bg};box-shadow:inset 0 0 0 4px ${t.card};"></button>`).join("")}
      </div>
      <div class="setting-row-between" style="border:none;padding:0;margin:0;">
        <span style="font-size:12.5px;font-weight:600;">Liquid Glass</span>
        <button id="q-glass" class="toggle ${glassOn ? "on" : ""}"></button>
      </div>
    </div>
  `;

  if (showGettingStarted) {
    document.getElementById("gs-toggle").onclick = async () => {
      const res = await safeCall(() => api().save_settings({ getting_started_collapsed: !collapsed }), "Save failed");
      if (res) {
        state.settings = res;
        renderRightSidebar();
      }
    };
    document.getElementById("gs-inst").onclick = () => openCreateModal("step1");
    document.getElementById("gs-user").onclick = () => openAppSettingsModal("profile");
    document.getElementById("gs-theme").onclick = () => openAppSettingsModal("appearance");
  }

  sb.querySelectorAll("[data-qtheme]").forEach((b) => {
    b.onclick = async () => {
      const res = await safeCall(
        () => api().save_settings({ theme: b.dataset.qtheme, accent: "", tried_appearance: true }),
        "Theme change failed"
      );
      if (res) {
        state.settings = res;
        applyAppearance(state.settings);
        renderRightSidebar();
      }
    };
  });
  document.getElementById("q-glass").onclick = async () => {
    const res = await safeCall(
      () => api().save_settings({ liquid_glass: !state.settings.liquid_glass, tried_appearance: true }),
      "Setting failed"
    );
    if (res) {
      state.settings = res;
      applyAppearance(state.settings);
      renderRightSidebar();
    }
  };
  updateRunningSidebarCard();
}

function isServerCreationAllowed() {
  return !(state.sysInfo && state.sysInfo.can_create_server === false);
}

function showRestrictedServerNotice() {
  const msg = "Function is currently restricted to a few users";
  toast(msg, true);
  const root = document.getElementById("dialog-root");
  if (!root) return;
  root.classList.remove("hidden");
  root.innerHTML = `
    <div class="modal-box" style="max-width:420px;">
      <div class="modal-header">
        <h2>Restricted Feature</h2>
        <button class="icon-circle-btn" id="rst-x">✕</button>
      </div>
      <div class="modal-body">
        <p style="font-size:13.5px;color:var(--text-secondary);line-height:1.5;margin:0;">${esc(msg)}</p>
      </div>
      <div class="modal-footer">
        <button class="btn btn-primary" id="rst-ok">OK</button>
      </div>
    </div>
  `;
  root.onclick = (e) => {
    if (e.target === root) closeDialog();
  };
  document.getElementById("rst-x").onclick = closeDialog;
  document.getElementById("rst-ok").onclick = closeDialog;
}

function showModal(html, wide = false) {
  const root = document.getElementById("modal-root");
  root.classList.remove("hidden");
  root.innerHTML = `<div class="modal-box ${wide ? "wide" : ""}">${html}</div>`;
  root.onclick = (e) => {
    if (e.target === root) closeModal();
  };
  root.querySelectorAll("[data-close-modal]").forEach((b) => {
    b.onclick = closeModal;
  });
}

function closeModal() {
  state.modalSeq++;
  const root = document.getElementById("modal-root");
  root.classList.add("hidden");
  root.innerHTML = "";
}

function closeDialog() {
  const root = document.getElementById("dialog-root");
  if (!root) return;
  root.classList.add("hidden");
  root.innerHTML = "";
  if (state.crashDialogOpen) {
    state.crashDialogOpen = false;
    setTimeout(() => processNextCrashAlert(), 80);
  }
}

function confirmModal({ title = "Confirm", message = "", confirmLabel = "Confirm", danger = true, altLabel = "" }) {
  return new Promise((resolve) => {
    const root = document.getElementById("dialog-root");
    let settled = false;
    const finish = (val) => {
      if (settled) return;
      settled = true;
      closeDialog();
      resolve(val);
    };
    root.classList.remove("hidden");
    root.innerHTML = `
      <div class="modal-box" style="max-width:420px;">
        <div class="modal-header">
          <h2>${esc(title)}</h2>
          <button class="icon-circle-btn" id="dlg-x">✕</button>
        </div>
        <div class="modal-body">
          <p style="font-size:13.5px;color:var(--text-secondary);line-height:1.5;">${esc(message)}</p>
        </div>
        <div class="modal-footer">
          <button class="btn btn-secondary" id="dlg-cancel">Cancel</button>
          ${altLabel ? `<button class="btn btn-secondary" id="dlg-alt">${esc(altLabel)}</button>` : ""}
          <button class="btn ${danger ? "btn-danger" : "btn-primary"}" id="dlg-ok">${esc(confirmLabel)}</button>
        </div>
      </div>
    `;
    root.onclick = (e) => {
      if (e.target === root) finish(false);
    };
    document.getElementById("dlg-x").onclick = () => finish(false);
    document.getElementById("dlg-cancel").onclick = () => finish(false);
    if (altLabel) document.getElementById("dlg-alt").onclick = () => finish("alt");
    document.getElementById("dlg-ok").onclick = () => finish(true);
  });
}

function preflightDialog(name, issues, checkOnly = false) {
  return new Promise((resolve) => {
    const root = document.getElementById("dialog-root");
    let settled = false;
    const finish = (val) => {
      if (settled) return;
      settled = true;
      closeDialog();
      resolve(val);
    };
    const errors = issues.filter((i) => i.level === "error").length;
    const fixable = issues.filter((i) => i.fix).length;
    const items = issues
      .map((i) => {
        const files = (i.files || []).slice(0, 5);
        const more = (i.files || []).length - files.length;
        return `
        <div class="pf-item">
          <span class="pf-dot ${i.level === "error" ? "err" : "warn"}"></span>
          <div class="pf-body">
            <div class="pf-title">${esc(i.title)}</div>
            <div class="pf-detail">${esc(i.detail)}</div>
            ${files.length ? `<div class="pf-files">${files.map((f) => esc(f)).join("<br>")}${more > 0 ? `<br>and ${more} more` : ""}</div>` : ""}
            ${i.fix ? `<div class="pf-fix">Fix: ${esc(i.fix.label)}</div>` : ""}
          </div>
        </div>`;
      })
      .join("");
    root.classList.remove("hidden");
    root.innerHTML = `
      <div class="modal-box" style="max-width:560px;">
        <div class="modal-header">
          <h2>${errors ? (checkOnly ? `${errors} problem(s) found` : "This instance will probably crash") : checkOnly ? "Things to check" : "Before you play"}</h2>
          <button class="icon-circle-btn" id="dlg-x">✕</button>
        </div>
        <div class="modal-body">
          <p class="pf-intro">${errors ? `Found ${errors} problem(s) in <b>${esc(name)}</b>.` : `A couple of things to know about <b>${esc(name)}</b>.`}${fixable ? " The launcher can fix some of them for you." : ""}</p>
          <div class="pf-list">${items}</div>
        </div>
        <div class="modal-footer">
          <button class="btn btn-secondary" id="dlg-cancel">Cancel</button>
          ${checkOnly ? "" : `<button class="btn ${fixable ? "btn-secondary" : "btn-primary"}" id="dlg-anyway">Play anyway</button>`}
          ${fixable ? `<button class="btn btn-primary" id="dlg-fix">${checkOnly ? "Fix it" : "Fix and play"}</button>` : ""}
        </div>
      </div>
    `;
    root.onclick = (e) => {
      if (e.target === root) finish("cancel");
    };
    document.getElementById("dlg-x").onclick = () => finish("cancel");
    document.getElementById("dlg-cancel").onclick = () => finish("cancel");
    const anyway = document.getElementById("dlg-anyway");
    if (anyway) anyway.onclick = () => finish("play");
    const fixBtn = document.getElementById("dlg-fix");
    if (fixBtn) fixBtn.onclick = () => finish("fix");
  });
}

function pasteCodeDialog() {
  const root = document.getElementById("dialog-root");
  let info = null;
  root.classList.remove("hidden");
  root.innerHTML = `
    <div class="modal-box" style="max-width:520px;">
      <div class="modal-header">
        <h2>Paste a pack code</h2>
        <button class="icon-circle-btn" id="dlg-x">✕</button>
      </div>
      <div class="modal-body">
        <p class="pf-intro">Paste the code your friend sent you. It starts with <b>DLPACK-</b>.</p>
        <textarea id="code-inp" class="input share-code-box" rows="4" placeholder="DLPACK-..."></textarea>
        <div id="code-info" class="share-result"></div>
      </div>
      <div class="modal-footer">
        <button class="btn btn-secondary" id="dlg-cancel">Cancel</button>
        <button class="btn btn-primary" id="dlg-ok" disabled>Install</button>
      </div>
    </div>`;
  const inp = document.getElementById("code-inp");
  const infoEl = document.getElementById("code-info");
  const ok = document.getElementById("dlg-ok");
  const check = async () => {
    const txt = inp.value.trim();
    info = null;
    ok.disabled = true;
    if (!/DLPACK-/.test(txt)) {
      infoEl.innerHTML = txt ? `<span class="share-bad">That doesn't look like a pack code.</span>` : "";
      return;
    }
    infoEl.innerHTML = `<span class="setting-desc">Reading the code...</span>`;
    const res = await safeCall(() => api().inspect_modpack_archive(txt), "Could not read the code");
    if (!res || !res.ok) {
      infoEl.innerHTML = `<span class="share-bad">${esc((res && res.error) || "Could not read the code")}</span>`;
      return;
    }
    info = res;
    ok.disabled = false;
    infoEl.innerHTML = `<div class="share-ok"><b>${esc(res.name)}</b> · Minecraft ${esc(res.mc_version)} · ${esc(LOADER_LABELS[res.loader] || res.loader)} · ${res.counts.mods || 0} files</div>
      <div class="setting-desc">${esc(res.description || "")}</div>`;
  };
  let timer = null;
  inp.oninput = () => {
    clearTimeout(timer);
    timer = setTimeout(check, 350);
  };
  const close = () => closeDialog();
  root.onclick = (e) => {
    if (e.target === root) close();
  };
  document.getElementById("dlg-x").onclick = close;
  document.getElementById("dlg-cancel").onclick = close;
  ok.onclick = () =>
    withBusyButton(ok, async () => {
      if (!info) return;
      const res = await safeCall(
        () => api().import_modpack_archive({ archive_path: info.path, instance_name: info.suggested_instance_name || info.name }),
        "Install failed"
      );
      if (res && res.ok) {
        close();
        toast(`Installing ${res.name}... it will appear here when it's ready.`);
        pollLoop();
      } else if (res) {
        toast(res.error || "Install failed", true);
      }
    });
  setTimeout(() => inp.focus(), 50);
}

async function waitForTask(tid, maxMs = 600000) {
  const t0 = Date.now();
  while (Date.now() - t0 < maxMs) {
    const tasks = await safeCall(() => api().get_tasks(), "Task check failed");
    const t = (tasks || []).find((x) => x.id === tid);
    if (!t || t.done) return t || null;
    await new Promise((r) => setTimeout(r, 800));
  }
  return null;
}

function missingFilesDialog(task) {
  const root = document.getElementById("dialog-root");
  const rows = task.missing
    .map(
      (m, idx) => `
      <div class="upd-row" style="grid-template-columns:1fr auto;cursor:default;">
        <span class="upd-name">${esc(m.name)}</span>
        ${m.url ? `<button class="btn btn-secondary btn-sm" data-missing="${idx}">Open download page</button>` : ""}
      </div>`
    )
    .join("");
  root.classList.remove("hidden");
  root.innerHTML = `
    <div class="modal-box" style="max-width:620px;">
      <div class="modal-header">
        <h2>${task.missing.length} file(s) could not be downloaded</h2>
        <button class="icon-circle-btn" id="dlg-x">✕</button>
      </div>
      <div class="modal-body">
        <p class="pf-intro"><b>${esc(task.instance)}</b> is installed, but the game may not start without these. Download each one and put it in the mods folder.</p>
        <div class="upd-list">${rows}</div>
      </div>
      <div class="modal-footer">
        <button class="btn btn-secondary" id="dlg-cancel">Close</button>
        <button class="btn btn-primary" id="dlg-ok">Open mods folder</button>
      </div>
    </div>
  `;
  document.getElementById("dlg-x").onclick = closeDialog;
  document.getElementById("dlg-cancel").onclick = closeDialog;
  document.getElementById("dlg-ok").onclick = () =>
    safeCall(() => api().open_instance_folder(task.instance, "mods"), "Could not open the folder");
  root.onclick = null;
  root.querySelectorAll("[data-missing]").forEach((b) => {
    b.onclick = () => api().open_external_url(task.missing[Number(b.dataset.missing)].url);
  });
}

function updatesDialog(name, res) {
  return new Promise((resolve) => {
    const root = document.getElementById("dialog-root");
    let settled = false;
    const finish = (val) => {
      if (settled) return;
      settled = true;
      closeDialog();
      resolve(val);
    };
    const rows = res.updates
      .map(
        (u, idx) => `
        <label class="upd-row">
          <input type="checkbox" data-upd="${idx}" checked />
          <span class="upd-name">${esc(u.title)}${u.enabled ? "" : ` <span class="tag">Disabled</span>`}</span>
          <span class="upd-ver">${esc(u.current)} <span class="upd-arrow">→</span> ${esc(u.latest)}${u.version_type !== "release" ? ` <span class="tag">${esc(u.version_type)}</span>` : ""}</span>
        </label>`
      )
      .join("");
    root.classList.remove("hidden");
    root.innerHTML = `
      <div class="modal-box" style="max-width:620px;">
        <div class="modal-header">
          <h2>${res.updates.length} update(s) available</h2>
          <button class="icon-circle-btn" id="dlg-x">✕</button>
        </div>
        <div class="modal-body">
          <p class="pf-intro">For <b>${esc(name)}</b>. If something breaks, use "Undo last update". Updating mods can also change worlds, so back up the ones you care about.</p>
          <label class="upd-row upd-all"><input type="checkbox" id="upd-all" checked /> <span>Select all</span></label>
          <div class="upd-list">${rows}</div>
        </div>
        <div class="modal-footer">
          <button class="btn btn-secondary" id="dlg-cancel">Cancel</button>
          <button class="btn btn-primary" id="dlg-ok">Update selected</button>
        </div>
      </div>
    `;
    const boxes = () => [...root.querySelectorAll("[data-upd]")];
    document.getElementById("upd-all").onchange = (e) => boxes().forEach((b) => (b.checked = e.target.checked));
    root.onclick = (e) => {
      if (e.target === root) finish(null);
    };
    document.getElementById("dlg-x").onclick = () => finish(null);
    document.getElementById("dlg-cancel").onclick = () => finish(null);
    document.getElementById("dlg-ok").onclick = () =>
      finish(boxes().filter((b) => b.checked).map((b) => res.updates[Number(b.dataset.upd)]));
  });
}

async function launchChecked(name, username, serverAddress, serverName) {
  const args = [name, username];
  const up = await safeCall(() => api().pack_check_update(name), "Pack check failed");
  if (up && up.task_id) {
    toast("The pack has an update. Installing it before playing...");
    pollLoop();
    const t = await waitForTask(up.task_id, 3600000);
    if (t && t.error) toast(`Pack update failed, playing the old version: ${t.error}`, true);
  }
  if (serverAddress) args.push(serverAddress, serverName || "");
  let pf = null;
  try {
    pf = await api().preflight_check(name);
  } catch (e) {
    pf = null;
  }
  if (pf && pf.ok && pf.issues && pf.issues.length) {
    const choice = await preflightDialog(name, pf.issues);
    if (choice === "cancel") return null;
    if (choice === "fix") {
      const actions = pf.issues.filter((i) => i.fix).flatMap((i) => i.fix.actions);
      const fx = await safeCall(() => api().apply_preflight_fixes(name, actions), "Could not fix");
      if (!fx) return null;
      if (fx.failed && fx.failed.length) toast(`Could not fix: ${fx.failed.join("; ")}`, true);
      if (fx.task_ids && fx.task_ids.length) {
        toast("Downloading the missing mods. Press Play again when the download finishes.");
        pollLoop();
        refreshInstancesOnly();
        return null;
      }
      if (fx.done && fx.done.length) toast(fx.done.join(", "));
    }
  }
  return api().launch_instance(...args);
}

function copyTextToClipboard(text) {
  if (navigator.clipboard && navigator.clipboard.writeText) {
    return navigator.clipboard.writeText(text).catch(() => {
      const ta = document.createElement("textarea");
      ta.value = text;
      ta.style.position = "fixed";
      ta.style.opacity = "0";
      document.body.appendChild(ta);
      ta.select();
      document.execCommand("copy");
      document.body.removeChild(ta);
    });
  }
  const ta = document.createElement("textarea");
  ta.value = text;
  ta.style.position = "fixed";
  ta.style.opacity = "0";
  document.body.appendChild(ta);
  ta.select();
  document.execCommand("copy");
  document.body.removeChild(ta);
  return Promise.resolve();
}

async function openCrashReportViewer(crashMeta) {
  const root = document.getElementById("dialog-root");
  if (!root) return;
  state.crashDialogOpen = true;
  root.classList.remove("hidden");
  root.innerHTML = `
    <div class="modal-box wide" style="max-width:860px;">
      <div class="modal-header">
        <h2>Loading crash report...</h2>
        <button class="icon-circle-btn" id="crv-x">✕</button>
      </div>
      <div class="modal-body"><div class="empty-state">Reading file...</div></div>
    </div>
  `;
  const xEl = document.getElementById("crv-x");
  if (xEl) xEl.onclick = closeDialog;
  root.onclick = (e) => {
    if (e.target === root) closeDialog();
  };

  const full = await safeCall(() => api().get_crash_report(crashMeta.id), "Failed to load crash report");
  if (!state.crashDialogOpen || root.classList.contains("hidden")) return;
  const data = full || crashMeta;
  const content = String(data.content || "No log content available.");
  const errLineRe = /(exception|error|caused by|description:|fatal|incompatible|missing)/i;
  const linesHtml = content
    .split(/\r?\n/)
    .map((l) => `<div class="log-line ${errLineRe.test(l) ? "err" : ""}">${esc(l)}</div>`)
    .join("");

  root.innerHTML = `
    <div class="modal-box wide" style="max-width:860px;">
      <div class="modal-header">
        <div style="display:flex;align-items:center;gap:10px;min-width:0;flex-wrap:wrap;">
          <h2 style="margin:0;">Crash Report — ${esc(data.instance)}</h2>
          <span class="badge" style="font-size:11px;">${esc(data.report_filename || "latest.log")} · Exit ${esc(data.exit_code)}</span>
        </div>
        <button class="icon-circle-btn" id="crv-close-x">✕</button>
      </div>
      <div class="modal-body" style="display:flex;flex-direction:column;gap:10px;">
        ${
          data.summary
            ? `<div style="background:rgba(239,68,68,0.1);border:1px solid rgba(239,68,68,0.35);border-radius:8px;padding:8px 12px;font-family:monospace;font-size:12px;color:var(--text-primary);word-break:break-word;">${esc(data.summary)}</div>`
            : ""
        }
        <div style="display:flex;gap:8px;flex-wrap:wrap;align-items:center;">
          <button class="btn btn-primary btn-sm" id="crv-copy">Copy crash report</button>
          ${data.has_file ? `<button class="btn btn-secondary btn-sm" id="crv-open-file">Open file</button>` : ""}
          <button class="btn btn-secondary btn-sm" id="crv-open-folder">Open folder</button>
        </div>
        <div class="log-box" id="crv-log-box" style="max-height:55vh;overflow:auto;user-select:text;">${linesHtml}</div>
      </div>
      <div class="modal-footer">
        <button class="btn btn-secondary" id="crv-close-btn">Close</button>
      </div>
    </div>
  `;
  root.onclick = (e) => {
    if (e.target === root) closeDialog();
  };
  document.getElementById("crv-close-x").onclick = closeDialog;
  document.getElementById("crv-close-btn").onclick = closeDialog;
  document.getElementById("crv-copy").onclick = async () => {
    await copyTextToClipboard(content);
    toast("Crash report copied");
  };
  const openFileBtn = document.getElementById("crv-open-file");
  if (openFileBtn) {
    openFileBtn.onclick = () =>
      safeCall(() => api().open_crash_report_file(data.id), "Could not open crash report file");
  }
  document.getElementById("crv-open-folder").onclick = () =>
    safeCall(
      () => api().open_instance_folder(data.instance, data.report_type === "crash-report" ? "crash-reports" : "logs"),
      "Could not open folder"
    );
}

function processNextCrashAlert() {
  if (state.crashDialogOpen || !state.crashQueue.length) return;
  const root = document.getElementById("dialog-root");
  if (!root) return;
  const c = state.crashQueue.shift();
  state.crashDialogOpen = true;
  safeCall(() => api().dismiss_crash(c.id), "");

  root.classList.remove("hidden");
  root.innerHTML = `
    <div class="modal-box" style="max-width:500px;">
      <div class="modal-header">
        <h2>The game crashed</h2>
        <button class="icon-circle-btn" id="crash-x">✕</button>
      </div>
      <div class="modal-body" style="display:flex;flex-direction:column;gap:12px;">
        <p style="font-size:13.5px;color:var(--text-secondary);line-height:1.5;margin:0;">
          <strong>${esc(c.instance)}</strong> (${esc(c.version_id)}) closed unexpectedly (exit code <strong>${esc(c.exit_code)}</strong>).
        </p>
        ${
          c.summary
            ? `<div style="background:rgba(239,68,68,0.1);border:1px solid rgba(239,68,68,0.35);border-radius:8px;padding:10px 12px;font-family:monospace;font-size:12px;color:var(--text-primary);word-break:break-word;">${esc(c.summary)}</div>`
            : ""
        }
        <p style="font-size:13.5px;color:var(--text-primary);font-weight:600;margin:0;">
          Do you want to see the crash report?
        </p>
      </div>
      <div class="modal-footer">
        <button class="btn btn-secondary" id="crash-close">Close</button>
        <button class="btn btn-danger" id="crash-view">View crash report</button>
      </div>
    </div>
  `;
  root.onclick = (e) => {
    if (e.target === root) closeDialog();
  };
  document.getElementById("crash-x").onclick = closeDialog;
  document.getElementById("crash-close").onclick = closeDialog;
  document.getElementById("crash-view").onclick = () => openCrashReportViewer(c);
}

function openEditVersionModal(inst, onUpdated) {
  const root = document.getElementById("dialog-root");
  const loaders = [
    { id: "vanilla", label: "Vanilla" },
    { id: "fabric", label: "Fabric" },
    { id: "neoforge", label: "NeoForge" },
    { id: "forge", label: "Forge" },
    { id: "quilt", label: "Quilt" }
  ];
  let selLoader = inst.loader || "fabric";
  let selVer = inst.mc_version || "1.20.1";
  let verSearch = "";
  let showSnaps = false;
  let supportedVers = state.mcVersions.length ? state.mcVersions : FALLBACK_MC_VERSIONS;

  const refreshSupportedAndRender = async () => {
    supportedVers = await loadSupportedMcVersions(selLoader, showSnaps);
    if (!supportedVers.includes(selVer) && supportedVers.length) {
      selVer = supportedVers[0];
    }
    render();
  };

  const render = () => {
    const q = verSearch.trim().toLowerCase();
    const filtered = q ? supportedVers.filter((v) => v.toLowerCase().includes(q)) : supportedVers;
    const list = filtered.includes(selVer) || q ? filtered : [selVer, ...filtered];
    root.classList.remove("hidden");
    root.innerHTML = `
      <div class="modal-box" style="max-width:460px;">
        <div class="modal-header">
          <h2>Change Loader & Version</h2>
          <button class="icon-circle-btn" id="ev-x">✕</button>
        </div>
        <div class="modal-body">
          <div class="setting-block">
            <h4>Loader</h4>
            <div class="pill-group" style="width:100%;">
              ${loaders.map((l) => `<button class="pill-tab ${selLoader === l.id ? "active" : ""}" data-ev-l="${l.id}">${selLoader === l.id ? "✓ " : ""}${l.label}</button>`).join("")}
            </div>
          </div>
          <div class="setting-block">
            <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:6px;">
              <h4 style="margin:0;">Minecraft Version <span style="font-weight:500;font-size:11px;color:var(--text-secondary);">(${supportedVers.length} supported)</span></h4>
              <label style="font-size:11.5px;color:var(--text-secondary);cursor:pointer;display:flex;align-items:center;gap:4px;"><input type="checkbox" id="ev-snaps" ${showSnaps ? "checked" : ""} />Snapshots &amp; old</label>
            </div>
            <input id="ev-ver-search" class="input" value="${esc(verSearch)}" placeholder="Search Minecraft version..." style="height:30px;font-size:12px;margin-bottom:6px;" />
            <select id="ev-ver" class="select">
              ${list.map((v) => `<option value="${esc(v)}" ${selVer === v ? "selected" : ""}>${esc(v)}</option>`).join("")}
            </select>
            ${oldVersionsHint(selLoader)}
          </div>
        </div>
        <div class="modal-footer">
          <button class="btn btn-secondary" id="ev-cancel">Cancel</button>
          <button class="btn btn-primary" id="ev-save">Update Installation</button>
        </div>
      </div>
    `;
    root.onclick = (e) => {
      if (e.target === root) closeDialog();
    };
    document.getElementById("ev-x").onclick = closeDialog;
    document.getElementById("ev-cancel").onclick = closeDialog;
    root.querySelectorAll("[data-ev-l]").forEach((b) => {
      b.onclick = () => {
        selLoader = b.dataset.evL;
        refreshSupportedAndRender();
      };
    });
    const oldForgeBtn = root.querySelector("[data-old-forge]");
    if (oldForgeBtn) {
      oldForgeBtn.onclick = () => {
        selLoader = "forge";
        selVer = "1.12.2";
        verSearch = "";
        refreshSupportedAndRender();
      };
    }
    document.getElementById("ev-snaps").onchange = (e) => {
      showSnaps = !!e.target.checked;
      refreshSupportedAndRender();
    };
    document.getElementById("ev-ver-search").oninput = (e) => {
      verSearch = e.target.value;
      const nq = verSearch.trim().toLowerCase();
      const sub = nq ? supportedVers.filter((v) => v.toLowerCase().includes(nq)) : supportedVers;
      const selEl = document.getElementById("ev-ver");
      if (selEl) {
        selEl.innerHTML = sub.map((v) => `<option value="${esc(v)}" ${selVer === v ? "selected" : ""}>${esc(v)}</option>`).join("");
        if (selEl.value) selVer = selEl.value;
      }
    };
    document.getElementById("ev-ver").onchange = (e) => {
      selVer = e.target.value;
    };
    document.getElementById("ev-save").onclick = () =>
      withBusyButton(document.getElementById("ev-save"), async () => {
        const finalVer = document.getElementById("ev-ver").value || selVer;
        const res = await safeCall(() => api().change_instance_loader(inst.name, selLoader, finalVer, ""), "Update failed");
        if (res && res.ok) {
          closeDialog();
          toast(`Updating ${inst.name} to ${selLoader} ${finalVer}...`);
          pollLoop();
          if (onUpdated) onUpdated();
        } else if (res) {
          toast(res.error || "Update failed", true);
        }
      });
  };
  render();
  refreshSupportedAndRender();
}

function openLightbox(src) {
  showModal(`
    <div class="modal-header">
      <h2>Preview</h2>
      <button class="icon-circle-btn" data-close-modal>✕</button>
    </div>
    <div class="modal-body" style="text-align:center;background:#000;">
      <img src="${esc(src)}" style="max-width:100%;max-height:70vh;border-radius:8px;" />
    </div>
  `, true);
}

function openTargetInstanceModal(projectId, projectType, title, versionId, projectSlug = "") {
  showModal(`
    <div class="modal-header">
      <h2>Install "${esc(title)}"</h2>
      <button class="icon-circle-btn" data-close-modal>✕</button>
    </div>
    <div class="modal-body">
      <p class="setting-desc">Choose which instance to install this ${esc(projectType)} into:</p>
      <div id="pick-inst-list">
        ${state.instances
          .map(
            (i) => `
          <button class="option-card pick-target" data-name="${esc(i.name)}">
            ${renderAvatar(i)}
            <div>
              <div style="font-weight:700;">${esc(i.name)}</div>
              <div style="font-size:12px;color:var(--text-secondary);">${esc(i.loader)} ${esc(i.mc_version)}</div>
            </div>
          </button>`
          )
          .join("")}
      </div>
    </div>
  `);
  document.querySelectorAll(".pick-target").forEach((b) => {
    b.onclick = async () => {
      const target = b.dataset.name;
      closeModal();
      const res = await safeCall(
        () => api().install_modrinth_project(projectId, projectType, target, versionId, title, projectSlug),
        "Install failed"
      );
      if (res && res.ok) {
        toast(`Downloading ${title} -> ${target}...`);
        pollLoop();
      } else if (res) {
        toast(res.error || "Failed", true);
      }
    };
  });
}

function renderDiscoverInstalledSideCard() {
  const card = document.getElementById("disc-installed-card");
  if (!card) return;
  const d = state.discover;
  if (d.type === "modpack") {
    card.classList.add("hidden");
    return;
  }
  card.classList.remove("hidden");
  const target = d.targetInstance;
  if (!target) {
    card.innerHTML = `
      <div class="sidebar-title" style="cursor:default;">Installed in Instance</div>
      <div style="font-size:11.5px;color:var(--text-secondary);margin-bottom:8px;">Select an instance to view its installed mods and enable/disable them directly.</div>
      ${
        state.instances.length
          ? `<select id="disc-side-pick-inst" class="select" style="height:30px;font-size:12px;">
               <option value="">Choose instance...</option>
               ${state.instances.map((i) => `<option value="${esc(i.name)}">${esc(i.name)}</option>`).join("")}
             </select>`
          : `<div style="font-size:11.5px;color:var(--text-muted);">No instances created yet.</div>`
      }
    `;
    const sel = document.getElementById("disc-side-pick-inst");
    if (sel) sel.onchange = (e) => setDiscoverTargetInstance(e.target.value);
    return;
  }

  const allItems = d.installedItems || [];
  const typePlural = {
    mod: "Mods",
    resourcepack: "Resource Packs",
    shader: "Shaders",
    datapack: "Datapacks"
  }[d.type] || "Type";

  const scopedAll = d.installedShowAll ? allItems : allItems.filter((i) => i.type === d.type);
  const enTotal = scopedAll.filter((i) => i.enabled).length;

  card.innerHTML = `
    <div class="sidebar-title" style="cursor:default;margin-bottom:8px;">
      <span style="overflow:hidden;text-overflow:ellipsis;white-space:nowrap;" title="${esc(target)}">Installed · ${esc(target)}</span>
      <span class="tag" id="disc-inst-count">${enTotal}/${scopedAll.length}</span>
    </div>
    <div style="display:flex;gap:6px;margin-bottom:8px;align-items:center;">
      <input id="disc-inst-search" class="input" style="height:28px;font-size:12px;flex:1;" value="${esc(d.installedSearch || "")}" placeholder="Filter..." />
      <button id="disc-inst-scope" class="btn btn-secondary btn-sm" style="height:28px;font-size:11px;padding:0 8px;flex-shrink:0;" title="Filter by current category or show all">${d.installedShowAll ? "All" : esc(typePlural)}</button>
    </div>
    <div id="disc-inst-list-wrap"></div>
  `;

  const renderSideList = () => {
    const wrap = document.getElementById("disc-inst-list-wrap");
    const cntEl = document.getElementById("disc-inst-count");
    if (!wrap) return;
    const base = d.installedShowAll ? d.installedItems || [] : (d.installedItems || []).filter((i) => i.type === d.type);
    const activeC = base.filter((i) => i.enabled).length;
    if (cntEl) cntEl.textContent = `${activeC}/${base.length}`;
    const q = (d.installedSearch || "").trim().toLowerCase();
    const shown = q
      ? base.filter((i) => i.name.toLowerCase().includes(q) || (i.display_name && i.display_name.toLowerCase().includes(q)))
      : base;

    if (d.installedLoading && !base.length) {
      wrap.innerHTML = `<div style="font-size:12px;color:var(--text-muted);padding:10px 0;text-align:center;">Loading...</div>`;
      return;
    }
    if (!shown.length) {
      wrap.innerHTML = `<div style="font-size:12px;color:var(--text-muted);padding:10px 0;text-align:center;">${base.length ? "No matches." : `No ${esc(typePlural.toLowerCase())} installed yet.`}</div>`;
      return;
    }

    wrap.innerHTML = `<div class="disc-inst-list">${shown
      .map((item) => {
        const title = item.display_name || item.name;
        return `
        <div class="disc-inst-row ${item.enabled ? "" : "disabled"}" title="${esc(item.filename)}">
          <div style="min-width:0;flex:1;">
            <div class="disc-inst-name">${esc(title)}</div>
            <div class="disc-inst-sub">${esc(item.type)} · ${item.enabled ? "Active" : "Disabled"}</div>
          </div>
          <div class="disc-inst-actions">
            <button class="toggle ${item.enabled ? "on" : ""} disc-side-toggle" data-type="${esc(item.type)}" data-fn="${esc(item.filename)}" title="Enable / Disable"></button>
            <button class="disc-inst-del disc-side-del" data-type="${esc(item.type)}" data-fn="${esc(item.filename)}" title="Delete">✕</button>
          </div>
        </div>`;
      })
      .join("")}</div>`;

    wrap.querySelectorAll(".disc-side-toggle").forEach((b) => {
      b.onclick = () =>
        withBusyButton(b, async () => {
          const r = await safeCall(() => api().toggle_content_item(target, b.dataset.type, b.dataset.fn), "Toggle failed");
          if (r && r.ok) {
            await loadDiscoverInstalled();
          } else if (r && r.error) {
            toast(r.error, true);
          }
        });
    });
    wrap.querySelectorAll(".disc-side-del").forEach((b) => {
      b.onclick = () =>
        withBusyButton(b, async () => {
          const r = await safeCall(() => api().delete_content_item(target, b.dataset.type, b.dataset.fn), "Delete failed");
          if (r && r.ok) {
            toast(`Removed ${b.dataset.fn.replace(/\.disabled$/, "")}`);
            await loadDiscoverInstalled();
          }
        });
    });
  };

  document.getElementById("disc-inst-search").oninput = (e) => {
    d.installedSearch = e.target.value;
    renderSideList();
  };
  document.getElementById("disc-inst-scope").onclick = () => {
    d.installedShowAll = !d.installedShowAll;
    renderDiscoverInstalledSideCard();
  };

  renderSideList();
}

function openCreateModal(initialStep = "step1") {
  const mySeq = ++state.modalSeq;
  const versList = () => (state.mcVersions.length ? state.mcVersions : FALLBACK_MC_VERSIONS);
  const cState = {
    step: initialStep,
    name: "",
    loader: "fabric",
    mc_version: versList()[0] || "1.20.1",
    loader_version: "stable",
    show_snapshots: false,
    ver_search: "",
    supported_vers: null,
    icon_seed: Math.floor(Math.random() * 8),
    icon_b64: null
  };

  const renderStep = async () => {
    if (mySeq !== state.modalSeq) return;

    if (cState.step === "step1") {
      showModal(`
        <div class="modal-header">
          <h2>Create instance</h2>
          <button class="icon-circle-btn" id="cm-close">✕</button>
        </div>
        <div class="modal-body">
          <div style="font-weight:700;margin-bottom:8px;">Already know what you want to play?</div>
          <div class="search-wrap" style="margin-bottom:14px;">
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="11" cy="11" r="8"></circle><line x1="21" y1="21" x2="16.65" y2="16.65"></line></svg>
            <input id="cm-quick-search" class="input" placeholder="Search mods, modpacks, and more..." />
          </div>
          <div style="text-align:center;color:var(--text-muted);font-size:12px;margin-bottom:12px;">or</div>
          <div style="font-weight:700;margin-bottom:8px;">Choose instance type</div>
          <button class="option-card" id="cm-custom">
            <div class="option-icon">${UI_ICONS.cube}</div>
            <div><div style="font-weight:700;">Custom setup</div><div style="font-size:12px;color:var(--text-secondary);">Start from scratch by picking a loader and game version.</div></div>
          </button>
          <button class="option-card" id="cm-browse">
            <div class="option-icon">${UI_ICONS.search}</div>
            <div><div style="font-weight:700;">Start from a mod or modpack</div><div style="font-size:12px;color:var(--text-secondary);">Choose a project from the catalog and install its latest version.</div></div>
          </button>
          <button class="option-card" id="cm-upload">
            <div class="option-icon">${UI_ICONS.upload}</div>
            <div><div style="font-weight:700;">Upload a modpack</div><div style="font-size:12px;color:var(--text-secondary);">Install from an .mrpack, .zip file or Google Drive link.</div></div>
          </button>
          <button class="option-card" id="cm-import">
            <div class="option-icon">${UI_ICONS.download}</div>
            <div><div style="font-weight:700;">Import instance</div><div style="font-size:12px;color:var(--text-secondary);">Import a version from TLauncher (.minecraft) or a local folder.</div></div>
          </button>
        </div>
      `);
      document.getElementById("cm-close").onclick = closeModal;
      document.getElementById("cm-quick-search").onkeydown = (e) => {
        if (e.key === "Enter") {
          state.discover.query = e.target.value;
          state.discover.type = "modpack";
          state.discover.results._loaded = false;
          closeModal();
          navigate({ view: "discover" });
        }
      };
      document.getElementById("cm-custom").onclick = () => { cState.step = "custom"; renderStep(); };
      document.getElementById("cm-browse").onclick = () => {
        state.discover.type = "modpack";
        state.discover.results._loaded = false;
        closeModal();
        navigate({ view: "discover" });
      };
      document.getElementById("cm-upload").onclick = () => { cState.step = "upload"; renderStep(); };
      document.getElementById("cm-import").onclick = () => { cState.step = "import"; renderStep(); };
      return;
    }

    if (cState.step === "custom") {
      const loaders = [
        { id: "vanilla", label: "Vanilla" },
        { id: "fabric", label: "Fabric" },
        { id: "neoforge", label: "NeoForge" },
        { id: "forge", label: "Forge" },
        { id: "quilt", label: "Quilt" }
      ];
      const baseVers = Array.isArray(cState.supported_vers) && cState.supported_vers.length
        ? cState.supported_vers
        : versList();
      if (!baseVers.includes(cState.mc_version)) cState.mc_version = baseVers[0] || "1.20.1";
      const vq = (cState.ver_search || "").trim().toLowerCase();
      const availableVers = vq ? baseVers.filter((v) => v.toLowerCase().includes(vq)) : baseVers;
      const defaultPlaceholder = `${cState.loader[0].toUpperCase() + cState.loader.slice(1)} ${cState.mc_version}`;
      const isVanilla = cState.loader === "vanilla";

      showModal(`
        <div class="modal-header">
          <h2>Create instance</h2>
          <button class="icon-circle-btn" id="cm-close">✕</button>
        </div>
        <div class="modal-body">
          <div style="display:flex;align-items:center;gap:14px;margin-bottom:16px;">
            <div class="inst-avatar" id="cm-avatar" style="width:74px;height:74px;font-size:28px;background:${AVATAR_GRADIENTS[cState.icon_seed]};">
              ${cState.icon_b64 ? `<img src="${cState.icon_b64}" />` : esc((cState.name || defaultPlaceholder)[0].toUpperCase())}
            </div>
            <div style="display:flex;flex-direction:column;gap:6px;">
              <button class="btn btn-secondary btn-sm" id="cm-up-icon">Upload Icon</button>
              <button class="btn btn-secondary btn-sm" id="cm-rand-icon">Randomize</button>
            </div>
          </div>

          <div class="setting-block">
            <h4>Name</h4>
            <input id="cm-name" class="input" value="${esc(cState.name)}" placeholder="${esc(defaultPlaceholder)}" />
          </div>

          <div class="setting-block">
            <h4>Loader</h4>
            <div class="pill-group" style="width:100%;">
              ${loaders.map((l) => `<button class="pill-tab ${cState.loader === l.id ? "active" : ""}" data-cl="${l.id}">${cState.loader === l.id ? "✓ " : ""}${l.label}</button>`).join("")}
            </div>
          </div>

          <div class="setting-block">
            <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:6px;">
              <h4 style="margin:0;">Game version <span style="font-weight:500;font-size:11px;color:var(--text-secondary);">(${baseVers.length} supported)</span></h4>
              <label style="font-size:11.5px;color:var(--text-secondary);cursor:pointer;display:flex;align-items:center;gap:4px;"><input type="checkbox" id="cm-show-snaps" ${cState.show_snapshots ? "checked" : ""} />Show snapshots &amp; old</label>
            </div>
            <input id="cm-ver-search" class="input" value="${esc(cState.ver_search)}" placeholder="Search Minecraft version..." style="height:30px;font-size:12px;margin-bottom:6px;" />
            <select id="cm-ver" class="select">
              ${availableVers.map((v) => `<option value="${esc(v)}" ${cState.mc_version === v ? "selected" : ""}>${esc(v)}</option>`).join("")}
            </select>
            ${oldVersionsHint(cState.loader)}
          </div>

          ${
            !isVanilla
              ? `<div class="setting-block">
            <h4>Loader version</h4>
            <div class="pill-group">
              ${["stable", "latest", "other"].map((lv) => `<button class="pill-tab ${cState.loader_version === lv ? "active" : ""}" data-lv="${lv}">${cState.loader_version === lv ? "✓ " : ""}${lv[0].toUpperCase() + lv.slice(1)}</button>`).join("")}
            </div>
            <select id="cm-lv-select" class="select ${cState.loader_version === "other" ? "" : "hidden"}" style="margin-top:6px;"></select>
          </div>`
              : ""
          }
        </div>
        <div class="modal-footer">
          <button class="btn btn-secondary" id="cm-back">← Back</button>
          <button class="btn btn-primary" id="cm-go">+ Create instance</button>
        </div>
      `);

      const refreshSupported = async () => {
        const list = await loadSupportedMcVersions(cState.loader, cState.show_snapshots);
        if (mySeq !== state.modalSeq || cState.step !== "custom") return;
        cState.supported_vers = list;
        if (list.length && !list.includes(cState.mc_version)) {
          cState.mc_version = list[0];
        }
        renderStep();
      };

      const loadCustomLoaderVersions = async () => {
        if (cState.loader_version !== "other" || cState.loader === "vanilla") return;
        const lvSel = document.getElementById("cm-lv-select");
        if (!lvSel) return;
        lvSel.innerHTML = `<option value="">Loading versions...</option>`;
        const vers = (await safeCall(() => api().get_loader_versions(cState.loader, cState.mc_version, false), "Failed to load loader versions")) || [];
        if (mySeq !== state.modalSeq || !lvSel.isConnected) return;
        lvSel.innerHTML = vers.length ? vers.map((v) => `<option value="${esc(v)}">${esc(v)}</option>`).join("") : `<option value="">None available</option>`;
      };

      document.getElementById("cm-close").onclick = closeModal;
      document.getElementById("cm-back").onclick = () => { cState.step = "step1"; renderStep(); };
      document.getElementById("cm-name").oninput = (e) => { cState.name = e.target.value; };
      document.getElementById("cm-rand-icon").onclick = () => {
        cState.icon_b64 = null;
        cState.icon_seed = (cState.icon_seed + 1) % AVATAR_GRADIENTS.length;
        renderStep();
      };
      document.getElementById("cm-up-icon").onclick = async () => {
        const p = await safeCall(() => api().pick_file("Select icon", ["Images (*.png;*.jpg;*.jpeg;*.webp)"]), "Picker failed");
        if (p) {
          const b64 = await safeCall(() => api().read_image_b64(p), "Failed to load icon");
          if (b64) {
            cState.icon_b64 = b64;
            renderStep();
          }
        }
      };
      document.querySelectorAll("[data-cl]").forEach((b) => {
        b.onclick = () => {
          cState.loader = b.dataset.cl;
          cState.supported_vers = null;
          refreshSupported();
        };
      });
      const oldForgeBtn = document.querySelector("[data-old-forge]");
      if (oldForgeBtn) {
        oldForgeBtn.onclick = () => {
          cState.loader = "forge";
          cState.loader_version = "stable";
          cState.mc_version = "1.12.2";
          cState.ver_search = "";
          refreshSupported();
        };
      }
      document.getElementById("cm-show-snaps").onchange = (e) => {
        cState.show_snapshots = !!e.target.checked;
        cState.supported_vers = null;
        refreshSupported();
      };
      document.getElementById("cm-ver-search").oninput = (e) => {
        cState.ver_search = e.target.value;
        const nq = cState.ver_search.trim().toLowerCase();
        const sub = nq ? baseVers.filter((v) => v.toLowerCase().includes(nq)) : baseVers;
        const verSel = document.getElementById("cm-ver");
        if (verSel) {
          verSel.innerHTML = sub.map((v) => `<option value="${esc(v)}" ${cState.mc_version === v ? "selected" : ""}>${esc(v)}</option>`).join("");
          if (verSel.value) {
            cState.mc_version = verSel.value;
            loadCustomLoaderVersions();
          }
        }
      };
      document.getElementById("cm-ver").onchange = (e) => {
        cState.mc_version = e.target.value;
        const nameInp = document.getElementById("cm-name");
        if (nameInp && !cState.name) {
          nameInp.placeholder = `${cState.loader[0].toUpperCase() + cState.loader.slice(1)} ${cState.mc_version}`;
        }
        loadCustomLoaderVersions();
      };
      document.querySelectorAll("[data-lv]").forEach((b) => {
        b.onclick = () => {
          cState.loader_version = b.dataset.lv;
          renderStep();
        };
      });

      if (cState.loader_version === "other" && !isVanilla) {
        loadCustomLoaderVersions();
      }
      if (!Array.isArray(cState.supported_vers)) {
        refreshSupported();
      }

      document.getElementById("cm-go").onclick = () =>
        withBusyButton(document.getElementById("cm-go"), async () => {
          const verEl = document.getElementById("cm-ver");
          const chosenMcVer = (verEl && verEl.value) || cState.mc_version;
          const livePlaceholder = `${cState.loader[0].toUpperCase() + cState.loader.slice(1)} ${chosenMcVer}`;
          const finalName = (document.getElementById("cm-name").value || livePlaceholder).trim();
          let lv = cState.loader_version;
          if (lv === "other") {
            const lvEl = document.getElementById("cm-lv-select");
            lv = (lvEl && lvEl.value) || "latest";
          }
          const res = await safeCall(
            () =>
              api().create_instance({
                mode: "custom",
                name: finalName,
                loader: cState.loader,
                mc_version: chosenMcVer,
                loader_version: lv,
                icon_seed: cState.icon_seed,
                icon_b64: cState.icon_b64
              }),
            "Create failed"
          );
          if (res && res.ok) {
            closeModal();
            toast(`Creating ${finalName}...`);
            pollLoop();
          } else if (res) {
            toast(res.error || "Failed", true);
          }
        });
      return;
    }

    if (cState.step === "upload") {
      showModal(`
        <div class="modal-header">
          <h2>Upload / Import Modpack</h2>
          <button class="icon-circle-btn" id="cm-close">✕</button>
        </div>
        <div class="modal-body">
          <div class="setting-block">
            <h4>Instance Name</h4>
            <input id="up-name" class="input" placeholder="Auto or custom name..." />
          </div>
          <div class="setting-block">
            <h4>.mrpack, .zip, Folder, or URL (Google Drive / Direct)</h4>
            <div style="display:flex;gap:8px;flex-wrap:wrap;">
              <input id="up-src" class="input" style="flex:1;min-width:190px;" placeholder="Path, folder, or URL..." />
              <button id="up-pick" class="btn btn-secondary">Browse File</button>
              <button id="up-pick-dir" class="btn btn-secondary">Folder</button>
            </div>
          </div>
          <div class="mp-grid">
            <div class="setting-block">
              <h4>Loader (Optional override)</h4>
              <select id="up-ldr" class="select">
                <option value="">Auto-detect</option>
                <option value="fabric">Fabric</option>
                <option value="neoforge">NeoForge</option>
                <option value="forge">Forge</option>
                <option value="quilt">Quilt</option>
                <option value="vanilla">Vanilla</option>
              </select>
            </div>
            <div class="setting-block">
              <h4>Minecraft Version (Optional)</h4>
              <input id="up-ver" class="input" placeholder="Auto-detect" />
            </div>
          </div>
        </div>
        <div class="modal-footer">
          <button class="btn btn-secondary" id="cm-back">← Back</button>
          <button class="btn btn-primary" id="up-go">+ Install Modpack</button>
        </div>
      `);
      document.getElementById("cm-close").onclick = closeModal;
      document.getElementById("cm-back").onclick = () => { cState.step = "step1"; renderStep(); };
      document.getElementById("up-pick").onclick = async () => {
        const p = await safeCall(() => api().pick_file("Select Modpack", ["Modpacks (*.mrpack;*.zip)", "All files (*.*)"]), "Picker failed");
        if (p && document.getElementById("up-src")) {
          document.getElementById("up-src").value = p;
          if (!document.getElementById("up-name").value) {
            document.getElementById("up-name").value = p.split(/[\\/]/).pop().replace(/\.(mrpack|zip)$/i, "");
          }
        }
      };
      document.getElementById("up-pick-dir").onclick = async () => {
        const p = await safeCall(() => api().pick_folder("Select Modpack Folder"), "Picker failed");
        if (p && document.getElementById("up-src")) {
          document.getElementById("up-src").value = p;
          if (!document.getElementById("up-name").value) {
            document.getElementById("up-name").value = p.split(/[\\/]/).pop();
          }
        }
      };
      document.getElementById("up-go").onclick = () =>
        withBusyButton(document.getElementById("up-go"), async () => {
          const name = document.getElementById("up-name").value.trim();
          const src = document.getElementById("up-src").value.trim();
          const ver = document.getElementById("up-ver").value.trim();
          const ldr = document.getElementById("up-ldr").value.trim();
          if (!name || !src) return toast("Fill name and file/URL", true);
          const res = await safeCall(() => api().create_instance({ mode: "upload", name, source: src, mc_version: ver, loader: ldr }), "Install failed");
          if (res && res.ok) {
            closeModal();
            toast(`Installing ${name}...`);
            pollLoop();
          } else if (res) {
            toast(res.error || "Failed", true);
          }
        });
      return;
    }

    if (cState.step === "import") {
      showModal(`
        <div class="modal-header">
          <h2>Import instance</h2>
          <button class="icon-circle-btn" id="cm-close">✕</button>
        </div>
        <div class="modal-body">
          <div class="setting-block">
            <h4>Import from folder</h4>
            <div style="display:flex;gap:8px;">
              <input id="imp-dir" class="input" placeholder="Pick folder..." />
              <button id="imp-pick" class="btn btn-secondary">Browse</button>
            </div>
          </div>
          <div class="setting-block">
            <h4>New Instance Name</h4>
            <input id="imp-name" class="input" placeholder="Imported Pack" />
          </div>
          <div id="imp-detected-box" class="setting-block">
            <h4>Detected in .minecraft/versions</h4>
            <div style="font-size:12px;color:var(--text-secondary);">Scanning...</div>
          </div>
        </div>
        <div class="modal-footer">
          <button class="btn btn-secondary" id="cm-back">← Back</button>
          <button class="btn btn-primary" id="imp-go">Import</button>
        </div>
      `);
      document.getElementById("cm-close").onclick = closeModal;
      document.getElementById("cm-back").onclick = () => { cState.step = "step1"; renderStep(); };
      document.getElementById("imp-pick").onclick = async () => {
        const p = await safeCall(() => api().pick_folder("Pick instance folder"), "Picker failed");
        if (p && document.getElementById("imp-dir")) {
          document.getElementById("imp-dir").value = p;
          if (!document.getElementById("imp-name").value) {
            document.getElementById("imp-name").value = p.split(/[\\/]/).pop();
          }
        }
      };
      document.getElementById("imp-go").onclick = () =>
        withBusyButton(document.getElementById("imp-go"), async () => {
          const dir = document.getElementById("imp-dir").value.trim();
          const name = document.getElementById("imp-name").value.trim();
          if (!dir || !name) return toast("Select folder and name", true);
          const res = await safeCall(() => api().create_instance({ mode: "import", name, source_dir: dir }), "Import failed");
          if (res && res.ok) {
            closeModal();
            toast(`Importing ${name}...`);
            pollLoop();
          } else if (res) {
            toast(res.error || "Import failed", true);
          }
        });

      const importables = (await safeCall(() => api().list_importable_versions(), "Scan failed")) || [];
      if (mySeq !== state.modalSeq || cState.step !== "import") return;
      const detBox = document.getElementById("imp-detected-box");
      if (detBox) {
        if (!importables.length) {
          detBox.innerHTML = "";
        } else {
          detBox.innerHTML = `
            <h4>Detected in .minecraft/versions</h4>
            <div style="max-height:170px;overflow-y:auto;">
              ${importables.map((v) => `<button class="checklist-item imp-preset" data-name="${esc(v.name)}" data-path="${esc(v.path)}">${esc(v.name)}</button>`).join("")}
            </div>`;
          detBox.querySelectorAll(".imp-preset").forEach((b) => {
            b.onclick = () => {
              document.getElementById("imp-dir").value = b.dataset.path;
              document.getElementById("imp-name").value = b.dataset.name;
            };
          });
        }
      }
    }
  };

  renderStep();
}

async function openInstanceSettingsModal(name, tab = "general") {
  const mySeq = ++state.modalSeq;
  let inst = await safeCall(() => api().get_instance(name), "Failed to open settings");
  if (!inst || mySeq !== state.modalSeq) return;

  const renderPane = async () => {
    if (mySeq !== state.modalSeq) return;
    const ov = inst.overrides || {};
    const sysRam = state.sysInfo.ram_total_mb || 16384;

    const nav = `
      <div class="settings-nav">
        <div>
          <div class="settings-group-label">Instance</div>
          <button class="settings-nav-btn ${tab === "general" ? "active" : ""}" data-is="general">General</button>
          <button class="settings-nav-btn ${tab === "installation" ? "active" : ""}" data-is="installation">Installation</button>
          <div class="settings-group-label">Game</div>
          <button class="settings-nav-btn ${tab === "sandboxing" ? "active" : ""}" data-is="sandboxing">Sandboxing</button>
          <button class="settings-nav-btn ${tab === "java" ? "active" : ""}" data-is="java">Java and memory</button>
          <button class="settings-nav-btn ${tab === "window" ? "active" : ""}" data-is="window">Window</button>
          <button class="settings-nav-btn ${tab === "syncing" ? "active" : ""}" data-is="syncing">Syncing</button>
        </div>
      </div>
    `;

    let pane = "";
    if (tab === "general") {
      pane = `
        <div style="display:flex;gap:16px;align-items:flex-start;">
          <div style="flex:1;">
            <div class="setting-block">
              <h4>Name</h4>
              <div style="display:flex;gap:8px;">
                <input id="is-name" class="input" value="${esc(inst.name)}" />
                <button id="is-rename" class="btn btn-secondary">Save</button>
              </div>
            </div>
            <div class="setting-block">
              <h4>Update channel</h4>
              <div class="pill-group">
                ${["release", "beta", "alpha"].map((ch) => `<button class="pill-tab ${inst.update_channel === ch ? "active" : ""}" data-ch="${ch}">${inst.update_channel === ch ? "✓ " : ""}${ch[0].toUpperCase() + ch.slice(1)}</button>`).join("")}
              </div>
            </div>
            <div class="setting-block">
              <h4>Delete instance</h4>
              <button id="is-delete" class="btn btn-danger">Delete instance</button>
              <p class="setting-desc" style="margin-top:8px;">Permanently deletes an instance from your device, including worlds and configs.</p>
            </div>
          </div>
          <div style="text-align:center;">
            <h4>Icon</h4>
            <div style="margin:8px 0;">${renderAvatar(inst)}</div>
            <button id="is-icon" class="btn btn-secondary btn-sm">Change</button>
          </div>
        </div>
      `;
    } else if (tab === "installation") {
      pane = `
        <div class="setting-block">
          <h4>Installation info</h4>
          <div class="settings-box">
            <div style="display:flex;justify-content:space-between;padding:4px 0;"><span style="color:var(--text-secondary);">Platform</span><strong>${esc(inst.loader)}</strong></div>
            <div style="display:flex;justify-content:space-between;padding:4px 0;"><span style="color:var(--text-secondary);">Game version</span><strong>${esc(inst.mc_version)}</strong></div>
            <div style="display:flex;justify-content:space-between;padding:4px 0;"><span style="color:var(--text-secondary);">Loader version</span><strong>${esc(inst.loader_version || "Default")}</strong></div>
          </div>
          <div style="margin-top:12px;">
            <button id="is-edit-ver" class="btn btn-warning">✏ Edit</button>
          </div>
        </div>
        <div class="setting-block">
          <h4>Repair instance</h4>
          <button id="is-repair" class="btn btn-secondary">Repair</button>
          <p class="setting-desc" style="margin-top:8px;">Reinstalls Minecraft dependencies and checks for corruption.</p>
        </div>
      `;
    } else if (tab === "java") {
      const mem = inst.memory_mb || state.settings.memory_mb || 4096;
      pane = `
        <div class="setting-row-between">
          <div><h4>Java and memory settings</h4><div style="font-size:12px;color:var(--text-secondary);">${ov.java ? "Using custom settings for this instance." : "Using defaults from app settings."}</div></div>
          <button id="is-ov-java" class="btn ${ov.java ? "btn-primary" : "btn-secondary"} btn-sm">${ov.java ? "Customized ✓" : "Customize"}</button>
        </div>
        <div class="setting-block">
          <h4>Memory allocation</h4>
          <div class="ram-slider-row">
            <span style="font-size:12px;color:var(--text-secondary);">512 MB</span>
            <div class="ram-track-wrap"><input id="is-ram" type="range" class="ram-range" min="512" max="${sysRam}" step="256" value="${mem}" ${ov.java ? "" : "disabled"} /></div>
            <span style="font-size:12px;color:var(--text-secondary);">${state.sysInfo.ram_total_gb} GB</span>
            <input id="is-ram-num" type="number" class="ram-num-box" value="${mem}" ${ov.java ? "" : "disabled"} />
          </div>
        </div>
        <div class="setting-block">
          <h4>Java installation</h4>
          <div style="display:flex;gap:8px;">
            <input id="is-jpath" class="input" value="${esc(inst.java_path)}" placeholder="Auto-select from App Settings" ${ov.java ? "" : "disabled"} />
            <button id="is-jpick" class="btn btn-secondary" ${ov.java ? "" : "disabled"}>Browse</button>
          </div>
        </div>
        <div class="setting-block">
          <h4>Java arguments</h4>
          <input id="is-jargs" class="input" value="${esc(inst.java_args)}" placeholder="Enter Java arguments..." ${ov.java ? "" : "disabled"} />
        </div>
        <div class="setting-block">
          <h4>Environment variables</h4>
          <input id="is-env" class="input" value="${esc(inst.env_vars)}" placeholder="Enter environmental variables..." ${ov.java ? "" : "disabled"} />
        </div>
        ${ov.java ? `<button id="is-save-java" class="btn btn-primary">Save Java Settings</button>` : ""}
      `;
    } else if (tab === "window") {
      const fs = inst.fullscreen ?? state.settings.fullscreen ?? false;
      const w = inst.window_width ?? state.settings.window_width ?? 854;
      const h = inst.window_height ?? state.settings.window_height ?? 480;
      pane = `
        <div class="setting-row-between">
          <div><h4>Window settings</h4><div style="font-size:12px;color:var(--text-secondary);">${ov.window ? "Using custom settings for this instance." : "Using defaults from app settings."}</div></div>
          <button id="is-ov-win" class="btn ${ov.window ? "btn-primary" : "btn-secondary"} btn-sm">${ov.window ? "Customized ✓" : "Customize"}</button>
        </div>
        <div class="setting-row-between">
          <div><h4>Fullscreen</h4><div style="font-size:12px;color:var(--text-secondary);">Start in fullscreen by updating options.txt.</div></div>
          <button id="is-fs" class="toggle ${fs ? "on" : ""}" ${ov.window ? "" : "disabled"}></button>
        </div>
        <div class="setting-block">
          <h4>Width</h4>
          <input id="is-w" type="number" class="input" value="${w}" ${ov.window ? "" : "disabled"} />
        </div>
        <div class="setting-block">
          <h4>Height</h4>
          <input id="is-h" type="number" class="input" value="${h}" ${ov.window ? "" : "disabled"} />
        </div>
        ${ov.window ? `<button id="is-save-win" class="btn btn-primary">Save Window Settings</button>` : ""}
      `;
    } else if (tab === "sandboxing") {
      pane = `
        <div class="setting-block">
          <h4>Instance Isolation</h4>
          <p class="setting-desc">Every instance in Daniel's Launcher runs inside its own isolated gameDirectory so mods, saves, and configs never collide.</p>
          <div class="settings-box">Active Path: <strong>${esc(inst.path)}</strong></div>
        </div>
      `;
    } else {
      pane = `
        <div class="setting-block">
          <h4>Syncing & Backup</h4>
          <p class="setting-desc">Export this instance configuration and content into a portable archive.</p>
          <button id="is-sync-exp" class="btn btn-primary">Export Instance .zip</button>
        </div>
      `;
    }

    showModal(`
      <div class="modal-header">
        <h2>${esc(inst.name)} &gt; Settings</h2>
        <button class="icon-circle-btn" data-close-modal>✕</button>
      </div>
      <div class="settings-split">
        ${nav}
        <div class="settings-pane">${pane}</div>
      </div>
    `, true);

    state.modalSeq = mySeq;

    document.querySelectorAll("[data-is]").forEach((b) => {
      b.onclick = () => {
        tab = b.dataset.is;
        renderPane();
      };
    });

    if (tab === "general") {
      document.getElementById("is-rename").onclick = () =>
        withBusyButton(document.getElementById("is-rename"), async () => {
          const nn = document.getElementById("is-name").value.trim();
          const oldName = inst.name;
          const res = await safeCall(() => api().update_instance(oldName, { new_name: nn }), "Rename failed");
          if (res && res.ok) {
            inst = res.instance;
            name = inst.name;
            if (state.route.view === "instance" && state.route.name === oldName) {
              state.route.name = inst.name;
              renderTopbar();
            }
            toast("Renamed instance");
            await refreshInstancesOnly();
            renderPane();
          } else if (res) {
            toast(res.error || "Rename failed", true);
          }
        });
      document.querySelectorAll("[data-ch]").forEach((b) => {
        b.onclick = async () => {
          const res = await safeCall(() => api().update_instance(inst.name, { update_channel: b.dataset.ch }), "Update failed");
          if (res && res.ok) {
            inst = res.instance;
            renderPane();
          }
        };
      });
      document.getElementById("is-icon").onclick = async () => {
        const res = await safeCall(() => api().upload_instance_icon(inst.name), "Icon upload failed");
        if (res && res.ok) {
          inst.icon = res.icon;
          await refreshInstancesOnly();
          renderPane();
        }
      };
      document.getElementById("is-delete").onclick = async () => {
        const ok = await confirmModal({
          title: "Delete instance",
          message: `Delete instance "${inst.name}" permanently?`,
          confirmLabel: "Delete permanently"
        });
        if (!ok) return;
        const res = await safeCall(() => api().delete_instance(inst.name), "Delete failed");
        if (res && res.ok) {
          closeModal();
          await refreshInstancesOnly();
          navigate({ view: "home" });
        } else if (res) {
          toast(res.error || "Failed", true);
        }
      };
    } else if (tab === "installation") {
      document.getElementById("is-repair").onclick = () =>
        withBusyButton(document.getElementById("is-repair"), async () => {
          const r = await safeCall(() => api().repair_instance(inst.name), "Repair failed");
          if (r && r.ok) {
            toast("Repair started...");
            pollLoop();
          } else if (r) {
            toast(r.error || "Repair failed", true);
          }
        });
      document.getElementById("is-edit-ver").onclick = () => openEditVersionModal(inst, closeModal);
    } else if (tab === "java") {
      document.getElementById("is-ov-java").onclick = async () => {
        const next = { ...ov, java: !ov.java };
        const res = await safeCall(() => api().update_instance(inst.name, { overrides: next }), "Save failed");
        if (res && res.ok) {
          inst = res.instance;
          renderPane();
        }
      };
      const rng = document.getElementById("is-ram");
      const num = document.getElementById("is-ram-num");
      rng.oninput = () => { num.value = rng.value; };
      num.oninput = () => { rng.value = num.value; };
      if (ov.java) {
        document.getElementById("is-jpick").onclick = async () => {
          const p = await safeCall(() => api().pick_file("Select javaw.exe", ["Java (javaw.exe;java.exe)", "All (*.*)"]), "Picker failed");
          if (p && document.getElementById("is-jpath")) document.getElementById("is-jpath").value = p;
        };
        document.getElementById("is-save-java").onclick = () =>
          withBusyButton(document.getElementById("is-save-java"), async () => {
            const res = await safeCall(
              () =>
                api().update_instance(inst.name, {
                  memory_mb: Number(num.value),
                  java_path: document.getElementById("is-jpath").value.trim(),
                  java_args: document.getElementById("is-jargs").value.trim(),
                  env_vars: document.getElementById("is-env").value.trim()
                }),
              "Save failed"
            );
            if (res && res.ok) {
              inst = res.instance;
              toast("Java settings saved");
            }
          });
      }
    } else if (tab === "window") {
      document.getElementById("is-ov-win").onclick = async () => {
        const next = { ...ov, window: !ov.window };
        const res = await safeCall(() => api().update_instance(inst.name, { overrides: next }), "Save failed");
        if (res && res.ok) {
          inst = res.instance;
          renderPane();
        }
      };
      if (ov.window) {
        const fsBtn = document.getElementById("is-fs");
        fsBtn.onclick = () => fsBtn.classList.toggle("on");
        document.getElementById("is-save-win").onclick = () =>
          withBusyButton(document.getElementById("is-save-win"), async () => {
            const res = await safeCall(
              () =>
                api().update_instance(inst.name, {
                  fullscreen: fsBtn.classList.contains("on"),
                  window_width: Number(document.getElementById("is-w").value),
                  window_height: Number(document.getElementById("is-h").value)
                }),
              "Save failed"
            );
            if (res && res.ok) {
              inst = res.instance;
              toast("Window settings saved");
            }
          });
      }
    } else if (tab === "syncing") {
      document.getElementById("is-sync-exp").onclick = () =>
        withBusyButton(document.getElementById("is-sync-exp"), async () => {
          const res = await safeCall(() => api().export_instance_zip(inst.name), "Export failed");
          if (res && res.ok) {
            toast(`Exporting ${inst.name} to backups...`);
            pollLoop();
          } else if (res) {
            toast(res.error || "Export failed", true);
          }
        });
    }
  };

  await renderPane();
}

function openAppSettingsModal(tab = "appearance") {
  const mySeq = ++state.modalSeq;
  let javaDetecting = false;
  let storageScanning = false;
  let rpcStatus = null;

  const renderPane = () => {
    if (mySeq !== state.modalSeq) return;
    const s = state.settings;
    const sys = state.sysInfo;
    const sysRam = sys.ram_total_mb || 16384;

    const nav = `
      <div class="settings-nav">
        <div>
          <div class="settings-group-label">Personalization</div>
          <button class="settings-nav-btn ${tab === "appearance" ? "active" : ""}" data-as="appearance">Appearance</button>
          <button class="settings-nav-btn ${tab === "discord" ? "active" : ""}" data-as="discord">Discord RPC</button>
          <div class="settings-group-label">Account</div>
          <button class="settings-nav-btn ${tab === "profile" ? "active" : ""}" data-as="profile">Profile</button>
          <button class="settings-nav-btn ${tab === "privacy" ? "active" : ""}" data-as="privacy">Privacy</button>
          <div class="settings-group-label">Instance Defaults</div>
          <button class="settings-nav-btn ${tab === "sandboxing" ? "active" : ""}" data-as="sandboxing">Sandboxing</button>
          <button class="settings-nav-btn ${tab === "java" ? "active" : ""}" data-as="java">Java and memory</button>
          <button class="settings-nav-btn ${tab === "window" ? "active" : ""}" data-as="window">Window</button>
          <div class="settings-group-label">System</div>
          <button class="settings-nav-btn ${tab === "resources" ? "active" : ""}" data-as="resources">Resources</button>
          <button class="settings-nav-btn ${tab === "trouble" ? "active" : ""}" data-as="trouble">Troubleshooting</button>
        </div>
        <div style="padding:10px;font-size:11.5px;color:var(--text-muted);border-top:1px solid var(--border);margin-top:10px;">
          Daniel's Launcher ${esc(sys.launcher_version)}<br/>${esc(sys.os_name)}
        </div>
      </div>
    `;

    let pane = "";
    if (tab === "appearance") {
      pane = `
        <div class="setting-block">
          <h4>Color Themes</h4>
          <p class="setting-desc">Pick a preset theme including pure AMOLED Black and Midnight Blue.</p>
          <div class="theme-grid">
            ${THEMES.map(
              (t) => `
              <button class="theme-card ${s.theme === t.id ? "active" : ""}" data-theme="${t.id}">
                <div class="theme-swatch" style="background:${t.bg};">
                  <div style="width:45%;height:14px;border-radius:4px;background:${t.card};"></div>
                  <div class="theme-dot" style="background:${t.accent};"></div>
                </div>
                <div style="font-weight:700;font-size:13px;">${t.name}</div>
              </button>`
            ).join("")}
          </div>
        </div>

        <div class="setting-row-between">
          <div>
            <h4>Liquid Glass Mode</h4>
            <p class="setting-desc" style="margin:0;">Frosted translucent glass surfaces with subtle ambient glow orbs behind panels.</p>
          </div>
          <button id="as-glass" class="toggle ${s.liquid_glass ? "on" : ""}"></button>
        </div>

        <div class="setting-block">
          <h4>Custom Accent Color</h4>
          <div style="display:flex;gap:10px;align-items:center;">
            ${["#1bd96a", "#3b82f6", "#a855f7", "#f43f5e", "#f59e0b", "#06b6d4"].map((c) => `<button class="mini-dot-btn" data-acc="${c}" style="background:${c};width:28px;height:28px;"></button>`).join("")}
            <button id="as-acc-reset" class="btn btn-secondary btn-sm">Theme Default</button>
          </div>
        </div>
      `;
    } else if (tab === "discord") {
      const rs = rpcStatus || { enabled: Boolean(s.discord_rpc), connected: false, status_text: s.discord_rpc ? "Checking..." : "Disabled", preview: { details: "(Menu) Daniel's Launcher", state: "In Launcher Menu", show_elapsed: true } };
      const pv = rs.preview || {};
      pane = `
        <div class="setting-row-between">
          <div>
            <h4>Enable Discord Rich Presence</h4>
            <div class="setting-desc" style="margin:0;">Broadcast Daniel's Launcher menu, running Minecraft instance, or hosted server to Discord.</div>
          </div>
          <button id="rpc-enabled" class="toggle ${s.discord_rpc ? "on" : ""}"></button>
        </div>

        <div style="display:flex;align-items:center;justify-content:space-between;gap:10px;margin:10px 0;">
          <span class="rpc-status-pill ${rs.connected ? "ok" : rs.enabled ? "warn" : ""}"><span class="status-dot ${rs.connected ? "ok" : rs.enabled ? "warn" : ""}"></span>${esc(rs.status_text)}</span>
          <button id="rpc-reconn" class="btn btn-secondary btn-sm">↻ Reconnect</button>
        </div>

        <div class="rpc-preview-card">
          <div class="rpc-preview-head">
            <span>Discord Profile Preview</span>
            <span>Playing a game</span>
          </div>
          <div class="rpc-preview-body">
            <div class="rpc-avatar-box">${BRAND_LOGO_SVG}</div>
            <div style="min-width:0;flex:1;">
              <div style="font-weight:600;font-size:13.5px;color:#fff;">Daniel's Launcher</div>
              <div id="rpc-pv-details" style="font-size:12.5px;color:#dbdee1;margin-top:2px;">${esc(pv.details || "(Home) Daniel's Launcher")}</div>
              <div id="rpc-pv-state" style="font-size:12px;color:#b5bac1;">${esc(pv.state || "In Launcher Menu")}</div>
              ${s.discord_show_elapsed !== false ? `<div style="font-size:11.5px;color:#949ba4;margin-top:2px;">00:42 elapsed</div>` : ""}
            </div>
          </div>
        </div>

        <div class="setting-row-between">
          <div><h4>Show current launcher menu</h4><div class="setting-desc" style="margin:0;">Displays e.g. <code>(Home) Daniel's Launcher</code>, <code>(Discover) Daniel's Launcher</code>.</div></div>
          <button id="rpc-menu" class="toggle ${s.discord_show_menu !== false ? "on" : ""}"></button>
        </div>
        <div class="setting-row-between">
          <div><h4>Show running Minecraft instance</h4><div class="setting-desc" style="margin:0;">Displays instance name, loader &amp; MC version while playing.</div></div>
          <button id="rpc-inst" class="toggle ${s.discord_show_instance !== false ? "on" : ""}"></button>
        </div>
        <div class="setting-row-between">
          <div><h4>Show running hosted server</h4><div class="setting-desc" style="margin:0;">Displays server name &amp; version while hosting.</div></div>
          <button id="rpc-srv" class="toggle ${s.discord_show_server !== false ? "on" : ""}"></button>
        </div>
        <div class="setting-row-between">
          <div><h4>Show elapsed session timer</h4><div class="setting-desc" style="margin:0;">Counts elapsed time in Discord activity.</div></div>
          <button id="rpc-elapsed" class="toggle ${s.discord_show_elapsed !== false ? "on" : ""}"></button>
        </div>

        <div class="setting-block" style="margin-top:10px;">
          <h4>Custom Menu Text (optional)</h4>
          <input id="rpc-custom" class="input" value="${esc(s.discord_custom_menu_text || "")}" placeholder="Leave blank for automatic menu name" />
        </div>

        <button id="rpc-save" class="btn btn-primary">Save Discord RPC Settings</button>
      `;
    } else if (tab === "profile") {
      pane = `
        <div class="setting-block">
          <h4>Offline / Player Username</h4>
          <p class="setting-desc">This username is used when launching any Minecraft instance.</p>
          <div style="display:flex;gap:8px;">
            <input id="as-user" class="input" value="${esc(s.username)}" placeholder="Player" />
            <button id="as-save-user" class="btn btn-primary">Save</button>
          </div>
        </div>
      `;
    } else if (tab === "privacy") {
      pane = `
        <div class="setting-row-between">
          <div><h4>Discord Rich Presence</h4><div class="setting-desc" style="margin:0;">Show launcher activity on Discord when supported.</div></div>
          <div style="display:flex;align-items:center;gap:8px;">
            <button id="as-rpc-cfg" class="btn btn-secondary btn-sm">Configure →</button>
            <button id="as-rpc" class="toggle ${s.discord_rpc ? "on" : ""}"></button>
          </div>
        </div>
        <div class="setting-row-between">
          <div><h4>Enable telemetry</h4><div class="setting-desc" style="margin:0;">Local-only mode. No data leaves your PC unless enabled.</div></div>
          <button id="as-tel" class="toggle ${s.telemetry ? "on" : ""}"></button>
        </div>
      `;
    } else if (tab === "sandboxing") {
      pane = `
        <div class="setting-row-between">
          <div><h4>Isolate instance game directories</h4><div class="setting-desc" style="margin:0;">Each instance keeps its own mods, saves, and options.txt.</div></div>
          <button id="as-sb" class="toggle ${s.sandbox_isolate ? "on" : ""}"></button>
        </div>
      `;
    } else if (tab === "java") {
      const ji = state.javaInfo || { java_paths: s.java_paths || {}, valid: {} };
      const jp = ji.java_paths || s.java_paths || {};
      const valid = ji.valid || {};
      pane = `
        <div class="setting-block">
          <div style="display:flex;align-items:center;justify-content:space-between;margin-bottom:8px;">
            <h4 style="margin:0;">Java installations</h4>
            ${javaDetecting ? `<span style="font-size:12px;color:var(--accent);">Scanning installed Javas...</span>` : ""}
          </div>
          ${["25", "21", "17", "8"]
            .map(
              (mj) => `
            <div class="settings-box" style="margin-bottom:10px;">
              <div style="font-weight:700;margin-bottom:6px;">Java ${mj} location</div>
              <input class="input jpath-inp" data-mj="${mj}" value="${esc(jp[mj] || "")}" placeholder="No Java selected" style="margin-bottom:8px;" />
              <div style="display:flex;align-items:center;justify-content:space-between;">
                <span style="font-size:12px;color:${valid[mj] ? "var(--accent)" : "var(--text-muted)"};">${valid[mj] ? "✓ Valid" : jp[mj] ? "Saved" : "Not configured"}</span>
                <div style="display:flex;gap:8px;">
                  <button class="btn btn-primary btn-sm j-inst-btn" data-mj="${mj}">↓ Install Java ${mj}</button>
                  <button class="btn btn-secondary btn-sm j-det-btn">Detect</button>
                  <button class="btn btn-secondary btn-sm j-pick-btn" data-mj="${mj}">Browse</button>
                </div>
              </div>
            </div>`
            )
            .join("")}
        </div>
        <div class="setting-row-between">
          <div>
            <h4>Auto-adjust RAM to PC</h4>
            <div class="setting-desc" style="margin:0;">Recommended for your ${sys.ram_total_gb} GB PC: <strong>${((sys.recommended_ram_mb || 4096) / 1024).toFixed(1)} GB</strong> (caps at 12 GB on 32+ GB systems).</div>
          </div>
          <button id="as-auto-ram" class="toggle ${s.auto_memory !== false ? "on" : ""}"></button>
        </div>
        <div class="setting-block">
          <h4>Memory allocation</h4>
          <div class="ram-slider-row">
            <span style="font-size:12px;color:var(--text-secondary);">512 MB</span>
            <div class="ram-track-wrap"><input id="as-ram" type="range" class="ram-range" min="512" max="${sysRam}" step="256" value="${s.memory_mb}" ${s.auto_memory !== false ? "disabled" : ""} /></div>
            <span style="font-size:12px;color:var(--text-secondary);">${sys.ram_total_gb} GB</span>
            <input id="as-ram-num" type="number" class="ram-num-box" value="${s.memory_mb}" ${s.auto_memory !== false ? "disabled" : ""} />
          </div>
        </div>
        <div class="setting-block"><h4>Java arguments</h4><input id="as-jargs" class="input" value="${esc(s.java_args)}" placeholder="Enter Java arguments..." /></div>
        <div class="setting-block"><h4>Environment variables</h4><input id="as-env" class="input" value="${esc(s.env_vars)}" placeholder="Enter environmental variables..." /></div>
        <button id="as-save-java" class="btn btn-primary">Save Java & Memory</button>
      `;
    } else if (tab === "window") {
      pane = `
        <div class="setting-row-between">
          <div><h4>Fullscreen</h4><div class="setting-desc" style="margin:0;">Start instances in fullscreen by updating their options.txt file.</div></div>
          <button id="as-fs" class="toggle ${s.fullscreen ? "on" : ""}"></button>
        </div>
        <div class="setting-block"><h4>Width</h4><input id="as-w" type="number" class="input" value="${s.window_width}" /></div>
        <div class="setting-block"><h4>Height</h4><input id="as-h" type="number" class="input" value="${s.window_height}" /></div>
        <button id="as-save-win" class="btn btn-primary">Save Window Settings</button>
      `;
    } else if (tab === "resources") {
      const st = state.storageInfo || { instances_bytes: 0, shared_bytes: 0, temp_bytes: 0, total_bytes: 0 };
      const tot = Math.max(1, st.total_bytes);
      pane = `
        <div class="setting-block">
          <div style="display:flex;justify-content:space-between;align-items:center;">
            <h4>Content storage</h4>
            <strong>${state.storageInfo ? `${fmtBytes(st.total_bytes)} stored` : "Calculating storage..."}</strong>
          </div>
          <div class="storage-bar">
            <div class="storage-seg-inst" style="width:${(st.instances_bytes / tot) * 100}%"></div>
            <div class="storage-seg-shared" style="width:${(st.shared_bytes / tot) * 100}%"></div>
            <div class="storage-seg-temp" style="width:${(st.temp_bytes / tot) * 100}%"></div>
          </div>
          <div style="display:flex;gap:14px;font-size:12px;margin-bottom:10px;">
            <span class="legend-item"><span class="legend-dot seg-inst"></span>Instances ${fmtBytes(st.instances_bytes)}</span>
            <span class="legend-item"><span class="legend-dot seg-shared"></span>Shared ${fmtBytes(st.shared_bytes)}</span>
            <span class="legend-item"><span class="legend-dot seg-temp"></span>Temp ${fmtBytes(st.temp_bytes)}</span>
          </div>
          <button id="as-clear-unused" class="btn btn-danger btn-sm">Clear temp / unused</button>
        </div>
        <div class="setting-block">
          <h4>App directory</h4>
          <div class="settings-box">
            <input class="input" value="${esc(sys.app_dir)}" readonly style="margin-bottom:8px;" />
            <div style="display:flex;gap:8px;">
              <button id="as-open-dir" class="btn btn-secondary btn-sm">Open in File Explorer</button>
              <button id="as-chg-dir" class="btn btn-secondary btn-sm">Change directory</button>
            </div>
          </div>
        </div>
        <div class="setting-block">
          <h4>Maximum concurrent downloads: <span id="dl-val">${Number(s.max_downloads || 0) <= 0 ? "∞ (Unlimited)" : s.max_downloads}</span></h4>
          <input id="as-max-dl" type="range" class="ram-range" min="1" max="21" value="${Number(s.max_downloads || 0) <= 0 ? 21 : Math.min(20, Number(s.max_downloads))}" />
        </div>
        <div class="setting-block">
          <h4>Maximum concurrent writes: <span id="wr-val">${s.max_writes}</span></h4>
          <input id="as-max-wr" type="range" class="ram-range" min="1" max="50" value="${s.max_writes}" />
        </div>
      `;
    } else {
      pane = `
        <div class="setting-row-between">
          <div><h4>Start with Windows</h4><div class="setting-desc" style="margin:0;">Opens the launcher hidden in the tray when you turn on the PC.</div></div>
          <button id="tr-autostart" class="toggle"></button>
        </div>
        <div class="setting-block">
          <h4>System check</h4>
          <button id="tr-diag" class="btn btn-secondary">Run system check</button>
          <p class="setting-desc" style="margin-top:6px;">Checks RAM, disk, Java, internet, port and playit, and tells you what to fix.</p>
          <div id="tr-diag-out"></div>
        </div>
        <div class="setting-block">
          <h4>App cache</h4>
          <button id="tr-clear" class="btn btn-secondary">Clear cache</button>
          <p class="setting-desc" style="margin-top:6px;">Clears temporary downloads and cached API responses.</p>
        </div>
        <div class="setting-block">
          <h4>App backups</h4>
          <button id="tr-backups" class="btn btn-secondary">Open backups folder</button>
        </div>
        <div class="setting-block">
          <h4>Debug info</h4>
          <button id="tr-debug" class="btn btn-secondary">⬇ Export debug info</button>
        </div>
      `;
    }

    showModal(`
      <div class="modal-header">
        <h2>Settings</h2>
        <button class="icon-circle-btn" data-close-modal>✕</button>
      </div>
      <div class="settings-split">
        ${nav}
        <div class="settings-pane">${pane}</div>
      </div>
    `, true);

    state.modalSeq = mySeq;

    document.querySelectorAll("[data-as]").forEach((b) => {
      b.onclick = () => {
        tab = b.dataset.as;
        renderPane();
      };
    });

    if (tab === "appearance") {
      document.querySelectorAll(".theme-card[data-theme]").forEach((b) => {
        b.onclick = async () => {
          const res = await safeCall(
            () => api().save_settings({ theme: b.dataset.theme, accent: "", tried_appearance: true }),
            "Save failed"
          );
          if (res) {
            state.settings = res;
            applyAppearance(state.settings);
            renderRightSidebar();
            renderPane();
          }
        };
      });
      document.getElementById("as-glass").onclick = async () => {
        const res = await safeCall(
          () => api().save_settings({ liquid_glass: !state.settings.liquid_glass, tried_appearance: true }),
          "Save failed"
        );
        if (res) {
          state.settings = res;
          applyAppearance(state.settings);
          renderRightSidebar();
          renderPane();
        }
      };
      document.querySelectorAll("[data-acc]").forEach((b) => {
        b.onclick = async () => {
          const res = await safeCall(
            () => api().save_settings({ accent: b.dataset.acc, tried_appearance: true }),
            "Save failed"
          );
          if (res) {
            state.settings = res;
            applyAppearance(state.settings);
            renderRightSidebar();
          }
        };
      });
      document.getElementById("as-acc-reset").onclick = async () => {
        const res = await safeCall(() => api().save_settings({ accent: "" }), "Save failed");
        if (res) {
          state.settings = res;
          applyAppearance(state.settings);
        }
      };
    } else if (tab === "discord") {
      if (!rpcStatus) {
        api()
          .get_discord_rpc_status()
          .then((st) => {
            rpcStatus = st;
            if (mySeq === state.modalSeq && tab === "discord") renderPane();
          })
          .catch(() => {});
      }
      ["rpc-menu", "rpc-inst", "rpc-srv", "rpc-elapsed"].forEach((id) => {
        document.getElementById(id).onclick = (e) => e.currentTarget.classList.toggle("on");
      });
      document.getElementById("rpc-enabled").onclick = async () => {
        const res = await safeCall(() => api().save_settings({ discord_rpc: !s.discord_rpc }), "Save failed");
        if (res) {
          state.settings = res;
          rpcStatus = await safeCall(() => api().get_discord_rpc_status(), "Status failed");
          renderPane();
        }
      };
      document.getElementById("rpc-reconn").onclick = () =>
        withBusyButton(document.getElementById("rpc-reconn"), async () => {
          rpcStatus = await safeCall(() => api().reconnect_discord_rpc(), "Reconnect failed");
          renderPane();
        });
      document.getElementById("rpc-save").onclick = () =>
        withBusyButton(document.getElementById("rpc-save"), async () => {
          const patch = {
            discord_rpc: document.getElementById("rpc-enabled").classList.contains("on"),
            discord_show_menu: document.getElementById("rpc-menu").classList.contains("on"),
            discord_show_instance: document.getElementById("rpc-inst").classList.contains("on"),
            discord_show_server: document.getElementById("rpc-srv").classList.contains("on"),
            discord_show_elapsed: document.getElementById("rpc-elapsed").classList.contains("on"),
            discord_custom_menu_text: document.getElementById("rpc-custom").value.trim()
          };
          const res = await safeCall(() => api().save_settings(patch), "Save failed");
          if (res) {
            state.settings = res;
            rpcStatus = await safeCall(() => api().reconnect_discord_rpc(), "RPC update failed");
            toast("Discord RPC settings saved");
            renderPane();
          }
        });
    } else if (tab === "profile") {
      document.getElementById("as-save-user").onclick = () =>
        withBusyButton(document.getElementById("as-save-user"), async () => {
          const u = document.getElementById("as-user").value.trim() || "Player";
          const res = await safeCall(() => api().save_settings({ username: u }), "Save failed");
          if (res) {
            state.settings = res;
            renderRightSidebar();
            toast("Username saved");
          }
        });
    } else if (tab === "privacy") {
      document.getElementById("as-rpc-cfg").onclick = () => {
        tab = "discord";
        rpcStatus = null;
        renderPane();
      };
      document.getElementById("as-rpc").onclick = async () => {
        const res = await safeCall(() => api().save_settings({ discord_rpc: !s.discord_rpc }), "Save failed");
        if (res) {
          state.settings = res;
          renderPane();
        }
      };
      document.getElementById("as-tel").onclick = async () => {
        const res = await safeCall(() => api().save_settings({ telemetry: !s.telemetry }), "Save failed");
        if (res) {
          state.settings = res;
          renderPane();
        }
      };
    } else if (tab === "sandboxing") {
      document.getElementById("as-sb").onclick = async () => {
        const res = await safeCall(() => api().save_settings({ sandbox_isolate: !s.sandbox_isolate }), "Save failed");
        if (res) {
          state.settings = res;
          renderPane();
        }
      };
    } else if (tab === "java") {
      if (!state.javaInfo && !javaDetecting) {
        javaDetecting = true;
        api()
          .detect_javas(false)
          .then((res) => {
            if (res) state.javaInfo = res;
          })
          .catch(() => {})
          .finally(() => {
            javaDetecting = false;
            if (mySeq === state.modalSeq && tab === "java") renderPane();
          });
      }
      document.querySelectorAll(".j-det-btn").forEach((b) => {
        b.onclick = () =>
          withBusyButton(b, async () => {
            const ji = await safeCall(() => api().detect_javas(true), "Java detection failed");
            if (ji) {
              state.javaInfo = ji;
              toast(`Detected ${ji.detected.length} Java(s)`);
              if (mySeq === state.modalSeq && tab === "java") renderPane();
            }
          });
      });
      document.querySelectorAll(".j-inst-btn").forEach((b) => {
        b.onclick = () =>
          withBusyButton(b, async () => {
            const res = await safeCall(() => api().install_java_runtime(b.dataset.mj), "Java install failed");
            if (res && res.ok) {
              toast(`Installing Java ${b.dataset.mj} runtime...`);
              pollLoop();
            } else if (res) {
              toast(res.error || "Failed", true);
            }
          });
      });
      document.querySelectorAll(".j-pick-btn").forEach((b) => {
        b.onclick = async () => {
          const p = await safeCall(() => api().pick_file("Select javaw.exe", ["Java (javaw.exe;java.exe)"]), "Picker failed");
          if (p) {
            const jp = { ...s.java_paths, [b.dataset.mj]: p };
            const res = await safeCall(() => api().save_settings({ java_paths: jp }), "Save failed");
            if (res) {
              state.settings = res;
              state.javaInfo = await safeCall(() => api().detect_javas(true), "Java check failed");
              if (mySeq === state.modalSeq && tab === "java") renderPane();
            }
          }
        };
      });
      const rng = document.getElementById("as-ram");
      const num = document.getElementById("as-ram-num");
      const autoBtn = document.getElementById("as-auto-ram");
      rng.oninput = () => { num.value = rng.value; };
      num.oninput = () => { rng.value = num.value; };
      autoBtn.onclick = async () => {
        const nextAuto = !(s.auto_memory !== false);
        const res = await safeCall(() => api().save_settings({ auto_memory: nextAuto }), "Save failed");
        if (res) {
          state.settings = res;
          renderPane();
        }
      };
      document.getElementById("as-save-java").onclick = () =>
        withBusyButton(document.getElementById("as-save-java"), async () => {
          const jp = {};
          document.querySelectorAll(".jpath-inp").forEach((inp) => { jp[inp.dataset.mj] = inp.value.trim(); });
          const res = await safeCall(
            () =>
              api().save_settings({
                java_paths: jp,
                auto_memory: s.auto_memory !== false,
                memory_mb: Number(num.value),
                java_args: document.getElementById("as-jargs").value.trim(),
                env_vars: document.getElementById("as-env").value.trim()
              }),
            "Save failed"
          );
          if (res) {
            state.settings = res;
            toast("Java & Memory saved");
          }
        });
    } else if (tab === "window") {
      const fsBtn = document.getElementById("as-fs");
      fsBtn.onclick = () => fsBtn.classList.toggle("on");
      document.getElementById("as-save-win").onclick = () =>
        withBusyButton(document.getElementById("as-save-win"), async () => {
          const res = await safeCall(
            () =>
              api().save_settings({
                fullscreen: fsBtn.classList.contains("on"),
                window_width: Number(document.getElementById("as-w").value),
                window_height: Number(document.getElementById("as-h").value)
              }),
            "Save failed"
          );
          if (res) {
            state.settings = res;
            toast("Window settings saved");
          }
        });
    } else if (tab === "resources") {
      if (!state.storageInfo && !storageScanning) {
        storageScanning = true;
        api()
          .get_storage_info(false)
          .then((st) => {
            if (st) state.storageInfo = st;
          })
          .catch(() => {})
          .finally(() => {
            storageScanning = false;
            if (mySeq === state.modalSeq && tab === "resources") renderPane();
          });
      }
      document.getElementById("as-clear-unused").onclick = () =>
        withBusyButton(document.getElementById("as-clear-unused"), async () => {
          await safeCall(() => api().clear_cache(), "Clear failed");
          state.storageInfo = await safeCall(() => api().get_storage_info(true), "Scan failed");
          toast("Cleared temp files");
          if (mySeq === state.modalSeq && tab === "resources") renderPane();
        });
      document.getElementById("as-open-dir").onclick = () => safeCall(() => api().open_in_explorer(sys.app_dir), "Open failed");
      document.getElementById("as-chg-dir").onclick = async () => {
        const p = await safeCall(() => api().pick_folder("Select App Directory"), "Picker failed");
        if (p) {
          const res = await safeCall(() => api().save_settings({ app_dir: p }), "Save failed");
          if (res) {
            state.settings = res;
            state.storageInfo = null;
            await refreshState();
            if (mySeq === state.modalSeq && tab === "resources") renderPane();
          }
        }
      };
      document.getElementById("as-max-dl").oninput = (e) => {
        const v = Number(e.target.value);
        document.getElementById("dl-val").textContent = v >= 21 ? "∞ (Unlimited)" : String(v);
      };
      document.getElementById("as-max-dl").onchange = async (e) => {
        const rawV = Number(e.target.value);
        const valToSave = rawV >= 21 ? 0 : rawV;
        document.getElementById("dl-val").textContent = valToSave <= 0 ? "∞ (Unlimited)" : String(valToSave);
        const res = await safeCall(() => api().save_settings({ max_downloads: valToSave }), "Save failed");
        if (res) state.settings = res;
      };
      document.getElementById("as-max-wr").onchange = async (e) => {
        document.getElementById("wr-val").textContent = e.target.value;
        const res = await safeCall(() => api().save_settings({ max_writes: Number(e.target.value) }), "Save failed");
        if (res) state.settings = res;
      };
    } else {
      document.getElementById("tr-clear").onclick = () =>
        withBusyButton(document.getElementById("tr-clear"), async () => {
          await safeCall(() => api().clear_cache(), "Clear failed");
          toast("Cache cleared");
        });
      document.getElementById("tr-backups").onclick = () => safeCall(() => api().open_backups_folder(), "Open failed");
      document.getElementById("tr-debug").onclick = () =>
        withBusyButton(document.getElementById("tr-debug"), async () => {
          await safeCall(() => api().export_debug_info(), "Export failed");
          toast("Debug info exported");
        });
      const asBtn = document.getElementById("tr-autostart");
      api()
        .get_autostart()
        .then((a) => {
          if (!asBtn.isConnected) return;
          asBtn.classList.toggle("on", !!a.enabled);
          if (!a.supported) asBtn.disabled = true;
        })
        .catch(() => {});
      asBtn.onclick = async () => {
        const r = await safeCall(() => api().set_autostart(!asBtn.classList.contains("on")), "Save failed");
        if (r && r.ok) asBtn.classList.toggle("on", !!r.enabled);
        else if (r) toast(r.error || "Save failed", true);
      };
      document.getElementById("tr-diag").onclick = () =>
        withBusyButton(document.getElementById("tr-diag"), async () => {
          const checks = await safeCall(() => api().run_diagnostics(), "Check failed");
          const out = document.getElementById("tr-diag-out");
          if (!checks || !out || !out.isConnected) return;
          const icon = { ok: "✅", warn: "⚠️", bad: "❌" };
          out.innerHTML = checks
            .map(
              (c) => `<div style="display:flex;gap:8px;padding:6px 0;border-top:1px solid var(--border);font-size:12.5px;">
                <span>${icon[c.level] || ""}</span>
                <div><strong>${esc(c.title)}</strong><div style="color:var(--text-secondary);">${esc(c.detail)}</div></div>
              </div>`
            )
            .join("");
        });
    }
  };

  renderPane();
}

let pollTimer = null;

async function pollLoop() {
  if (state.polling) return;
  state.polling = true;
  clearTimeout(pollTimer);
  try {
    const live = await api().get_live_status();
    if (live) {
      state.tasks = live.tasks || [];
      for (const n of live.pack_notices || []) askPublishPack(n);
      let shouldRefreshInstances = false;

      for (const t of state.tasks) {
        if (t.done && !state.seenFinishedTasks.has(t.id)) {
          state.seenFinishedTasks.add(t.id);
          if (t.missing && t.missing.length && !t.error) state.missingQueue.push(t);
          if (t.error) toast(`${t.name}: ${t.error}`, !t.cancelled);
          else toast(`${t.name} completed!`);
          shouldRefreshInstances = true;
        }
      }

      const activeIds = new Set(state.tasks.map((t) => t.id));
      for (const sid of Array.from(state.seenFinishedTasks)) {
        if (!activeIds.has(sid)) state.seenFinishedTasks.delete(sid);
      }

      updateTaskPillUI();

      const crashes = live.crashes || [];
      for (const c of crashes) {
        if (c && c.id && !state.seenCrashes.has(c.id)) {
          state.seenCrashes.add(c.id);
          state.crashQueue.push(c);
        }
      }
      if (!state.crashDialogOpen && state.crashQueue.length > 0) {
        processNextCrashAlert();
      }
      if (state.missingQueue.length && document.getElementById("dialog-root").classList.contains("hidden")) {
        missingFilesDialog(state.missingQueue.shift());
      }

      if (state.pendingServerInstall) {
        const pend = state.pendingServerInstall;
        const pTask = state.tasks.find((t) => t.id === pend.taskId);
        if (pTask && !pTask.done) {
          const stEl = document.getElementById("srv-inst-status");
          const barEl = document.getElementById("srv-inst-bar");
          const pctEl = document.getElementById("srv-inst-pct");
          const pct = pTask.max ? Math.min(100, Math.round((pTask.progress / pTask.max) * 100)) : 20;
          if (stEl) stEl.textContent = pTask.status || "Installing server...";
          if (barEl) barEl.style.width = `${pct}%`;
          if (pctEl) pctEl.textContent = `${pct}%${pTask.speed ? " · " + pTask.speed : ""}`;
        } else {
          state.pendingServerInstall = null;
          if (!pTask || !pTask.error) {
            state.selectedHostedServer = pend.name;
            state.serverDashTab = "console";
          }
          if (state.route.view === "instance" && state.instanceTab === "server") {
            const body = document.getElementById("inst-tab-body");
            const inst = state.instances.find((i) => i.name === state.route.name);
            if (body && inst) renderInstanceServerTab(body, inst, state.renderSeq);
          } else if (state.route.view === "servers" && state.serversPageTab === "hosted") {
            const srvBody = document.getElementById("srv-page-body");
            if (srvBody) renderHostedServersHub(srvBody, state.renderSeq);
          } else if (state.route.view === "host-servers") {
            const hBody = document.getElementById("host-srv-body");
            if (hBody) renderHostedServersHub(hBody, state.renderSeq);
          }
        }
      }

      const running = live.running || [];
      const hostedRunning = live.hosted_running || [];
      state.runningDetails = live.running_details || [];
      state.hostedRunningDetails = live.hosted_running_details || [];
      updateRunningUI();

      const prevHosted = [...(state.hostedRunning || [])].sort().join(",");
      const currHosted = [...hostedRunning].sort().join(",");
      state.hostedRunning = hostedRunning;
      const hostedChanged = prevHosted !== currHosted;

      const prevRunning = state.instances
        .filter((i) => i.running)
        .map((i) => i.name)
        .sort()
        .join(",");
      const currRunning = [...running].sort().join(",");
      if (prevRunning !== currRunning) shouldRefreshInstances = true;

      if (shouldRefreshInstances || hostedChanged) {
        if (shouldRefreshInstances) await refreshInstancesOnly();
        if (shouldRefreshInstances && (state.route.view === "discover" || state.route.view === "project") && state.discover.targetInstance) {
          loadDiscoverInstalled();
        }
        const modalOpen = !document.getElementById("modal-root").classList.contains("hidden");
        const dialogOpen = !document.getElementById("dialog-root").classList.contains("hidden");
        const activeTag = document.activeElement ? document.activeElement.tagName : "";
        const editing = ["INPUT", "TEXTAREA", "SELECT"].includes(activeTag);
        if (!modalOpen && !dialogOpen && !editing) {
          const v = state.route.view;
          if (v === "home" || v === "library") {
            renderAll();
          } else if (v === "servers" && state.serversPageTab === "hosted" && !state.selectedHostedServer) {
            renderHostedServersHub(document.getElementById("srv-page-body"), state.renderSeq);
          } else if (v === "host-servers" && !state.selectedHostedServer) {
            const hBody = document.getElementById("host-srv-body");
            if (hBody) renderHostedServersHub(hBody, state.renderSeq);
          } else if (v === "instance" && ["content", "worlds", "backups", "server"].includes(state.instanceTab)) {
            const body = document.getElementById("inst-tab-body");
            const inst = state.instances.find((i) => i.name === state.route.name);
            if (body && inst) {
              if (state.instanceTab === "content") renderInstanceContent(body, inst, state.renderSeq);
              else if (state.instanceTab === "worlds") renderInstanceWorlds(body, inst, state.renderSeq);
              else if (state.instanceTab === "backups") renderInstanceBackups(body, inst, state.renderSeq);
              else if (state.instanceTab === "server" && !state.consoleShowPlayit && document.activeElement?.id !== "srv-cmd-inp") {
                renderInstanceServerTab(body, inst, state.renderSeq);
              }
            }
          } else if (((v === "servers" && state.serversPageTab === "hosted") || v === "host-servers") && state.selectedHostedServer && hostedChanged) {
            const dashHost = document.getElementById("srv-hub-dash");
            if (dashHost) renderServerDashboard(dashHost, state.selectedHostedServer, state.renderSeq, null);
          }
        }
      }

      const srvLogBox = document.getElementById("srv-log-box");
      if (srvLogBox && !state.consoleShowPlayit && state.activeServerDashName && hostedRunning.includes(state.activeServerDashName)) {
        const sres = await api().get_hosted_server_logs(state.activeServerDashName);
        if (sres && sres.lines && document.getElementById("srv-log-box") === srvLogBox) {
          const atBottom = srvLogBox.scrollTop + srvLogBox.clientHeight >= srvLogBox.scrollHeight - 24;
          srvLogBox.innerHTML = sres.lines
            .map((l) => `<div class="log-line ${/error|exception|fatal|warn/i.test(l) ? "err" : ""}">${esc(l)}</div>`)
            .join("");
          const lbl = document.getElementById("srv-log-lbl");
          if (lbl) lbl.textContent = `Live Server Console (${sres.lines.length} lines)`;
          if (atBottom) srvLogBox.scrollTop = srvLogBox.scrollHeight;
        }
      }

      if (
        state.route.view === "instance" &&
        state.instanceTab === "logs" &&
        running.includes(state.route.name)
      ) {
        const logBox = document.getElementById("log-box");
        const lbl = document.getElementById("log-status-lbl");
        if (logBox) {
          const lres = await api().get_instance_logs(state.route.name);
          if (lres && lres.lines && document.getElementById("log-box") === logBox) {
            const atBottom = logBox.scrollTop + logBox.clientHeight >= logBox.scrollHeight - 24;
            logBox.innerHTML = lres.lines
              .map((l) => `<div class="log-line ${/error|exception|fatal/i.test(l) ? "err" : ""}">${esc(l)}</div>`)
              .join("");
            if (lbl) lbl.textContent = `${lres.live ? "Live game logs" : "Latest log"} (${lres.lines.length} lines)`;
            if (atBottom) logBox.scrollTop = logBox.scrollHeight;
          }
        }
      }
    }
  } catch (e) {
  } finally {
    state.polling = false;
    pollTimer = setTimeout(pollLoop, 1200);
  }
}

async function initApp() {
  document.getElementById("brand-home").onclick = () => navigate({ view: "home" });
  document.getElementById("win-min").onclick = () => api().win_minimize();
  document.getElementById("win-max").onclick = () => api().win_toggle_maximize();
  document.getElementById("win-close").onclick = () => guardedWindowClose();
  document.getElementById("btn-back").onclick = goBack;
  document.getElementById("btn-fwd").onclick = goForward;
  document.getElementById("btn-rail-create").onclick = () => openCreateModal("step1");
  document.getElementById("btn-rail-settings").onclick = () => openAppSettingsModal("appearance");
  document.getElementById("btn-rail-profile").onclick = () => openAppSettingsModal("profile");
  document.getElementById("task-pill").onclick = toggleTasksPopover;
  document.getElementById("easy-toggle").onclick = toggleEasyMode;
  document.getElementById("running-pill").onclick = toggleRunningPopover;

  document.querySelectorAll(".rail-btn[data-nav]").forEach((btn) => {
    btn.onclick = () => {
      if (btn.dataset.nav === "host-servers" && !isServerCreationAllowed()) {
        showRestrictedServerNotice();
        return;
      }
      navigate({ view: btn.dataset.nav });
    };
  });

  document.addEventListener("click", (e) => {
    const m = document.getElementById("inst-menu");
    if (m) m.classList.add("hidden");
    const ctx = document.getElementById("context-menu");
    if (ctx && !ctx.contains(e.target)) closeContextMenu();
    const pop = document.getElementById("tasks-popover");
    const pill = document.getElementById("task-pill");
    if (state.tasksPopoverOpen && pop && !pop.contains(e.target) && (!pill || !pill.contains(e.target))) {
      closeTasksPopover();
    }
    const rpop = document.getElementById("running-popover");
    const rpill = document.getElementById("running-pill");
    if (state.runningPopoverOpen && rpop && !rpop.contains(e.target) && (!rpill || !rpill.contains(e.target))) {
      closeRunningPopover();
    }
  });

  document.getElementById("content-stage").addEventListener("scroll", closeContextMenu);

  document.addEventListener("contextmenu", (e) => {
    const tag = e.target && e.target.tagName ? e.target.tagName : "";
    if (!["INPUT", "TEXTAREA"].includes(tag)) {
      e.preventDefault();
    }
  });

  document.addEventListener("keydown", (e) => {
    const k = String(e.key || "").toLowerCase();
    if (
      e.key === "F12" ||
      (e.ctrlKey && e.shiftKey && ["i", "j", "c"].includes(k)) ||
      (e.ctrlKey && k === "u")
    ) {
      e.preventDefault();
      return;
    }
    if (e.key === "Escape") {
      const ctx = document.getElementById("context-menu");
      if (ctx && !ctx.classList.contains("hidden")) return closeContextMenu();
      const dlg = document.getElementById("dialog-root");
      if (dlg && !dlg.classList.contains("hidden")) return closeDialog();
      if (state.tasksPopoverOpen) return closeTasksPopover();
      if (state.runningPopoverOpen) return closeRunningPopover();
      const mod = document.getElementById("modal-root");
      if (mod && !mod.classList.contains("hidden")) return closeModal();
      return;
    }
    if (e.key.toLowerCase() === "n" && !["INPUT", "TEXTAREA", "SELECT"].includes(document.activeElement.tagName)) {
      if (
        document.getElementById("modal-root").classList.contains("hidden") &&
        document.getElementById("dialog-root").classList.contains("hidden")
      ) {
        openCreateModal("step1");
      }
    }
  });

  await refreshState();
  navigate({ view: "home" }, true);
  setTimeout(() => ensureMcVersionsLoaded(), 300);
  pollLoop();
  showWhatsNewOnce().then(() => setTimeout(askAutostartOnce, 4000));
  setTimeout(() => safeCall(() => api().pack_check_all(), "Pack check failed").then(() => pollLoop()), 2500);
}

const WHATS_NEW = {
  version: "2.1.0",
  items: [
    ["Older Minecraft versions", "Play 1.12.2, 1.8.9, 1.7.10 and more with mods. When you create an instance, press \"Switch to Forge\"."],
    ["Safer old versions", "Fixed a known security hole (Log4Shell) in Minecraft 1.7 to 1.18, both in the game and in servers."],
    ["Complete rebuild", "New interface, plus a lot of fixes, including the black screen and the missing icon."],
    ["Shared servers", "Anybody can host a server someone else shared with them. It uses your own playit and helps you set it up. Servers are shared through a Discord webhook."],
    ["Join in one click", "Shared servers that are online show up on Home. The launcher updates the modpack and connects you."],
    ["Modpack codes", "Share a modpack by sending a code. Your friends just paste it."],
    ["Modpacks update by themselves", "When the owner publishes changes, everyone who has the pack gets them before playing."],
    ["Undo a mod update", "If an update breaks the game, open the instance and press \"Undo last update\"."],
    ["Automatic world backups", "When you close the game, the worlds you played are saved. The last 3 copies are in the Worlds tab."],
    ["And more", "You can cancel downloads, and if a modpack has files that can't be downloaded you'll see which ones."]
  ]
};

async function showWhatsNewOnce() {
  const version = (state.sysInfo || {}).launcher_version;
  if (!version || !state.settings || state.settings.last_seen_version === version) return;
  const firstRun = !state.settings.last_seen_version && !state.instances.length;
  await safeCall(() => api().save_settings({ last_seen_version: version }), "Save failed");
  if (firstRun || WHATS_NEW.version !== version) return;
  await new Promise((resolve) => {
    const root = document.getElementById("dialog-root");
    const close = () => {
      closeDialog();
      resolve();
    };
    root.classList.remove("hidden");
    root.innerHTML = `
      <div class="modal-box" style="max-width:520px;">
        <div class="modal-header">
          <h2>What's new in ${esc(version)}</h2>
          <button class="icon-circle-btn" id="dlg-x" aria-label="Close">✕</button>
        </div>
        <div class="modal-body" style="display:flex;flex-direction:column;gap:14px;">
          ${WHATS_NEW.items
            .map(([title, text]) => `<div><strong style="font-size:13.5px;">${esc(title)}</strong><div style="font-size:13px;color:var(--text-secondary);line-height:1.45;margin-top:2px;">${esc(text)}</div></div>`)
            .join("")}
        </div>
        <div class="modal-footer">
          <button class="btn btn-primary" id="dlg-ok">Got it</button>
        </div>
      </div>
    `;
    root.onclick = (e) => {
      if (e.target === root) close();
    };
    document.getElementById("dlg-x").onclick = close;
    document.getElementById("dlg-ok").onclick = close;
  });
}

async function askAutostartOnce() {
  if (state.settings.autostart_asked) return;
  const a = await safeCall(() => api().get_autostart(), "Status failed");
  if (!a || !a.supported) return;
  if (!document.getElementById("dialog-root").classList.contains("hidden")) return setTimeout(askAutostartOnce, 5000);
  const ok = await confirmModal({
    title: "Start with Windows?",
    message: "Open the launcher hidden in the tray when you turn on the PC? You can change this later in Settings → Troubleshooting.",
    confirmLabel: "Yes, start with Windows",
    danger: false
  });
  const res = await safeCall(() => api().save_settings({ autostart_asked: true }), "Save failed");
  if (res) state.settings = res;
  if (ok) await safeCall(() => api().set_autostart(true), "Could not enable");
}

if (window.pywebview && window.pywebview.api) {
  initApp();
} else {
  window.addEventListener("pywebviewready", initApp);
}
