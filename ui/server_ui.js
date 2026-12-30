const AIKAR_FLAGS =
  "-XX:+UseG1GC -XX:+ParallelRefProcEnabled -XX:MaxGCPauseMillis=200 -XX:+UnlockExperimentalVMOptions -XX:+DisableExplicitGC -XX:+AlwaysPreTouch -XX:G1NewSizePercent=30 -XX:G1MaxNewSizePercent=40 -XX:G1HeapRegionSize=8M -XX:G1ReservePercent=20 -XX:G1HeapWastePercent=5 -XX:G1MixedGCCountTarget=4 -XX:InitiatingHeapOccupancyPercent=15 -XX:G1MixedGCLiveThresholdPercent=90 -XX:G1RSetUpdatingPauseTimePercent=5 -XX:SurvivorRatio=32 -XX:+PerfDisableSharedMem -XX:MaxTenuringThreshold=1";

function renderServerInstallingCard(container, pending) {
  container.innerHTML = `
    <div id="srv-install-card" class="card" style="text-align:center;padding:34px 20px;">
      <div style="display:flex;justify-content:center;margin-bottom:14px;">
        <div class="spinner" style="width:28px;height:28px;border-width:3px;"></div>
      </div>
      <h3 style="margin-bottom:6px;">Installing server "${esc(pending.name)}"...</h3>
      <div id="srv-inst-status" style="font-size:13px;color:var(--text-secondary);margin-bottom:14px;">Preparing server files and filtering client mods...</div>
      <div class="task-bar-track" style="max-width:380px;margin:0 auto 8px;height:8px;">
        <div id="srv-inst-bar" class="task-bar-fill" style="width:10%;"></div>
      </div>
      <div id="srv-inst-pct" style="font-size:12px;color:var(--text-muted);">10%</div>
    </div>
  `;
}

async function renderInstanceServerTab(body, inst, seq) {
  if (typeof isServerCreationAllowed === "function" && !isServerCreationAllowed()) {
    body.innerHTML = `<div class="empty-state"><h3>Restricted</h3>Function is currently restricted to a few users</div>`;
    showRestrictedServerNotice();
    return;
  }
  if (state.pendingServerInstall && state.pendingServerInstall.linkedInstance === inst.name) {
    renderServerInstallingCard(body, state.pendingServerInstall);
    return;
  }
  body.innerHTML = `<div style="color:var(--text-secondary);font-size:13px;">Loading hosted servers...</div>`;
  const list = (await safeCall(() => api().list_hosted_servers(inst.name), "Failed to load hosted servers")) || [];
  if (seq !== state.renderSeq || !body.isConnected) return;
  if (state.pendingServerInstall && state.pendingServerInstall.linkedInstance === inst.name) {
    renderServerInstallingCard(body, state.pendingServerInstall);
    return;
  }

  if (state.createServerForInstance === inst.name) {
    state.createServerForInstance = null;
    await renderCreateServerWizard(body, inst, seq, list.length > 0);
    return;
  }

  if (list.length === 0) {
    await renderCreateServerWizard(body, inst, seq, false);
    return;
  }

  let selected = state.selectedHostedServer;
  if (!selected || !list.some((s) => s.name === selected)) {
    selected = list[0].name;
    state.selectedHostedServer = selected;
  }

  body.innerHTML = `
    <div style="display:flex;align-items:center;justify-content:space-between;gap:10px;margin-bottom:12px;flex-wrap:wrap;">
      <div class="pill-group" style="margin-bottom:0;">
        ${list.map((s) => `<button class="pill-tab solid ${s.name === selected ? "active" : ""}" data-picksrv="${esc(s.name)}">${s.running ? `<span class="status-dot ok"></span>` : ""}${esc(s.name)}</button>`).join("")}
      </div>
      <button id="srv-new-for-inst" class="btn btn-primary btn-sm">+ Create another server</button>
    </div>
    <div id="srv-dash-host"></div>
  `;

  body.querySelectorAll("[data-picksrv]").forEach((b) => {
    b.onclick = () => {
      state.selectedHostedServer = b.dataset.picksrv;
      renderInstanceServerTab(body, inst, state.renderSeq);
    };
  });
  document.getElementById("srv-new-for-inst").onclick = () => {
    state.createServerForInstance = inst.name;
    renderInstanceServerTab(body, inst, state.renderSeq);
  };

  await renderServerDashboard(document.getElementById("srv-dash-host"), selected, seq, inst);
}

async function renderHostedServersHub(container, seq) {
  if (typeof isServerCreationAllowed === "function" && !isServerCreationAllowed()) {
    container.innerHTML = `<div class="empty-state"><h3>Restricted</h3>Function is currently restricted to a few users</div>`;
    showRestrictedServerNotice();
    return;
  }
  if (state.pendingServerInstall) {
    renderServerInstallingCard(container, state.pendingServerInstall);
    return;
  }
  const all = (await safeCall(() => api().list_hosted_servers(null), "Failed to load hosted servers")) || [];
  if (seq !== state.renderSeq || !container.isConnected) return;
  if (state.pendingServerInstall) {
    renderServerInstallingCard(container, state.pendingServerInstall);
    return;
  }

  if (state.selectedHostedServer && all.some((s) => s.name === state.selectedHostedServer)) {
    container.innerHTML = `
      <div style="margin-bottom:10px;">
        <button id="hub-back-list" class="btn btn-secondary btn-sm">← All Hosted Servers</button>
      </div>
      <div id="srv-hub-dash"></div>
    `;
    document.getElementById("hub-back-list").onclick = () => {
      state.selectedHostedServer = null;
      renderHostedServersHub(container, state.renderSeq);
    };
    await renderServerDashboard(document.getElementById("srv-hub-dash"), state.selectedHostedServer, seq, null);
    return;
  }

  if (state.createServerHub) {
    state.createServerHub = false;
    await renderCreateServerWizard(container, null, seq, true);
    return;
  }

  container.innerHTML = `
    <div class="card" style="display:flex;align-items:center;justify-content:space-between;gap:12px;margin-bottom:14px;">
      <div>
        <div style="font-weight:600;font-size:15px;">Host Your Own Minecraft Server</div>
        <div style="font-size:12.5px;color:var(--text-secondary);">Create a configurable Vanilla, Paper, Fabric, Forge, NeoForge, or Quilt server with client-mod filtering and playit.gg tunneling.</div>
      </div>
      <button id="hub-create-srv" class="btn btn-primary">+ Create Server</button>
    </div>
    <div id="hub-srv-list"></div>
  `;

  document.getElementById("hub-create-srv").onclick = () => {
    state.createServerHub = true;
    renderHostedServersHub(container, state.renderSeq);
  };

  const listEl = document.getElementById("hub-srv-list");
  if (!all.length) {
    listEl.innerHTML = `<div class="empty-state"><h3>No hosted servers yet</h3>Click "+ Create Server" above or open any instance's Server tab to create one with synced mods.</div>`;
    return;
  }

  listEl.innerHTML = all
    .map(
      (s) => `
    <div class="content-row server-card">
      <div class="content-info">
        <div class="content-name"><span class="status-dot ${s.running ? "ok" : ""}"></span>${esc(s.name)}</div>
        <div class="content-sub">${esc(s.loader)} ${esc(s.mc_version)} · Port ${esc(s.port)} · ${(s.memory_mb / 1024).toFixed(1)} GB RAM${s.linked_instance ? ` · Linked: ${esc(s.linked_instance)} (${s.synced_count} mods synced, ${s.skipped_count} client skipped)` : ""}</div>
      </div>
      <div class="content-actions">
        ${
          s.running
            ? `<button class="btn btn-danger btn-sm hsrv-stop" data-name="${esc(s.name)}">Stop</button>`
            : `<button class="btn btn-primary btn-sm hsrv-start" data-name="${esc(s.name)}">▶ Start</button>`
        }
        <button class="btn btn-secondary btn-sm hsrv-open" data-name="${esc(s.name)}">Manage</button>
      </div>
    </div>`
    )
    .join("");

  listEl.querySelectorAll(".hsrv-open").forEach((b) => {
    b.onclick = () => {
      state.selectedHostedServer = b.dataset.name;
      renderHostedServersHub(container, state.renderSeq);
    };
  });
  listEl.querySelectorAll(".hsrv-start").forEach((b) => {
    b.onclick = () =>
      withBusyButton(b, async () => {
        const res = await safeCall(() => api().start_hosted_server(b.dataset.name), "Start failed");
        if (res && res.ok) {
          toast(`Starting server ${b.dataset.name}...`);
          renderHostedServersHub(container, state.renderSeq);
        } else if (res) toast(res.error || "Start failed", true);
      });
  });
  listEl.querySelectorAll(".hsrv-stop").forEach((b) => {
    b.onclick = () =>
      withBusyButton(b, async () => {
        const res = await safeCall(() => api().stop_hosted_server(b.dataset.name, false), "Stop failed");
        if (res && res.ok) {
          toast(`Stopping ${b.dataset.name}...`);
          renderHostedServersHub(container, state.renderSeq);
        }
      });
  });
}

async function renderCreateServerWizard(container, linkedInst, seq, showBack) {
  if (typeof isServerCreationAllowed === "function" && !isServerCreationAllowed()) {
    container.innerHTML = `<div class="empty-state"><h3>Restricted</h3>Function is currently restricted to a few users</div>`;
    showRestrictedServerNotice();
    return;
  }
  const defaultInst = linkedInst || state.instances[0] || null;
  let chosenInstName = linkedInst ? linkedInst.name : "";
  const getChosenInst = () => state.instances.find((i) => i.name === chosenInstName) || null;
  const sysRam = state.sysInfo.ram_total_mb || 16384;
  const defRam = Math.min(8192, Math.max(2048, state.settings.memory_mb || 4096));
  const baseVer = (linkedInst && linkedInst.mc_version) || (defaultInst && defaultInst.mc_version) || "1.20.1";
  const baseLoader = (linkedInst && linkedInst.loader) || "fabric";
  const versList = state.mcVersions.length ? state.mcVersions.slice(0, 60) : FALLBACK_MC_VERSIONS;
  const verOptions = versList.includes(baseVer) ? versList : [baseVer, ...versList];

  container.innerHTML = `
    <div class="card">
      <div style="display:flex;align-items:center;justify-content:space-between;gap:10px;margin-bottom:14px;">
        <div>
          <h3 style="margin:0;">Create Configurable Server</h3>
          <div style="font-size:12.5px;color:var(--text-secondary);">Auto-downloads server core, skips client-only mods so it won't crash, configures properties, and connects playit.gg.</div>
        </div>
        ${showBack ? `<button id="cw-cancel" class="btn btn-secondary btn-sm">← Back</button>` : ""}
      </div>

      <div class="adv-grid">
        <div class="setting-block">
          <h4>Server Name</h4>
          <input id="cw-name" class="input" value="${esc(linkedInst ? `${linkedInst.name} Server` : "My Minecraft Server")}" />
        </div>
        <div class="setting-block">
          <h4>Link Instance (Mods & Worlds)</h4>
          <select id="cw-inst" class="select">
            <option value="">Standalone (No linked instance)</option>
            ${state.instances.map((i) => `<option value="${esc(i.name)}" ${chosenInstName === i.name ? "selected" : ""}>${esc(i.name)} (${esc(i.loader)} ${esc(i.mc_version)})</option>`).join("")}
          </select>
        </div>
        <div class="setting-block">
          <h4>Server Core / Loader</h4>
          <select id="cw-loader" class="select">
            ${[
              { id: "fabric", label: "Fabric (Modded)" },
              { id: "forge", label: "Forge (Modded)" },
              { id: "neoforge", label: "NeoForge (Modded)" },
              { id: "quilt", label: "Quilt (Modded)" },
              { id: "paper", label: "Paper (Plugins + High Performance)" },
              { id: "vanilla", label: "Vanilla Official" }
            ]
              .map((l) => `<option value="${l.id}" ${baseLoader === l.id ? "selected" : ""}>${l.label}</option>`)
              .join("")}
          </select>
        </div>
        <div class="setting-block">
          <h4>Minecraft Version</h4>
          <select id="cw-ver" class="select">
            ${verOptions.map((v) => `<option value="${esc(v)}" ${v === baseVer ? "selected" : ""}>${esc(v)}</option>`).join("")}
          </select>
        </div>
        <div class="setting-block">
          <h4>MOTD</h4>
          <input id="cw-motd" class="input" value="${esc(linkedInst ? `${linkedInst.name} · Daniel's Launcher` : "A Daniel's Launcher Minecraft Server")}" />
        </div>
        <div class="setting-block">
          <h4>Server Port</h4>
          <input id="cw-port" type="number" class="input" value="25565" />
        </div>
        <div class="setting-block">
          <h4>Gamemode</h4>
          <select id="cw-gm" class="select">
            <option value="survival">Survival</option>
            <option value="creative">Creative</option>
            <option value="adventure">Adventure</option>
            <option value="spectator">Spectator</option>
          </select>
        </div>
        <div class="setting-block">
          <h4>Difficulty</h4>
          <select id="cw-diff" class="select">
            <option value="peaceful">Peaceful</option>
            <option value="easy">Easy</option>
            <option value="normal" selected>Normal</option>
            <option value="hard">Hard</option>
          </select>
        </div>
      </div>

      <div class="setting-block">
        <h4>Server RAM: <strong id="cw-ram-lbl">${(defRam / 1024).toFixed(1)} GB (${defRam} MB)</strong></h4>
        <div class="ram-slider-row">
          <span style="font-size:12px;color:var(--text-secondary);">1 GB</span>
          <div class="ram-track-wrap"><input id="cw-ram" type="range" class="ram-range" min="1024" max="${Math.min(16384, sysRam)}" step="512" value="${defRam}" /></div>
          <span style="font-size:12px;color:var(--text-secondary);">${Math.min(16, state.sysInfo.ram_total_gb)} GB</span>
        </div>
      </div>

      <div class="setting-row-between">
        <div><h4>Sync Mods from Instance (Auto-skip Client Mods)</h4><div style="font-size:12px;color:var(--text-secondary);">Filters out Sodium, Iris, ModMenu, OptiFine, Zoom, etc. automatically so the server won't crash.</div></div>
        <div style="display:flex;align-items:center;gap:8px;">
          <button id="cw-preview-mods" class="btn btn-secondary btn-sm">Preview Mods</button>
          <button id="cw-sync" class="toggle on"></button>
        </div>
      </div>

      <div id="cw-mod-preview" class="hidden" style="margin-bottom:14px;"></div>

      <div class="setting-row-between" id="cw-world-row" style="${chosenInstName ? "" : "display:none;"}">
        <div><h4>Copy Singleplayer World to Server (Optional)</h4><div style="font-size:12px;color:var(--text-secondary);">Start with one of your existing worlds from this instance.</div></div>
        <select id="cw-world" class="select" style="width:210px;"><option value="">Generate fresh world</option></select>
      </div>

      <div class="setting-row-between">
        <div><h4>Cracked / Offline Mode Allowed</h4><div style="font-size:12px;color:var(--text-secondary);">Sets <code>online-mode=false</code> so offline & friend accounts can join.</div></div>
        <button id="cw-offline" class="toggle on"></button>
      </div>

      <div class="setting-row-between">
        <div><h4>Auto-start Playit.gg Tunnel</h4><div style="font-size:12px;color:var(--text-secondary);">Automatically start playit.gg whenever you boot this server.</div></div>
        <button id="cw-playit" class="toggle on"></button>
      </div>

      <div class="setting-row-between" style="border-bottom:none;margin-bottom:4px;">
        <div><h4>Accept Minecraft EULA</h4><div style="font-size:12px;color:var(--text-secondary);">Required to run a Minecraft server (<code>eula=true</code>).</div></div>
        <button id="cw-eula" class="toggle on"></button>
      </div>

      <div style="display:flex;justify-content:flex-end;gap:10px;margin-top:12px;">
        <button id="cw-create" class="btn btn-primary">Create & Install Server</button>
      </div>
    </div>
  `;

  if (showBack && document.getElementById("cw-cancel")) {
    document.getElementById("cw-cancel").onclick = () => {
      if (linkedInst) renderInstanceServerTab(container, linkedInst, state.renderSeq);
      else renderHostedServersHub(container, state.renderSeq);
    };
  }

  ["cw-sync", "cw-offline", "cw-playit", "cw-eula"].forEach((id) => {
    document.getElementById(id).onclick = (e) => e.currentTarget.classList.toggle("on");
  });

  const ramEl = document.getElementById("cw-ram");
  ramEl.oninput = () => {
    const v = Number(ramEl.value);
    document.getElementById("cw-ram-lbl").textContent = `${(v / 1024).toFixed(1)} GB (${v} MB)`;
  };

  const refreshWorldDropdown = async () => {
    const wRow = document.getElementById("cw-world-row");
    const wSel = document.getElementById("cw-world");
    if (!chosenInstName) {
      wRow.style.display = "none";
      return;
    }
    wRow.style.display = "flex";
    const worlds = (await safeCall(() => api().list_instance_worlds(chosenInstName), "Failed to list worlds")) || [];
    if (!wSel.isConnected) return;
    wSel.innerHTML =
      `<option value="">Generate fresh world</option>` +
      worlds.map((w) => `<option value="${esc(w.name)}">${esc(w.name)}</option>`).join("");
  };
  refreshWorldDropdown();

  document.getElementById("cw-inst").onchange = (e) => {
    chosenInstName = e.target.value;
    const ci = getChosenInst();
    if (ci) {
      document.getElementById("cw-loader").value = ci.loader === "vanilla" ? "fabric" : ci.loader;
      const vs = document.getElementById("cw-ver");
      if ([...vs.options].some((o) => o.value === ci.mc_version)) vs.value = ci.mc_version;
    }
    refreshWorldDropdown();
  };

  document.getElementById("cw-preview-mods").onclick = () =>
    withBusyButton(document.getElementById("cw-preview-mods"), async () => {
      if (!chosenInstName) return toast("Select a linked instance first", true);
      const prevBox = document.getElementById("cw-mod-preview");
      prevBox.classList.remove("hidden");
      prevBox.innerHTML = `<div class="settings-box">Analyzing mods (JAR metadata + Modrinth API)...</div>`;
      const res = await safeCall(() => api().preview_instance_server_mods(chosenInstName), "Analysis failed");
      if (!res || !prevBox.isConnected) return;
      const clientList = res.mods.filter((m) => m.client_only);
      const serverList = res.mods.filter((m) => !m.client_only);
      prevBox.innerHTML = `
        <div class="settings-box">
          <div style="display:flex;justify-content:space-between;margin-bottom:8px;">
            <strong>Mod Compatibility Check (${res.total} mods)</strong>
            <span style="font-size:12px;"><span style="color:var(--accent);">✓ ${res.server_count} Server-safe</span> · <span style="color:var(--warning);">✕ ${res.client_count} Client-only skipped</span></span>
          </div>
          <div style="max-height:170px;overflow-y:auto;display:flex;flex-direction:column;gap:4px;">
            ${clientList.map((m) => `<div style="font-size:12px;display:flex;justify-content:space-between;"><span>${esc(m.mod_name)}</span><span style="color:var(--warning);">${esc(m.reason)}</span></div>`).join("")}
            ${serverList.map((m) => `<div style="font-size:12px;display:flex;justify-content:space-between;"><span>${esc(m.mod_name)}</span><span style="color:var(--text-muted);">${esc(m.reason)}</span></div>`).join("")}
          </div>
        </div>
      `;
    });

  document.getElementById("cw-create").onclick = () =>
    withBusyButton(document.getElementById("cw-create"), async () => {
      const name = document.getElementById("cw-name").value.trim();
      if (!name) return toast("Enter a server name", true);
      if (!document.getElementById("cw-eula").classList.contains("on")) {
        return toast("You must accept the Minecraft EULA to run a server", true);
      }
      const res = await safeCall(
        () =>
          api().create_hosted_server({
            name,
            linked_instance: chosenInstName,
            loader: document.getElementById("cw-loader").value,
            mc_version: document.getElementById("cw-ver").value,
            memory_mb: Number(document.getElementById("cw-ram").value),
            sync_mods: document.getElementById("cw-sync").classList.contains("on"),
            copy_world: document.getElementById("cw-world").value,
            accept_eula: true,
            auto_playit: document.getElementById("cw-playit").classList.contains("on"),
            properties: {
              motd: document.getElementById("cw-motd").value.trim(),
              "server-port": document.getElementById("cw-port").value.trim() || "25565",
              gamemode: document.getElementById("cw-gm").value,
              difficulty: document.getElementById("cw-diff").value,
              "online-mode": document.getElementById("cw-offline").classList.contains("on") ? "false" : "true"
            }
          }),
        "Failed to create server"
      );
      if (res && res.ok) {
        state.selectedHostedServer = res.name;
        state.serverDashTab = "console";
        state.pendingServerInstall = { name: res.name, taskId: res.task_id, linkedInstance: chosenInstName };
        renderServerInstallingCard(container, state.pendingServerInstall);
        toast(`Creating server "${res.name}"...`);
        pollLoop();
      } else if (res) {
        toast(res.error || "Failed", true);
      }
    });
}

async function renderServerDashboard(container, serverName, seq, linkedInst) {
  const srv = await safeCall(() => api().get_hosted_server(serverName), "Failed to load server");
  if (seq !== state.renderSeq || !container.isConnected) return;
  if (!srv) {
    container.innerHTML = `<div class="empty-state"><h3>Server not found</h3></div>`;
    return;
  }

  state.activeServerDashName = srv.name;
  const subTab = state.serverDashTab || "console";
  const playit = (await safeCall(() => api().get_playit_status(false), "Playit status failed")) || {
    installed: false,
    running: false,
    tunnels: [],
    claim_url: "",
    logs: []
  };
  if (seq !== state.renderSeq || !container.isConnected) return;

  const p = srv.properties || {};
  const srvPort = String(p["server-port"] || "25565");
  const mcTunnel =
    playit.tunnels.find((t) => String(t.local_port) === srvPort && t.public_address) ||
    playit.tunnels.find((t) => t.tunnel_type === "minecraft-java" && t.public_address) ||
    playit.tunnels[0] ||
    null;

  const syncMods = (srv.sync_report && srv.sync_report.mods) || [];
  const syncedC = syncMods.filter((m) => m.included).length;
  const skippedC = syncMods.length - syncedC;

  container.innerHTML = `
    <div class="detail-header" style="margin-bottom:12px;">
      <div class="detail-left">
        <div class="inst-avatar" style="background:linear-gradient(135deg,#1bd96a,#059669);">${esc(srv.name[0].toUpperCase())}</div>
        <div style="min-width:0;">
          <div class="detail-title" style="display:flex;align-items:center;gap:8px;">
            <span>${esc(srv.name)}</span>
            <span class="tag" style="color:${srv.running ? "var(--accent)" : "var(--text-muted)"};border-color:${srv.running ? "var(--accent)" : "var(--border)"};">${srv.running ? "● Online" : "○ Offline"}</span>
          </div>
          <div class="detail-sub">${esc(srv.loader)} ${esc(srv.mc_version)} · Port ${esc(srvPort)} · ${(srv.memory_mb / 1024).toFixed(1)} GB RAM${srv.linked_instance ? ` · Linked: ${esc(srv.linked_instance)}` : ""}</div>
        </div>
      </div>
      <div class="detail-actions">
        ${
          srv.running
            ? `<button id="sd-stop" class="btn btn-danger">■ Stop</button>
               <button id="sd-kill" class="btn btn-secondary btn-sm" title="Force kill process">Kill</button>`
            : `<button id="sd-start" class="btn btn-primary">▶ Start Server</button>`
        }
        ${srv.linked_instance && !["vanilla", "paper"].includes(srv.loader) ? `<button id="sd-sync" class="btn btn-secondary btn-sm">Sync Mods</button>` : ""}
        <button id="sd-folder" class="btn btn-secondary btn-sm">Folder</button>
        <button id="sd-del" class="btn btn-danger btn-sm" title="Delete server" aria-label="Delete server">${TRASH_ICON_SVG}</button>
      </div>
    </div>

    <div class="playit-card">
      <div style="display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap;">
        <div style="display:flex;align-items:center;gap:10px;min-width:0;">
          <span class="playit-badge ${playit.running ? "on" : ""}">Playit.gg · ${playit.installed ? (playit.running ? "Tunnel Active" : "Ready") : "Not Installed"}</span>
          ${
            mcTunnel && mcTunnel.public_address
              ? `<span style="font-family:Consolas,monospace;font-weight:600;font-size:13px;color:var(--accent);">${esc(mcTunnel.public_address)}</span>`
              : `<span style="font-size:12px;color:var(--text-secondary);">Public tunnel without port forwarding</span>`
          }
        </div>
        <div style="display:flex;gap:6px;flex-wrap:wrap;">
          ${
            !["ready", "stopped"].includes(playit.stage)
              ? `<button id="pl-setup" class="btn btn-primary btn-sm">Set up playit</button>`
              : `
            ${
              playit.running
                ? `<button id="pl-stop" class="btn btn-danger btn-sm">■ Stop Tunnel</button>`
                : `<button id="pl-start" class="btn btn-primary btn-sm">▶ Start Playit.gg</button>`
            }
            ${mcTunnel && mcTunnel.public_address ? `<button id="pl-copy" class="btn btn-secondary btn-sm">Copy IP</button>` : ""}
            ${mcTunnel && mcTunnel.public_address && srv.linked_instance ? `<button id="pl-add-inst" class="btn btn-secondary btn-sm">+ Add IP to ${esc(srv.linked_instance)}</button>` : ""}
            ${!mcTunnel ? `<button id="pl-mk-tunnel" class="btn btn-secondary btn-sm">+ Create MC Tunnel</button>` : ""}
            <button id="pl-refresh" class="btn btn-secondary btn-sm">↻</button>
            <button id="pl-web" class="btn btn-secondary btn-sm">Dashboard ↗</button>
          `
          }
        </div>
      </div>
      ${
        playit.tunnels.length > 1
          ? `<div style="margin-top:8px;display:flex;gap:6px;flex-wrap:wrap;">
              ${playit.tunnels
                .map(
                  (t) => `<span class="tag" style="cursor:pointer;" data-copy-tun="${esc(t.public_address)}">${esc(t.name)}: ${esc(t.public_address)} (:${t.local_port})</span>`
                )
                .join("")}
            </div>`
          : ""
      }
    </div>

    <div class="pill-group" style="margin-top:12px;">
      <button class="pill-tab solid ${subTab === "console" ? "active" : ""}" data-sdtab="console">Console</button>
      <button class="pill-tab solid ${subTab === "settings" ? "active" : ""}" data-sdtab="settings">Settings &amp; Advanced</button>
      ${srv.linked_instance && !["vanilla", "paper"].includes(srv.loader) ? `<button class="pill-tab solid ${subTab === "mods" ? "active" : ""}" data-sdtab="mods">Mods (${syncedC} / ${syncMods.length})</button>` : ""}
      <button class="pill-tab solid ${subTab === "worlds" ? "active" : ""}" data-sdtab="worlds">World &amp; Players</button>
      <button class="pill-tab solid ${subTab === "share" ? "active" : ""}" data-sdtab="share">Share with friends</button>
    </div>

    <div id="sd-body"></div>
  `;

  if (srv.running) {
    document.getElementById("sd-stop").onclick = () =>
      withBusyButton(document.getElementById("sd-stop"), async () => {
        await safeCall(() => api().stop_hosted_server(srv.name, false), "Stop failed");
        toast(`Sent stop command to ${srv.name}...`);
      });
    document.getElementById("sd-kill").onclick = async () => {
      const ok = await confirmModal({ title: "Force kill server", message: `Force kill "${srv.name}"? Unsaved world chunks could be lost.`, confirmLabel: "Force Kill" });
      if (!ok) return;
      await safeCall(() => api().stop_hosted_server(srv.name, true), "Kill failed");
      renderServerDashboard(container, srv.name, state.renderSeq, linkedInst);
    };
  } else {
    document.getElementById("sd-start").onclick = () =>
      withBusyButton(document.getElementById("sd-start"), async () => {
        const res = await safeCall(() => api().start_hosted_server(srv.name), "Start failed");
        if (res && res.ok) {
          toast(`Starting ${srv.name}...`);
          renderServerDashboard(container, srv.name, state.renderSeq, linkedInst);
        } else if (res) toast(res.error || "Start failed", true);
      });
  }

  const syncBtn = document.getElementById("sd-sync");
  if (syncBtn) {
    syncBtn.onclick = () =>
      withBusyButton(syncBtn, async () => {
        const res = await safeCall(() => api().sync_hosted_server_mods(srv.name), "Sync failed");
        if (res && res.ok) {
          toast(`Syncing mods from ${srv.linked_instance}...`);
          pollLoop();
        } else if (res) toast(res.error || "Sync failed", true);
      });
  }
  document.getElementById("sd-folder").onclick = () => safeCall(() => api().open_hosted_server_folder(srv.name), "Open failed");
  document.getElementById("sd-del").onclick = async () => {
    const ok = await confirmModal({ title: "Delete hosted server", message: `Delete "${srv.name}" and its world files permanently?`, confirmLabel: "Delete server" });
    if (!ok) return;
    const res = await safeCall(() => api().delete_hosted_server(srv.name), "Delete failed");
    if (res && res.ok) {
      toast(`Deleted server ${srv.name}`);
      state.selectedHostedServer = null;
      if (linkedInst) renderInstanceServerTab(container.parentElement || container, linkedInst, state.renderSeq);
      else renderHostedServersHub(container.parentElement || container, state.renderSeq);
    } else if (res) toast(res.error || "Delete failed", true);
  };

  if (document.getElementById("pl-download")) {
    document.getElementById("pl-download").onclick = () =>
      withBusyButton(document.getElementById("pl-download"), async () => {
        const res = await safeCall(() => api().download_playit(), "Download failed");
        if (res && res.ok) {
          toast("Downloading Playit.gg agent...");
          pollLoop();
        }
      });
  }
  if (document.getElementById("pl-start")) {
    document.getElementById("pl-start").onclick = () =>
      withBusyButton(document.getElementById("pl-start"), async () => {
        const res = await safeCall(() => api().start_playit(), "Start failed");
        if (res && res.ok) {
          toast("Playit.gg tunnel starting...");
          setTimeout(() => renderServerDashboard(container, srv.name, state.renderSeq, linkedInst), 1000);
        }
      });
  }
  if (document.getElementById("pl-stop")) {
    document.getElementById("pl-stop").onclick = () =>
      withBusyButton(document.getElementById("pl-stop"), async () => {
        await safeCall(() => api().stop_playit(), "Stop failed");
        renderServerDashboard(container, srv.name, state.renderSeq, linkedInst);
      });
  }
  if (document.getElementById("pl-copy") && mcTunnel) {
    document.getElementById("pl-copy").onclick = async () => {
      const ok = await copyText(mcTunnel.public_address);
      toast(ok ? `Copied ${mcTunnel.public_address}` : "Copy failed", !ok);
    };
  }
  if (document.getElementById("pl-add-inst") && mcTunnel && srv.linked_instance) {
    document.getElementById("pl-add-inst").onclick = async () => {
      const res = await safeCall(() => api().add_instance_server(srv.linked_instance, srv.name, mcTunnel.public_address), "Failed to add server");
      if (res && res.ok) toast(`Added ${mcTunnel.public_address} to ${srv.linked_instance}`);
    };
  }
  if (document.getElementById("pl-mk-tunnel")) {
    document.getElementById("pl-mk-tunnel").onclick = () =>
      withBusyButton(document.getElementById("pl-mk-tunnel"), async () => {
        const res = await safeCall(() => api().create_playit_mc_tunnel(srv.name), "Tunnel creation failed");
        if (res && res.ok) {
          toast("Minecraft Java tunnel created!");
          renderServerDashboard(container, srv.name, state.renderSeq, linkedInst);
        } else if (res) toast(res.error || "Failed", true);
      });
  }
  if (document.getElementById("pl-refresh")) {
    document.getElementById("pl-refresh").onclick = () =>
      withBusyButton(document.getElementById("pl-refresh"), async () => {
        await safeCall(() => api().get_playit_status(true), "Refresh failed");
        renderServerDashboard(container, srv.name, state.renderSeq, linkedInst);
      });
  }
  if (document.getElementById("pl-web")) {
    document.getElementById("pl-web").onclick = () => api().open_external_url("https://playit.gg/account/agents");
  }
  if (document.getElementById("pl-setup")) {
    document.getElementById("pl-setup").onclick = async () => {
      await playitSetupDialog();
      renderServerDashboard(container, srv.name, state.renderSeq, linkedInst);
    };
  }
  if (document.getElementById("pl-claim") && playit.claim_url) {
    document.getElementById("pl-claim").onclick = () => api().open_external_url(playit.claim_url);
  }
  container.querySelectorAll("[data-copy-tun]").forEach((el) => {
    el.onclick = async () => {
      await copyText(el.dataset.copyTun);
      toast(`Copied ${el.dataset.copyTun}`);
    };
  });

  const sdBody = document.getElementById("sd-body");
  container.querySelectorAll("[data-sdtab]").forEach((b) => {
    b.onclick = () => {
      state.serverDashTab = b.dataset.sdtab;
      container.querySelectorAll("[data-sdtab]").forEach((t) => t.classList.toggle("active", t.dataset.sdtab === state.serverDashTab));
      renderSubTab();
    };
  });

  const renderSubTab = async () => {
    const tab = state.serverDashTab || "console";
    if (tab === "console") {
      const logRes = (await safeCall(() => api().get_hosted_server_logs(srv.name), "Failed to load logs")) || { lines: [], running: false };
      if (seq !== state.renderSeq || !sdBody.isConnected) return;
      const showingPlayit = Boolean(state.consoleShowPlayit);
      const lines = showingPlayit ? playit.logs || [] : logRes.lines || [];
      const user = esc(state.settings.username || "Player");
      sdBody.innerHTML = `
        <div class="content-toolbar">
          <span id="srv-log-lbl" style="font-size:12.5px;color:var(--text-secondary);flex:1;">${showingPlayit ? "Playit.gg Agent Logs" : srv.running ? "Live Server Console" : "Latest Server Log"} (${lines.length} lines)</span>
          <button id="srv-toggle-pl-log" class="btn btn-secondary btn-sm">${showingPlayit ? "Show MC Console" : "Show Playit Logs"}</button>
          <button id="srv-log-copy" class="btn btn-secondary btn-sm">Copy</button>
        </div>
        <div id="srv-log-box" class="log-box" style="height:320px;" data-srv="${esc(srv.name)}">${lines.length ? lines.map((l) => `<div class="log-line ${/error|exception|fatal|warn/i.test(l) ? "err" : ""}">${esc(l)}</div>`).join("") : "No console output yet. Click Start Server to boot."}</div>
        <div class="console-input-row">
          <input id="srv-cmd-inp" class="input" placeholder="Enter server command (e.g. op ${user}, say hello, list)..." ${srv.running ? "" : "disabled"} />
          <button id="srv-cmd-send" class="btn btn-primary" ${srv.running ? "" : "disabled"}>Send</button>
        </div>
        <div class="quick-cmd-row">
          ${[
            { cmd: "list", lbl: "list" },
            { cmd: "save-all", lbl: "save-all" },
            { cmd: `op ${state.settings.username || "Player"}`, lbl: `op ${state.settings.username || "Player"}` },
            { cmd: "time set day", lbl: "time set day" },
            { cmd: "weather clear", lbl: "weather clear" }
          ]
            .map((q) => `<button class="btn btn-secondary btn-sm srv-qcmd" data-cmd="${esc(q.cmd)}" ${srv.running ? "" : "disabled"}>/${esc(q.lbl)}</button>`)
            .join("")}
        </div>
      `;
      const lbox = document.getElementById("srv-log-box");
      lbox.scrollTop = lbox.scrollHeight;
      document.getElementById("srv-toggle-pl-log").onclick = () => {
        state.consoleShowPlayit = !state.consoleShowPlayit;
        renderSubTab();
      };
      document.getElementById("srv-log-copy").onclick = async () => {
        const ok = await copyText(lines.join("\n"));
        toast(ok ? "Console copied" : "Copy failed", !ok);
      };
      const sendCmd = async (c) => {
        const cmdText = (c || document.getElementById("srv-cmd-inp").value).trim();
        if (!cmdText) return;
        const r = await safeCall(() => api().send_server_command(srv.name, cmdText), "Command failed");
        if (r && r.ok) {
          document.getElementById("srv-cmd-inp").value = "";
          const fresh = await api().get_hosted_server_logs(srv.name);
          if (fresh && fresh.lines && document.getElementById("srv-log-box")) {
            const b = document.getElementById("srv-log-box");
            b.innerHTML = fresh.lines.map((l) => `<div class="log-line ${/error|exception|fatal|warn/i.test(l) ? "err" : ""}">${esc(l)}</div>`).join("");
            b.scrollTop = b.scrollHeight;
          }
        }
      };
      document.getElementById("srv-cmd-send").onclick = () => sendCmd();
      document.getElementById("srv-cmd-inp").onkeydown = (e) => {
        if (e.key === "Enter") sendCmd();
      };
      sdBody.querySelectorAll(".srv-qcmd").forEach((b) => {
        b.onclick = () => sendCmd(b.dataset.cmd);
      });
    } else if (tab === "settings") {
      const boolSel = (key) => `
        <select class="select sp-field" data-sp="${esc(key)}">
          <option value="true" ${p[key] === "true" ? "selected" : ""}>True</option>
          <option value="false" ${p[key] !== "true" ? "selected" : ""}>False</option>
        </select>`;
      const textFld = (key, type = "text", ph = "") =>
        `<input class="input sp-field" data-sp="${esc(key)}" type="${type}" value="${esc(p[key] ?? "")}" placeholder="${esc(ph)}" />`;
      const knownKeys = new Set([
        "motd", "server-port", "max-players", "gamemode", "difficulty", "online-mode", "pvp", "white-list", "allow-flight", "level-name", "level-seed",
        "level-type", "view-distance", "simulation-distance", "generate-structures", "hardcore", "force-gamemode", "allow-nether", "spawn-monsters", "spawn-animals", "spawn-npcs", "enable-command-block", "spawn-protection", "max-world-size", "max-tick-time", "entity-broadcast-range-percentage", "network-compression-threshold", "sync-chunk-writes", "op-permission-level", "function-permission-level", "enforce-whitelist", "player-idle-timeout",
        "server-ip", "enforce-secure-profile", "enable-status", "hide-online-players", "prevent-proxy-connections", "rate-limit", "enable-rcon", "rcon.port", "rcon.password", "enable-query", "query.port", "resource-pack", "resource-pack-sha1", "require-resource-pack"
      ]);
      const extraRaw = Object.entries(p)
        .filter(([k]) => !knownKeys.has(k))
        .map(([k, v]) => `${k}=${v}`)
        .join("\n");

      const sysRam = state.sysInfo.ram_total_mb || 16384;
      sdBody.innerHTML = `
        <div class="card" style="margin-bottom:14px;">
          <h4 style="margin-bottom:10px;">Basic Server Settings</h4>
          <div class="adv-grid">
            <div class="setting-block"><h4>MOTD</h4>${textFld("motd")}</div>
            <div class="setting-block"><h4>Server Port</h4>${textFld("server-port", "number")}</div>
            <div class="setting-block"><h4>Max Players</h4>${textFld("max-players", "number")}</div>
            <div class="setting-block"><h4>World / Level Name</h4>${textFld("level-name")}</div>
            <div class="setting-block">
              <h4>Gamemode</h4>
              <select class="select sp-field" data-sp="gamemode">
                ${["survival", "creative", "adventure", "spectator"].map((g) => `<option value="${g}" ${p.gamemode === g ? "selected" : ""}>${g[0].toUpperCase() + g.slice(1)}</option>`).join("")}
              </select>
            </div>
            <div class="setting-block">
              <h4>Difficulty</h4>
              <select class="select sp-field" data-sp="difficulty">
                ${["peaceful", "easy", "normal", "hard"].map((d) => `<option value="${d}" ${p.difficulty === d ? "selected" : ""}>${d[0].toUpperCase() + d.slice(1)}</option>`).join("")}
              </select>
            </div>
            <div class="setting-block"><h4>Online Mode (False = Cracked OK)</h4>${boolSel("online-mode")}</div>
            <div class="setting-block"><h4>PvP</h4>${boolSel("pvp")}</div>
            <div class="setting-block"><h4>Whitelist</h4>${boolSel("white-list")}</div>
            <div class="setting-block"><h4>Allow Flight (Prevents Mod Kicks)</h4>${boolSel("allow-flight")}</div>
            <div class="setting-block"><h4>Level Seed</h4>${textFld("level-seed", "text", "Random seed")}</div>
            <div class="setting-block">
              <h4>Allocated RAM: <strong id="sd-ram-lbl">${(srv.memory_mb / 1024).toFixed(1)} GB</strong></h4>
              <input id="sd-ram" type="range" class="ram-range" min="1024" max="${Math.min(16384, sysRam)}" step="512" value="${srv.memory_mb}" style="margin-top:10px;" />
            </div>
          </div>
        </div>

        <details class="adv-section" open>
          <summary>⚙ Advanced Settings (World, Gameplay, Network, RCON, Resource Pack &amp; JVM)</summary>
          <div style="margin-top:14px;">
            <div class="settings-group-label" style="padding-left:0;">World &amp; Performance</div>
            <div class="adv-grid">
              <div class="setting-block"><h4>View Distance (chunks)</h4>${textFld("view-distance", "number")}</div>
              <div class="setting-block"><h4>Simulation Distance (chunks)</h4>${textFld("simulation-distance", "number")}</div>
              <div class="setting-block"><h4>Level Type</h4>${textFld("level-type")}</div>
              <div class="setting-block"><h4>Generate Structures</h4>${boolSel("generate-structures")}</div>
              <div class="setting-block"><h4>Spawn Protection (blocks)</h4>${textFld("spawn-protection", "number")}</div>
              <div class="setting-block"><h4>Max World Size</h4>${textFld("max-world-size", "number")}</div>
              <div class="setting-block"><h4>Max Tick Time (ms, -1 disables)</h4>${textFld("max-tick-time", "number")}</div>
              <div class="setting-block"><h4>Entity Broadcast Range %</h4>${textFld("entity-broadcast-range-percentage", "number")}</div>
              <div class="setting-block"><h4>Network Compression Threshold</h4>${textFld("network-compression-threshold", "number")}</div>
              <div class="setting-block"><h4>Sync Chunk Writes</h4>${boolSel("sync-chunk-writes")}</div>
            </div>

            <div class="settings-group-label" style="padding-left:0;">Gameplay &amp; Rules</div>
            <div class="adv-grid">
              <div class="setting-block"><h4>Hardcore</h4>${boolSel("hardcore")}</div>
              <div class="setting-block"><h4>Force Gamemode on Join</h4>${boolSel("force-gamemode")}</div>
              <div class="setting-block"><h4>Allow Nether</h4>${boolSel("allow-nether")}</div>
              <div class="setting-block"><h4>Spawn Monsters</h4>${boolSel("spawn-monsters")}</div>
              <div class="setting-block"><h4>Spawn Animals</h4>${boolSel("spawn-animals")}</div>
              <div class="setting-block"><h4>Spawn Villagers / NPCs</h4>${boolSel("spawn-npcs")}</div>
              <div class="setting-block"><h4>Enable Command Blocks</h4>${boolSel("enable-command-block")}</div>
              <div class="setting-block"><h4>Enforce Whitelist Kick</h4>${boolSel("enforce-whitelist")}</div>
              <div class="setting-block"><h4>OP Permission Level (1-4)</h4>${textFld("op-permission-level", "number")}</div>
              <div class="setting-block"><h4>Player Idle Timeout (min, 0=off)</h4>${textFld("player-idle-timeout", "number")}</div>
            </div>

            <div class="settings-group-label" style="padding-left:0;">Network, RCON &amp; Resource Pack</div>
            <div class="adv-grid">
              <div class="setting-block"><h4>Bind Server IP (leave blank for 0.0.0.0)</h4>${textFld("server-ip")}</div>
              <div class="setting-block"><h4>Enforce Secure Profile</h4>${boolSel("enforce-secure-profile")}</div>
              <div class="setting-block"><h4>Enable Server Status List</h4>${boolSel("enable-status")}</div>
              <div class="setting-block"><h4>Hide Online Players</h4>${boolSel("hide-online-players")}</div>
              <div class="setting-block"><h4>Enable RCON</h4>${boolSel("enable-rcon")}</div>
              <div class="setting-block"><h4>RCON Port &amp; Password</h4><div style="display:flex;gap:6px;">${textFld("rcon.port", "number")}${textFld("rcon.password", "text", "RCON password")}</div></div>
              <div class="setting-block"><h4>Enable Query</h4>${boolSel("enable-query")}</div>
              <div class="setting-block"><h4>Query Port</h4>${textFld("query.port", "number")}</div>
              <div class="setting-block"><h4>Resource Pack URL</h4>${textFld("resource-pack", "text", "https://...")}</div>
              <div class="setting-block"><h4>Require Resource Pack</h4>${boolSel("require-resource-pack")}</div>
            </div>

            <div class="settings-group-label" style="padding-left:0;">JVM, Java &amp; Tunnel</div>
            <div class="setting-row-between">
              <div><h4>Auto-start Playit.gg when Server Starts</h4></div>
              <button id="sd-auto-pl" class="toggle ${srv.auto_playit ? "on" : ""}"></button>
            </div>
            <div class="setting-block">
              <h4>Custom Server Java Path (leave empty for Auto)</h4>
              <div style="display:flex;gap:8px;">
                <input id="sd-jpath" class="input" value="${esc(srv.java_path)}" placeholder="Auto-select java.exe for ${esc(srv.mc_version)}" />
                <button id="sd-jpick" class="btn btn-secondary">Browse</button>
              </div>
            </div>
            <div class="setting-block">
              <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:6px;">
                <h4 style="margin:0;">JVM Arguments</h4>
                <button id="sd-aikar" class="btn btn-secondary btn-sm">⚡ Use Aikar's Flags</button>
              </div>
              <textarea id="sd-jvmargs" class="textarea" style="min-height:64px;">${esc(srv.jvm_args)}</textarea>
            </div>
            <div class="setting-block">
              <h4>Extra Raw server.properties (key=value per line)</h4>
              <textarea id="sd-extra-props" class="textarea" style="min-height:64px;">${esc(extraRaw)}</textarea>
            </div>
          </div>
        </details>

        <div style="display:flex;justify-content:flex-end;margin-top:14px;">
          <button id="sd-save-all" class="btn btn-primary">Save Server Settings</button>
        </div>
      `;

      document.getElementById("sd-ram").oninput = (e) => {
        document.getElementById("sd-ram-lbl").textContent = `${(Number(e.target.value) / 1024).toFixed(1)} GB`;
      };
      document.getElementById("sd-auto-pl").onclick = (e) => e.currentTarget.classList.toggle("on");
      document.getElementById("sd-jpick").onclick = async () => {
        const fp = await safeCall(() => api().pick_file("Select java.exe", ["Java (java.exe;javaw.exe)", "All (*.*)"]), "Picker failed");
        if (fp) document.getElementById("sd-jpath").value = fp;
      };
      document.getElementById("sd-aikar").onclick = () => {
        document.getElementById("sd-jvmargs").value = AIKAR_FLAGS;
        toast("Applied Aikar's GC flags");
      };
      document.getElementById("sd-save-all").onclick = () =>
        withBusyButton(document.getElementById("sd-save-all"), async () => {
          const propsPatch = {};
          sdBody.querySelectorAll(".sp-field").forEach((el) => {
            propsPatch[el.dataset.sp] = el.value;
          });
          document
            .getElementById("sd-extra-props")
            .value.split("\n")
            .forEach((line) => {
              const s = line.trim();
              if (s && s.includes("=")) {
                const idx = s.indexOf("=");
                propsPatch[s.slice(0, idx).trim()] = s.slice(idx + 1).trim();
              }
            });
          const res = await safeCall(
            () =>
              api().save_hosted_server_settings(srv.name, {
                memory_mb: Number(document.getElementById("sd-ram").value),
                java_path: document.getElementById("sd-jpath").value.trim(),
                jvm_args: document.getElementById("sd-jvmargs").value.trim(),
                auto_playit: document.getElementById("sd-auto-pl").classList.contains("on"),
                properties: propsPatch
              }),
            "Save failed"
          );
          if (res && res.ok) {
            toast("Server settings saved! Restart server if running.");
            renderServerDashboard(container, srv.name, state.renderSeq, linkedInst);
          } else if (res) toast(res.error || "Save failed", true);
        });
    } else if (tab === "share") {
      await renderOwnerSharePanel(sdBody, srv, seq);
    } else if (tab === "mods") {
      sdBody.innerHTML = `
        <div class="content-toolbar">
          <input id="sm-search" class="input" style="flex:1;height:34px;" placeholder="Filter synced/skipped mods..." />
          <span style="font-size:12px;color:var(--text-secondary);">${syncedC} synced · ${skippedC} client-only skipped</span>
          <button id="sm-resync" class="btn btn-primary btn-sm">Re-sync from ${esc(srv.linked_instance)}</button>
        </div>
        <div id="sm-list"></div>
      `;
      const renderModRows = (q = "") => {
        const ql = q.trim().toLowerCase();
        const filtered = syncMods.filter((m) => !ql || m.mod_name.toLowerCase().includes(ql) || m.filename.toLowerCase().includes(ql));
        const ml = document.getElementById("sm-list");
        if (!filtered.length) {
          ml.innerHTML = `<div class="empty-state"><h3>No mods in report</h3>Click Re-sync to scan ${esc(srv.linked_instance)} mods.</div>`;
          return;
        }
        ml.innerHTML = filtered
          .map(
            (m) => `
          <div class="content-row">
            <div class="content-info">
              <div class="content-name">${esc(m.mod_name)} <span class="${m.client_only ? "mod-badge-client" : "mod-badge-server"}">${esc(m.reason)}</span></div>
              <div class="content-sub">${esc(m.filename)} · ${fmtBytes(m.size_bytes)}</div>
            </div>
            <div class="content-actions">
              <span style="font-size:12px;color:${m.included ? "var(--accent)" : "var(--text-muted)"};">${m.included ? "On Server" : "Skipped"}</span>
              <button class="toggle ${m.included ? "on" : ""} sm-tog" data-fn="${esc(m.filename)}" data-inc="${m.included ? "true" : "false"}"></button>
            </div>
          </div>`
          )
          .join("");
        ml.querySelectorAll(".sm-tog").forEach((t) => {
          t.onclick = () =>
            withBusyButton(t, async () => {
              const nextInc = t.dataset.inc !== "true";
              const res = await safeCall(() => api().toggle_hosted_server_mod(srv.name, t.dataset.fn, nextInc), "Toggle failed");
              if (res && res.ok) {
                toast(nextInc ? `Included ${t.dataset.fn}` : `Skipped ${t.dataset.fn}`);
                renderServerDashboard(container, srv.name, state.renderSeq, linkedInst);
              }
            });
        });
      };
      document.getElementById("sm-search").oninput = (e) => renderModRows(e.target.value);
      document.getElementById("sm-resync").onclick = () =>
        withBusyButton(document.getElementById("sm-resync"), async () => {
          const res = await safeCall(() => api().sync_hosted_server_mods(srv.name), "Sync failed");
          if (res && res.ok) {
            toast("Re-syncing server mods...");
            pollLoop();
          }
        });
      renderModRows();
    } else {
      const worlds = srv.linked_instance_worlds || [];
      const auto = srv.auto || { backup_hours: 0, backup_keep: 5, idle_stop_min: 0, restart_at: "" };
      sdBody.innerHTML = `
        <div class="card" style="margin-bottom:14px;">
          <h4 style="margin-bottom:6px;">Copy World from Linked Instance</h4>
          <p class="setting-desc">Replace server world (<code>${esc(p["level-name"] || "world")}</code>) with one of your singleplayer worlds.</p>
          ${
            srv.linked_instance && worlds.length
              ? `<div style="display:flex;gap:8px;align-items:center;">
                  <select id="sw-pick" class="select" style="flex:1;">${worlds.map((w) => `<option value="${esc(w)}">${esc(w)}</option>`).join("")}</select>
                  <button id="sw-copy" class="btn btn-primary btn-sm">Copy World to Server</button>
                </div>`
              : `<div style="font-size:12.5px;color:var(--text-muted);">No worlds found in linked instance.</div>`
          }
        </div>
        <div class="card">
          <h4 style="margin-bottom:6px;">Player Management</h4>
          <p class="setting-desc">Run quick moderation commands while the server is running.</p>
          <div style="display:flex;gap:8px;flex-wrap:wrap;align-items:center;">
            <input id="sp-player" class="input" style="flex:1;min-width:160px;" value="${esc(state.settings.username || "")}" placeholder="Player username..." />
            <button id="sp-op" class="btn btn-primary btn-sm" ${srv.running ? "" : "disabled"}>Give OP</button>
            <button id="sp-wl" class="btn btn-secondary btn-sm" ${srv.running ? "" : "disabled"}>Whitelist Add</button>
            <button id="sp-kick" class="btn btn-warning btn-sm" ${srv.running ? "" : "disabled"}>Kick</button>
            <button id="sp-ban" class="btn btn-danger btn-sm" ${srv.running ? "" : "disabled"}>Ban</button>
          </div>
          <div style="margin-top:12px;display:flex;gap:6px;flex-wrap:wrap;align-items:center;font-size:12px;color:var(--text-secondary);">
            Online now:
            ${srv.running && srv.players && srv.players.length
              ? srv.players.map((n) => `<button class="btn btn-secondary btn-sm sp-online" data-name="${esc(n)}">${esc(n)}</button>`).join("")
              : `<span style="color:var(--text-muted);">${srv.running ? "nobody" : "server is off"}</span>`}
          </div>
          <div style="margin-top:8px;font-size:12px;color:var(--text-secondary);">
            OPs: ${srv.ops && srv.ops.length ? srv.ops.map((o) => esc(o.name)).join(", ") : "None"} · Whitelisted: ${srv.whitelist && srv.whitelist.length ? srv.whitelist.map((w) => esc(w.name)).join(", ") : "None"}
          </div>
        </div>
        <div class="card" style="margin-top:14px;">
          <h4 style="margin-bottom:6px;">Automation</h4>
          <p class="setting-desc">Runs by itself while the launcher is open (also from the tray).</p>
          <div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(180px,1fr));gap:10px;">
            <div class="setting-block"><h4>Back up the world every</h4>
              <select id="au-bh" class="select">${[[0, "Never"], [1, "1 hour"], [2, "2 hours"], [6, "6 hours"], [12, "12 hours"], [24, "24 hours"]].map(([v, l]) => `<option value="${v}" ${auto.backup_hours === v ? "selected" : ""}>${l}</option>`).join("")}</select></div>
            <div class="setting-block"><h4>Keep last</h4>
              <input id="au-keep" type="number" min="1" max="50" class="input" value="${auto.backup_keep}" /></div>
            <div class="setting-block"><h4>Stop when empty for</h4>
              <select id="au-idle" class="select">${[[0, "Never"], [15, "15 min"], [30, "30 min"], [60, "1 hour"], [120, "2 hours"]].map(([v, l]) => `<option value="${v}" ${auto.idle_stop_min === v ? "selected" : ""}>${l}</option>`).join("")}</select></div>
            <div class="setting-block"><h4>Restart every day at</h4>
              <input id="au-rs" type="time" class="input" value="${esc(auto.restart_at)}" /></div>
          </div>
          <button id="au-save" class="btn btn-primary btn-sm">Save automation</button>
        </div>
        <div class="card" style="margin-top:14px;">
          <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:6px;">
            <h4>World backups</h4>
            <button id="bk-now" class="btn btn-secondary btn-sm">Back up now</button>
          </div>
          <div id="bk-list" style="font-size:12.5px;color:var(--text-muted);">Loading...</div>
        </div>
      `;
      if (document.getElementById("sw-copy")) {
        document.getElementById("sw-copy").onclick = async () => {
          const w = document.getElementById("sw-pick").value;
          const ok = await confirmModal({
            title: "Replace server world",
            message: `Replace "${srv.name}" world with "${w}" from "${srv.linked_instance}"?`,
            confirmLabel: "Copy & Replace"
          });
          if (!ok) return;
          const res = await safeCall(() => api().copy_world_to_server(srv.name, srv.linked_instance, w), "Copy failed");
          if (res && res.ok) {
            toast(`Copying ${w} to ${srv.name}...`);
            pollLoop();
          } else if (res) toast(res.error || "Failed", true);
        };
      }
      const runP = (tpl) => async () => {
        const pl = document.getElementById("sp-player").value.trim();
        if (!pl) return toast("Enter username", true);
        const r = await safeCall(() => api().send_server_command(srv.name, `${tpl} ${pl}`), "Failed");
        if (r && r.ok) toast(`Executed: /${tpl} ${pl}`);
      };
      document.getElementById("sp-op").onclick = runP("op");
      document.getElementById("sp-wl").onclick = runP("whitelist add");
      document.getElementById("sp-kick").onclick = runP("kick");
      document.getElementById("sp-ban").onclick = runP("ban");
      sdBody.querySelectorAll(".sp-online").forEach((b) => {
        b.onclick = () => (document.getElementById("sp-player").value = b.dataset.name);
      });
      document.getElementById("au-save").onclick = () =>
        withBusyButton(document.getElementById("au-save"), async () => {
          const res = await safeCall(
            () =>
              api().save_hosted_server_settings(srv.name, {
                auto: {
                  backup_hours: Number(document.getElementById("au-bh").value),
                  backup_keep: Number(document.getElementById("au-keep").value),
                  idle_stop_min: Number(document.getElementById("au-idle").value),
                  restart_at: document.getElementById("au-rs").value
                }
              }),
            "Save failed"
          );
          if (res && res.ok) toast("Automation saved");
          else if (res) toast(res.error || "Save failed", true);
        });
      const fmtSize = (b) => (b >= 1073741824 ? `${(b / 1073741824).toFixed(1)} GB` : `${(b / 1048576).toFixed(1)} MB`);
      const loadBackups = async () => {
        const box = document.getElementById("bk-list");
        const list = await safeCall(() => api().list_hosted_server_backups(srv.name), "Could not list backups");
        if (!box || !box.isConnected || !list) return;
        if (!list.length) {
          box.textContent = "No backups yet.";
          return;
        }
        box.innerHTML = list
          .map(
            (b) => `<div style="display:flex;justify-content:space-between;align-items:center;padding:5px 0;border-top:1px solid var(--border);">
              <span style="color:var(--text-secondary);">${esc(new Date(b.time * 1000).toLocaleString())} · ${fmtSize(b.size)}</span>
              <button class="btn btn-secondary btn-sm bk-restore" data-file="${esc(b.file)}" ${srv.running ? "disabled title=\"Stop the server first\"" : ""}>Restore</button>
            </div>`
          )
          .join("");
        box.querySelectorAll(".bk-restore").forEach((b) => {
          b.onclick = async () => {
            const ok = await confirmModal({
              title: "Restore this backup?",
              message: "The current world is replaced by this backup. A copy of the current world is saved first, so you can undo it.",
              confirmLabel: "Restore"
            });
            if (!ok) return;
            const r = await safeCall(() => api().restore_hosted_server_backup(srv.name, b.dataset.file), "Restore failed");
            if (r && r.ok) {
              toast("Restoring world...");
              pollLoop();
              const t = await waitForTask(r.task_id, 3600000);
              if (t && !t.error) loadBackups();
            } else if (r) toast(r.error || "Restore failed", true);
          };
        });
      };
      document.getElementById("bk-now").onclick = () =>
        withBusyButton(document.getElementById("bk-now"), async () => {
          const r = await safeCall(() => api().backup_hosted_server(srv.name), "Backup failed");
          if (!r || !r.ok) return r && toast(r.error || "Backup failed", true);
          pollLoop();
          const t = await waitForTask(r.task_id, 3600000);
          if (t && !t.error) loadBackups();
        });
      loadBackups();
    }
  };

  await renderSubTab();
}
