const PLAYIT_STEPS = {
  start: "Getting ready...",
  download: "Downloading playit (a few seconds)...",
  link: "Preparing the link with your playit account...",
  waiting_browser: "A playit page opened in your browser. Sign in (or create a free account) and press the button to add this agent.",
  tunnel: "Creating your Minecraft address...",
  done: "Ready!",
  error: "Something went wrong."
};

function playitSetupDialog() {
  return new Promise((resolve) => {
    const root = document.getElementById("dialog-root");
    let stopped = false;
    let settled = false;
    const finish = (val) => {
      if (settled) return;
      settled = true;
      stopped = true;
      closeDialog();
      resolve(val);
    };
    root.classList.remove("hidden");
    root.innerHTML = `
      <div class="modal-box" style="max-width:480px;">
        <div class="modal-header">
          <h2>Set up playit</h2>
          <button class="icon-circle-btn" id="dlg-x">✕</button>
        </div>
        <div class="modal-body">
          <p class="pf-intro">playit lets your friends join a server running on your PC without touching your router. You only do this once.</p>
          <div class="plset-step" id="plset-step"><span class="plset-spin"></span><span id="plset-text">${esc(PLAYIT_STEPS.start)}</span></div>
          <div id="plset-extra"></div>
        </div>
        <div class="modal-footer">
          <button class="btn btn-secondary" id="plset-cancel">Cancel</button>
          <button class="btn btn-primary hidden" id="plset-done">Done</button>
        </div>
      </div>`;
    const textEl = document.getElementById("plset-text");
    const extra = document.getElementById("plset-extra");
    const stepEl = document.getElementById("plset-step");
    const cancel = async () => {
      await safeCall(() => api().playit_setup_cancel(), "Cancel failed");
      finish(false);
    };
    document.getElementById("dlg-x").onclick = cancel;
    document.getElementById("plset-cancel").onclick = cancel;
    document.getElementById("plset-done").onclick = () => finish(true);

    const tick = async () => {
      if (stopped) return;
      const st = await safeCall(() => api().get_playit_status(false), "Status failed");
      if (stopped || !st) return;
      const s = st.setup || {};
      const step = s.step || "start";
      textEl.textContent = step === "error" ? s.error || PLAYIT_STEPS.error : PLAYIT_STEPS[step] || PLAYIT_STEPS.start;
      stepEl.classList.toggle("is-error", step === "error");
      stepEl.classList.toggle("is-done", step === "done");
      if (step === "waiting_browser" && s.url) {
        extra.innerHTML = `<button class="btn btn-secondary btn-sm" id="plset-open">Open the page again</button>`;
        document.getElementById("plset-open").onclick = () => api().open_external_url(s.url);
      } else if (step === "done") {
        extra.innerHTML = `<div class="share-ok">Your address: <b>${esc(s.address || st.address || "")}</b></div>`;
        document.getElementById("plset-cancel").classList.add("hidden");
        document.getElementById("plset-done").classList.remove("hidden");
        return;
      } else if (step === "error") {
        extra.innerHTML = `<button class="btn btn-primary btn-sm" id="plset-retry">Try again</button>`;
        document.getElementById("plset-retry").onclick = async () => {
          extra.innerHTML = "";
          await safeCall(() => api().playit_setup(), "Setup failed");
          setTimeout(tick, 600);
        };
        return;
      } else {
        extra.innerHTML = "";
      }
      setTimeout(tick, 1200);
    };

    (async () => {
      const res = await safeCall(() => api().playit_setup(), "Setup failed");
      if (!res || !res.ok) {
        textEl.textContent = (res && res.error) || PLAYIT_STEPS.error;
        stepEl.classList.add("is-error");
        return;
      }
      setTimeout(tick, 500);
    })();
  });
}

async function renderPlayitCard(el, onChange) {
  const st = await safeCall(() => api().get_playit_status(false), "Playit status failed");
  if (!el.isConnected || !st) return;
  const ready = st.stage === "ready" || st.stage === "stopped";
  el.innerHTML = ready
    ? `<div class="plcard is-ready">
        <div class="plcard-main">
          <div class="plcard-title">playit is set up</div>
          <div class="plcard-sub">When you host, your friends connect to <code>${esc(st.address)}</code>${st.running ? " · running" : " · starts by itself when you host"}</div>
        </div>
        <button class="btn btn-secondary btn-sm" id="plcard-unlink" title="Use a different playit account">Change account</button>
      </div>`
    : `<div class="plcard">
        <div class="plcard-main">
          <div class="plcard-title">playit (optional, recommended)</div>
          <div class="plcard-sub">Without it you can still host, but friends can only join from your home network or your own IP. With playit anyone can join from anywhere, no router setup. It's free and takes a minute.</div>
        </div>
        <button class="btn btn-primary" id="plcard-setup">Set up playit</button>
      </div>`;
  const setup = document.getElementById("plcard-setup");
  if (setup)
    setup.onclick = async () => {
      await playitSetupDialog();
      renderPlayitCard(el, onChange);
      if (onChange) onChange();
    };
  const unlink = document.getElementById("plcard-unlink");
  if (unlink)
    unlink.onclick = async () => {
      const ok = await confirmModal({
        title: "Change playit account",
        message: "This unlinks playit on this PC. You'll set it up again with another account. Your friends will get a new address.",
        confirmLabel: "Unlink"
      });
      if (!ok) return;
      const res = await safeCall(() => api().playit_unlink(), "Unlink failed");
      if (res && !res.ok) toast(res.error || "Unlink failed", true);
      renderPlayitCard(el, onChange);
    };
}

function joinSharedDialog() {
  return new Promise((resolve) => {
    const root = document.getElementById("dialog-root");
    root.classList.remove("hidden");
    root.innerHTML = `
      <div class="modal-box" style="max-width:520px;">
        <div class="modal-header">
          <h2>Add a shared server</h2>
          <button class="icon-circle-btn" id="dlg-x">✕</button>
        </div>
        <div class="modal-body">
          <p class="pf-intro">Paste the server code you were sent. It starts with <b>DLSRV-</b>.</p>
          <textarea id="sh-code" class="input share-code-box" rows="4" placeholder="DLSRV-..."></textarea>
          <div id="sh-code-msg" class="share-result"></div>
        </div>
        <div class="modal-footer">
          <button class="btn btn-secondary" id="dlg-cancel">Cancel</button>
          <button class="btn btn-primary" id="dlg-ok">Add</button>
        </div>
      </div>`;
    const close = (v) => {
      closeDialog();
      resolve(v);
    };
    root.onclick = (e) => {
      if (e.target === root) close(false);
    };
    document.getElementById("dlg-x").onclick = () => close(false);
    document.getElementById("dlg-cancel").onclick = () => close(false);
    const ok = document.getElementById("dlg-ok");
    ok.onclick = () =>
      withBusyButton(ok, async () => {
        const code = document.getElementById("sh-code").value.trim();
        const msg = document.getElementById("sh-code-msg");
        if (!/DLSRV-/.test(code)) {
          msg.innerHTML = `<span class="share-bad">That isn't a server code.</span>`;
          return;
        }
        const res = await safeCall(() => api().shared_join(code), "Could not add the server");
        if (!res || !res.ok) {
          msg.innerHTML = `<span class="share-bad">${esc((res && res.error) || "Could not add the server")}</span>`;
          return;
        }
        toast(`Added ${res.name}`);
        close(true);
      });
  });
}

const SHARED_STATUS = {
  online: { dot: "on", text: "Online" },
  starting: { dot: "busy", text: "Starting" },
  saving: { dot: "busy", text: "Saving the world" },
  pending: { dot: "warn", text: "World waiting to upload" },
  offline: { dot: "off", text: "Offline" }
};

function sharedStatusLine(s) {
  if (s.error) return `<span class="share-bad">${esc(s.error)}</span>`;
  const players = s.players && s.players.length ? ` · ${s.players.length} playing: ${s.players.map(esc).join(", ")}` : "";
  if (s.hosting_here) {
    if (s.status === "online") return `Running on your PC · <code>${esc(s.address || "...")}</code>${players}`;
    if (s.status === "starting") return "Starting on your PC... the first time can take a few minutes.";
    if (s.status === "saving") return "Saving the world and removing the files from your PC... keep the launcher open.";
    if (s.status === "pending") return `<span class="share-bad">The world couldn't be uploaded yet${s.session_error ? ` (${esc(s.session_error)})` : ""}. Press Retry.</span>`;
  }
  if (s.status === "online") return `Hosted by <b>${esc(s.host_name)}</b> · <code>${esc(s.address)}</code>${players}`;
  if (s.status === "starting") return `<b>${esc(s.host_name)}</b> is starting it...`;
  if (s.status === "saving") return `<b>${esc(s.host_name)}</b> is saving the world...`;
  if (s.status === "pending") return `<b>${esc(s.host_name)}</b> closed it before the world finished uploading. It'll be uploaded when they open the launcher again.`;
  return s.has_world ? "Nobody is hosting it. Anyone can start it." : "Nobody is hosting it. The first host starts a new world.";
}

function sharedActions(s, anyHosting) {
  const btns = [];
  if (s.error) return `<button class="btn btn-secondary btn-sm" data-sh-remove="${esc(s.id)}">Remove</button>`;
  if (s.status === "online") btns.push(`<button class="btn btn-primary" data-sh-play="${esc(s.id)}">${PLAY_ICON_SVG} Play</button>`);
  if (s.hosting_here && s.status === "online") btns.push(`<button class="btn btn-danger" data-sh-stop="${esc(s.id)}">Stop &amp; save</button>`);
  if (s.hosting_here && s.status === "pending") btns.push(`<button class="btn btn-warning" data-sh-retry="${esc(s.id)}">Retry upload</button>`);
  if (s.status === "offline") btns.push(`<button class="btn btn-primary" data-sh-host="${esc(s.id)}" ${anyHosting ? "disabled title=\"You're already hosting another server\"" : ""}>Host on my PC</button>`);
  if (!s.hosting_here) btns.push(`<button class="btn-icon-ghost danger" data-sh-remove="${esc(s.id)}" title="Remove from my list" aria-label="Remove">${TRASH_ICON_SVG}</button>`);
  return btns.join("");
}

function sharedCard(s, anyHosting) {
  const stt = SHARED_STATUS[s.status] || SHARED_STATUS.offline;
  const gb = (mb) => (mb / 1024).toFixed(mb % 1024 ? 1 : 0);
  const meta = [s.mc ? `Minecraft ${esc(s.mc)}` : "", s.loader ? esc(LOADER_LABELS[s.loader] || s.loader) : "", s.world_size ? `World ${fmtBytes(s.world_size)}` : ""]
    .filter(Boolean)
    .join(" · ");
  const ramLocked = s.hosting_here;
  return `
    <div class="sh-card" data-sh-card="${esc(s.id)}">
      <div class="sh-row">
        <span class="sh-dot ${stt.dot}" title="${esc(stt.text)}"></span>
        <div class="sh-main">
          <div class="sh-name">${esc(s.name)}${s.owner ? ` <span class="tag">You own this</span>` : ""}</div>
          <div class="sh-meta">${meta || "&nbsp;"}</div>
        </div>
        <div class="sh-actions">${sharedActions(s, anyHosting)}</div>
      </div>
      <div class="sh-status">${sharedStatusLine(s)}</div>
      ${
        s.error
          ? ""
          : `<div class="sh-ram">
        <label for="ram-${esc(s.id)}">RAM you give the server when you host</label>
        <input type="range" id="ram-${esc(s.id)}" data-sh-ram="${esc(s.id)}" min="1024" max="${s.max_ram}" step="512" value="${Math.min(s.memory_mb, s.max_ram)}" ${ramLocked ? "disabled" : ""} />
        <span class="sh-ram-val" id="ramv-${esc(s.id)}">${gb(Math.min(s.memory_mb, s.max_ram))} GB</span>
        <span class="sh-ram-hint">recommended ${gb(s.recommended_ram)} GB · your PC has ${gb(s.total_ram)} GB</span>
      </div>`
      }
    </div>`;
}

async function sharedPlay(id, btn) {
  const res = await safeCall(() => api().shared_play(id), "Could not join");
  if (!res || !res.ok) {
    if (res) toast(res.error || "Could not join", true);
    return;
  }
  let info = res;
  if (res.installing) {
    if (btn) btn.textContent = "Installing modpack...";
    toast("Installing the server's modpack. This only happens the first time or after an update.");
    const t = await waitForTask(res.task_id, 3600000);
    if (!t || t.error) {
      toast((t && t.error) || "Modpack install failed", true);
      return;
    }
    await refreshInstancesOnly();
    info = await safeCall(() => api().shared_play(id), "Could not join");
    if (!info || !info.ok) {
      if (info) toast(info.error || "Could not join", true);
      return;
    }
  }
  if (!info.instance) {
    const ok = await copyText(info.address);
    toast(ok ? `This server has no modpack attached. Address copied: ${info.address}` : info.address);
    return;
  }
  if (btn) btn.textContent = "Starting...";
  const launch = await safeCall(() => launchChecked(info.instance, state.settings.username, info.address, info.name), "Could not start the game");
  if (launch && launch.ok) toast(`Starting ${info.instance}... it will connect to ${info.name} by itself.`);
  else if (launch) toast(launch.error || "Could not start the game", true);
  await refreshInstancesOnly();
}

async function sharedHost(id, name) {
  const pstat = await safeCall(() => api().get_playit_status(false), "Status failed");
  const noPlayit = !pstat || !["ready", "stopped"].includes(pstat.stage);
  const ok = await confirmModal({
    title: `Host ${name} on your PC`,
    message:
      "Your PC runs the server while people play. Keep the launcher open. When you press Stop & save, the world is uploaded so anyone can continue, and the server files are deleted from your PC." +
      (noPlayit ? " You have no playit set up, so the address shared will only work on your home network (or you share your own public IP). Set up playit for an address that works from anywhere." : ""),
    confirmLabel: "Host it",
    danger: false
  });
  if (!ok) return false;
  const res = await safeCall(() => api().shared_host_start(id), "Could not start hosting");
  if (!res || !res.ok) {
    if (res && res.need_playit) {
      toast("Set up playit first.", true);
      await playitSetupDialog();
    } else if (res) toast(res.error || "Could not start hosting", true);
    return false;
  }
  toast(`Starting ${name}... the first time can take a few minutes.`);
  return true;
}

function bindSharedActions(root, list, rerender) {
  const byId = Object.fromEntries(list.map((s) => [s.id, s]));
  root.querySelectorAll("[data-sh-play]").forEach((b) => {
    b.onclick = () => withBusyButton(b, () => sharedPlay(b.dataset.shPlay, b));
  });
  root.querySelectorAll("[data-sh-host]").forEach((b) => {
    b.onclick = () =>
      withBusyButton(b, async () => {
        if (await sharedHost(b.dataset.shHost, byId[b.dataset.shHost].name)) rerender();
      });
  });
  root.querySelectorAll("[data-sh-stop]").forEach((b) => {
    b.onclick = () =>
      withBusyButton(b, async () => {
        const s = byId[b.dataset.shStop];
        const ok = await confirmModal({
          title: `Stop ${s.name}`,
          message: `${s.players.length ? `${s.players.length} player(s) will be disconnected. ` : ""}The world will be saved and uploaded. Keep the launcher open until it finishes.`,
          confirmLabel: "Stop & save"
        });
        if (!ok) return;
        const res = await safeCall(() => api().shared_host_stop(s.id), "Stop failed");
        if (res && res.ok) toast("Saving the world... keep the launcher open.");
        else if (res) toast(res.error || "Stop failed", true);
        rerender();
      });
  });
  root.querySelectorAll("[data-sh-retry]").forEach((b) => {
    b.onclick = () =>
      withBusyButton(b, async () => {
        const res = await safeCall(() => api().shared_retry_upload(b.dataset.shRetry), "Retry failed");
        if (res && !res.ok) toast(res.error || "Retry failed", true);
        rerender();
      });
  });
  root.querySelectorAll("[data-sh-remove]").forEach((b) => {
    b.onclick = async () => {
      const s = byId[b.dataset.shRemove];
      const ok = await confirmModal({ title: "Remove server", message: `Remove ${s.name} from your list? You can add it again with its code.`, confirmLabel: "Remove" });
      if (!ok) return;
      await safeCall(() => api().shared_remove(s.id), "Remove failed");
      rerender();
    };
  });
  root.querySelectorAll("[data-sh-ram]").forEach((inp) => {
    const gb = (mb) => (mb / 1024).toFixed(mb % 1024 ? 1 : 0);
    inp.oninput = () => {
      const v = document.getElementById(`ramv-${inp.dataset.shRam}`);
      if (v) v.textContent = `${gb(Number(inp.value))} GB`;
    };
    inp.onchange = () => safeCall(() => api().shared_set_memory(inp.dataset.shRam, Number(inp.value)), "Could not save RAM");
  });
}

async function renderSharedServersPage(stage, seq) {
  stage.innerHTML = `
    <div class="section-header">
      <h2>Shared servers</h2>
      <button id="sh-join" class="btn btn-primary btn-sm">+ Add with a code</button>
    </div>
    <p class="sh-intro">Servers your friends share with you. Anyone on the list can host one on their own PC when nobody else is. You never see or change its files.</p>
    <div id="sh-playit"></div>
    <div id="sh-list"><div class="empty-state">Loading...</div></div>
  `;
  const listEl = document.getElementById("sh-list");
  document.getElementById("sh-join").onclick = async () => {
    if (await joinSharedDialog()) load();
  };
  renderPlayitCard(document.getElementById("sh-playit"));

  let timer = null;
  const load = async () => {
    clearTimeout(timer);
    const res = await safeCall(() => api().shared_list(), "Could not load shared servers");
    if (seq !== state.renderSeq || !listEl.isConnected) return;
    const busySlider = document.activeElement && document.activeElement.matches && document.activeElement.matches("[data-sh-ram]");
    if (res && res.ok && !busySlider) {
      const list = res.servers || [];
      const anyHosting = Boolean(res.session);
      listEl.innerHTML = list.length
        ? list.map((s) => sharedCard(s, anyHosting)).join("")
        : `<div class="empty-state"><h3>No shared servers yet</h3>Ask a friend for a server code (it starts with DLSRV-) and press "Add with a code".</div>`;
      bindSharedActions(listEl, list, load);
    }
    timer = setTimeout(load, 5000);
  };
  load();
}

async function renderOwnerSharePanel(body, srv, seq) {
  const info = await safeCall(() => api().shared_owner_info(srv.name), "Could not load sharing info");
  if (seq !== state.renderSeq || !body.isConnected) return;
  if (!info || !info.ok) {
    body.innerHTML = `<div class="empty-state">${esc((info && info.error) || "Not available")}</div>`;
    return;
  }
  const share = (info.shares || [])[0];
  if (!share) {
    body.innerHTML = `
      <div class="settings-card owner-share">
        <h3>Share this server with your friends</h3>
        <p class="setting-desc">Friends get a code. With it they can start this server on <b>their</b> PC (using their playit) when you're not around, and play on it. They can't see or change any file. Only you can publish changes.</p>
        <ol class="owner-steps">
          <li>In your Discord server: <b>Server settings → Integrations → Webhooks → New webhook</b>. Pick the channel where the server status should appear.</li>
          <li>Press <b>Copy webhook URL</b> and paste it here.</li>
        </ol>
        <input id="own-hook" class="input" placeholder="https://discord.com/api/webhooks/..." spellcheck="false" />
        <label class="owner-check"><input type="checkbox" id="own-world" checked /> Upload my current world (otherwise the first host starts a new one)</label>
        ${srv.running ? `<div class="share-bad">Stop the server before sharing it.</div>` : ""}
        ${!srv.linked_instance ? `<div class="setting-desc">This server isn't linked to an instance, so friends will need the mods on their own. Link one in Settings &amp; Advanced to include the player modpack.</div>` : ""}
        <div><button id="own-share" class="btn btn-primary" ${srv.running ? "disabled" : ""}>Share</button></div>
        <p class="setting-desc">The world is stored encrypted in that Discord channel, in pieces of 7.5 MB. Don't delete those messages. Anyone with the code could post in that channel through the webhook, so only give it to people you trust.</p>
      </div>`;
    const btn = document.getElementById("own-share");
    btn.onclick = () =>
      withBusyButton(btn, async () => {
        const hook = document.getElementById("own-hook").value.trim();
        if (!/^https:\/\/(ptb\.|canary\.)?discord(app)?\.com\/api\/webhooks\//.test(hook)) {
          toast("Paste the Discord webhook URL first", true);
          return;
        }
        const res = await safeCall(() => api().shared_share(srv.name, hook, document.getElementById("own-world").checked), "Share failed");
        if (!res || !res.ok) {
          if (res) toast(res.error || "Share failed", true);
          return;
        }
        toast("Uploading the server to Discord... this can take a while for big worlds.");
        const t = await waitForTask(res.task_id, 7200000);
        if (t && t.error) toast(t.error, true);
        else toast("Shared! Copy the code and send it to your friends.");
        renderOwnerSharePanel(body, srv, state.renderSeq);
      });
    return;
  }
  body.innerHTML = `
    <div class="settings-card owner-share">
      <h3>Shared with friends <span class="tag">version ${share.pv}</span></h3>
      <p class="setting-desc">Send this code to your friends. They add it in <b>Shared servers</b>.</p>
      <textarea class="input share-code-box" rows="3" readonly id="own-code">${esc(share.code)}</textarea>
      <div class="owner-row"><button id="own-copy" class="btn btn-primary btn-sm">Copy code</button></div>
      <h4>Publish your changes</h4>
      <p class="setting-desc">Changed mods, configs or settings on this server? Publish them and everyone gets them the next time it's hosted. Only works while nobody is hosting it.</p>
      <label class="owner-check"><input type="checkbox" id="own-pub-world" /> Also replace the shared world with my local world (the shared progress is lost)</label>
      <div class="owner-row">
        <button id="own-publish" class="btn btn-primary btn-sm">Publish changes</button>
        <button id="own-pull" class="btn btn-secondary btn-sm">Download the shared world here</button>
        <button id="own-unshare" class="btn btn-danger btn-sm">Stop sharing</button>
      </div>
    </div>`;
  document.getElementById("own-copy").onclick = async () => {
    const ok = await copyText(share.code);
    toast(ok ? "Code copied" : "Copy failed", !ok);
  };
  const runTask = async (btn, call, startMsg, doneMsg) =>
    withBusyButton(btn, async () => {
      const res = await safeCall(call, "Action failed");
      if (!res || !res.ok) {
        if (res) toast(res.error || "Action failed", true);
        return;
      }
      toast(startMsg);
      const t = await waitForTask(res.task_id, 7200000);
      if (t && t.error) toast(t.error, true);
      else toast(doneMsg);
      renderOwnerSharePanel(body, srv, state.renderSeq);
    });
  const pubBtn = document.getElementById("own-publish");
  pubBtn.onclick = async () => {
    const withWorld = document.getElementById("own-pub-world").checked;
    if (withWorld) {
      const ok = await confirmModal({ title: "Replace the shared world", message: "Everything your friends built since you shared it will be replaced by your local world. Continue?", confirmLabel: "Replace" });
      if (!ok) return;
    }
    runTask(pubBtn, () => api().shared_publish(share.id, withWorld), "Publishing...", "Published");
  };
  const pullBtn = document.getElementById("own-pull");
  pullBtn.onclick = async () => {
    const ok = await confirmModal({
      title: "Download the shared world",
      message: "Your local world folders are renamed (kept as a backup) and replaced with the latest shared world.",
      confirmLabel: "Download",
      danger: false
    });
    if (ok) runTask(pullBtn, () => api().shared_pull_world(share.id), "Downloading the shared world...", "Shared world downloaded into your server");
  };
  const unBtn = document.getElementById("own-unshare");
  unBtn.onclick = async () => {
    const ok = await confirmModal({
      title: "Stop sharing",
      message: "This deletes the shared world and package from Discord and the code stops working. Download the shared world first if you want to keep it.",
      confirmLabel: "Stop sharing"
    });
    if (ok) runTask(unBtn, () => api().shared_unshare(share.id), "Removing from Discord...", "No longer shared");
  };
}

async function guardedWindowClose() {
  const running = (await safeCall(() => api().win_running_servers(), "Status failed")) || [];
  if (running.length) {
    const choice = await confirmModal({
      title: "Server is running",
      message: `${running.join(", ")} ${running.length > 1 ? "are" : "is"} still running. Minimize to tray? ${running.length > 1 ? "They keep" : "It keeps"} running and you can reopen the launcher from the icon next to the clock.`,
      confirmLabel: "Minimize to tray",
      altLabel: "Stop and close",
      danger: false
    });
    if (choice === true) return api().win_hide_to_tray();
    if (choice !== "alt") return;
  }
  const sess = await safeCall(() => api().shared_session(), "Status failed");
  if (!sess) return api().win_close();
  if (sess.status === "saving") {
    toast("Wait: the world is still being saved and uploaded.", true);
    return;
  }
  if (sess.status === "pending") {
    const r = await safeCall(() => api().shared_retry_upload(sess.id), "Retry failed");
    if (r && r.ok) {
      const t = await waitForTask(r.task_id, 7200000);
      if (t && t.error) return toast(t.error, true);
    }
    return api().win_close();
  }
  const res = await safeCall(() => api().shared_host_stop(sess.id), "Stop failed");
  if (!res || !res.ok) {
    if (res) toast(res.error || "Stop failed", true);
    return;
  }
  toast("Saving the world before closing...");
  if (res.task_id) {
    const t = await waitForTask(res.task_id, 7200000);
    if (t && t.error) return toast(t.error, true);
  }
  api().win_close();
}

async function renderHomeShared(box) {
  const res = await safeCall(() => api().shared_list(), "Could not load shared servers");
  if (!res || !res.ok || !box.isConnected) return;
  const online = (res.servers || []).filter((s) => !s.error && s.status === "online");
  box.innerHTML = online
    .map(
      (s) => `
      <section class="home-hero">
        <div class="home-hero-text">
          <div class="home-hero-label">${s.hosting_here ? "Running on your PC" : `Hosted by ${esc(s.host_name)}`}${s.players.length ? ` · ${s.players.length} playing` : ""}</div>
          <div class="home-hero-title">${esc(s.name)}</div>
        </div>
        <div class="home-hero-actions">
          <button class="btn btn-primary" data-home-join="${esc(s.id)}">${PLAY_ICON_SVG}${s.client_outdated ? "Update &amp; join" : "Join server"}</button>
        </div>
      </section>`
    )
    .join("");
  box.querySelectorAll("[data-home-join]").forEach((b) => {
    b.onclick = () => withBusyButton(b, () => sharedPlay(b.dataset.homeJoin, b));
  });
}

async function renderEasySharedTiles(stage) {
  const res = await safeCall(() => api().shared_list(), "Could not load shared servers");
  const grid = stage.querySelector(".easy-grid");
  if (!res || !res.ok || !grid || !grid.isConnected) return;
  const online = (res.servers || []).filter((s) => !s.error && s.status === "online");
  if (!online.length) return;
  const html = online
    .map(
      (s) => `
      <div class="easy-tile">
        <span class="easy-add-plus">${UI_ICONS.download}</span>
        <div class="easy-tile-name">${esc(s.name)}</div>
        <div class="easy-tile-sub sh-on">Online${s.players.length ? ` · ${s.players.length} playing` : ""}</div>
        <button class="easy-play" data-easy-join="${esc(s.id)}">${PLAY_ICON_SVG}Join</button>
      </div>`
    )
    .join("");
  grid.insertAdjacentHTML("afterbegin", html);
  grid.querySelectorAll("[data-easy-join]").forEach((b) => {
    b.onclick = () => withBusyButton(b, () => sharedPlay(b.dataset.easyJoin, b));
  });
}

async function askPublishPack(name) {
  const ok = await confirmModal({
    title: "Publish pack update?",
    message: `You changed mods in "${name}". Publish it so your friends get the update automatically?`,
    confirmLabel: "Publish update",
    danger: false
  });
  if (!ok) return;
  const r = await safeCall(() => api().pack_publish(name), "Publish failed");
  if (r && r.ok) {
    toast("Publishing the pack...");
    pollLoop();
  } else if (r) toast(r.error || "Publish failed", true);
}

async function openPackSyncDialog(name) {
  const info = await safeCall(() => api().pack_info(name), "Could not read the pack");
  if (!info || !info.ok) return info && toast(info.error || "Failed", true);
  const root = document.getElementById("dialog-root");
  const close = () => closeDialog();
  let body = "";
  let foot = `<button class="btn btn-secondary" id="ps-close">Close</button>`;
  if (!info.linked) {
    body = `
      <p class="setting-desc">Share this instance with a code. When you change mods and publish, everyone who used the code gets the update by themselves when they open the launcher or press Play. Their worlds, settings and extra mods are never touched.</p>
      <div class="setting-block"><h4>Discord webhook</h4>
        <input id="ps-hook" class="input" placeholder="https://discord.com/api/webhooks/..." spellcheck="false" />
        <p class="setting-desc">In your Discord server: Server settings → Integrations → Webhooks → New webhook → Copy webhook URL. The pack is stored encrypted in that channel.</p>
      </div>`;
    foot += `<button class="btn btn-primary" id="ps-share">Share as auto-updating pack</button>`;
  } else if (info.owner) {
    body = `
      <p class="setting-desc">You own this pack. Version <b>${info.ver}</b>.${info.changed ? " <b>You have unpublished mod changes.</b>" : ""}</p>
      <div class="setting-block"><h4>Code for your friends</h4>
        <div style="display:flex;gap:8px;"><input class="input" id="ps-code" readonly value="${esc(info.code)}" /><button class="btn btn-secondary btn-sm" id="ps-copy">Copy</button></div>
        <p class="setting-desc">They paste it where they import modpacks. Only give it to people you trust.</p>
      </div>`;
    foot = `<button class="btn btn-danger" id="ps-unshare">Stop sharing</button>` + foot + `<button class="btn btn-primary" id="ps-publish">Publish update</button>`;
  } else {
    body = `
      <p class="setting-desc">This pack updates by itself from its owner. Installed version: <b>${info.ver}</b>.</p>
      <div class="setting-row-between">
        <div><h4>Freeze updates</h4><div class="setting-desc" style="margin:0;">Keep this version and stop installing updates.</div></div>
        <button id="ps-freeze" class="toggle ${info.frozen ? "on" : ""}"></button>
      </div>`;
    foot = `<button class="btn btn-secondary" id="ps-unlink">Unlink</button>` + foot + `<button class="btn btn-primary" id="ps-check">Check now</button>`;
  }
  root.classList.remove("hidden");
  root.innerHTML = `
    <div class="modal-box" style="max-width:520px;">
      <div class="modal-header"><h2>Auto-updating pack</h2><button class="icon-circle-btn" id="ps-x">✕</button></div>
      <div class="modal-body">${body}</div>
      <div class="modal-footer">${foot}</div>
    </div>`;
  root.onclick = (e) => {
    if (e.target === root) close();
  };
  document.getElementById("ps-x").onclick = close;
  document.getElementById("ps-close").onclick = close;
  const on = (id, fn) => {
    const el = document.getElementById(id);
    if (el) el.onclick = () => withBusyButton(el, fn);
  };
  const runTaskThen = async (r, doneMsg) => {
    if (!r || !r.ok) return r && toast(r.error || "Failed", true);
    if (!r.task_id) return toast(doneMsg);
    pollLoop();
    const t = await waitForTask(r.task_id, 3600000);
    if (t && t.error) return toast(t.error, true);
    return t;
  };
  on("ps-share", async () => {
    const hook = document.getElementById("ps-hook").value.trim();
    if (!/^https:\/\/(ptb\.|canary\.)?discord(app)?\.com\/api\/webhooks\//.test(hook)) return toast("Paste the Discord webhook URL first", true);
    const t = await runTaskThen(await safeCall(() => api().pack_share(name, hook), "Share failed"));
    if (t && t.result_path) {
      await copyTextToClipboard(t.result_path);
      toast("Shared! The code is copied: paste it to your friends.");
      openPackSyncDialog(name);
    }
  });
  on("ps-copy", async () => {
    await copyTextToClipboard(info.code);
    toast("Code copied");
  });
  on("ps-publish", async () => {
    const t = await runTaskThen(await safeCall(() => api().pack_publish(name), "Publish failed"));
    if (t) {
      toast(t.status || "Published");
      openPackSyncDialog(name);
    }
  });
  on("ps-unshare", async () => {
    const ok = await confirmModal({ title: "Stop sharing this pack?", message: "Your friends keep what they have, but get no more updates. The pack is deleted from Discord.", confirmLabel: "Stop sharing" });
    if (!ok) return;
    if (await runTaskThen(await safeCall(() => api().pack_unshare(name), "Failed"), "Stopped sharing")) close();
  });
  on("ps-check", async () => {
    const r = await safeCall(() => api().pack_check_update(name), "Check failed");
    if (r && r.offline) return toast("Could not reach Discord", true);
    if (!r || !r.task_id) return toast(r && r.ok ? "Already up to date" : (r && r.error) || "Check failed", !(r && r.ok));
    const t = await runTaskThen(r);
    if (t) {
      toast(t.status || "Updated");
      refreshInstancesOnly();
      openPackSyncDialog(name);
    }
  });
  const fr = document.getElementById("ps-freeze");
  if (fr)
    fr.onclick = async () => {
      const r = await safeCall(() => api().pack_set_frozen(name, !fr.classList.contains("on")), "Save failed");
      if (r && r.ok) fr.classList.toggle("on");
    };
  on("ps-unlink", async () => {
    const ok = await confirmModal({ title: "Unlink this pack?", message: "The instance stays as it is but stops receiving updates. You need the code again to relink it.", confirmLabel: "Unlink" });
    if (!ok) return;
    const r = await safeCall(() => api().pack_unshare(name), "Failed");
    if (r && r.ok) close();
  });
}

async function renderPackSyncCard(card, selectedInst) {
  if (!card) return;
  const res = await safeCall(() => api().pack_list(), "Could not read auto-updating packs");
  if (!card.isConnected || !res || !res.ok) return;
  const mine = res.packs.filter((p) => p.owner);
  const received = res.packs.filter((p) => !p.owner);
  const sel = res.packs.find((p) => p.name === selectedInst);
  const row = (p, right) => `
    <div class="settings-box" style="display:flex;align-items:center;justify-content:space-between;gap:10px;margin-top:8px;">
      <div style="min-width:0;">
        <div style="font-weight:700;">${esc(p.name)} <span class="tag">v${p.ver}</span>${p.changed ? ` <span class="tag">Unpublished changes</span>` : ""}</div>
      </div>
      <div style="display:flex;align-items:center;gap:8px;">${right}</div>
    </div>`;
  card.innerHTML = `
    <h3 style="margin-bottom:4px;">Auto-updating pack</h3>
    <p class="setting-desc">Your friends get your mod changes by themselves when they open the launcher or press Play. Their worlds, settings and own mods are never touched.</p>
    ${
      sel
        ? `<p class="setting-desc"><b>${esc(selectedInst)}</b> is already ${sel.owner ? "shared as an auto-updating pack" : "a pack you receive from a friend"} (see below).</p>`
        : `<div class="setting-block">
            <h4>Discord webhook</h4>
            <input id="sync-hook" class="input" placeholder="https://discord.com/api/webhooks/..." spellcheck="false" value="${esc(res.last_hook || "")}" />
            <p class="setting-desc">Discord: Server settings → Integrations → Webhooks → New webhook → Copy webhook URL. The pack is stored encrypted in that channel. Don't delete its message.</p>
          </div>
          <button id="sync-on" class="btn btn-primary">Turn on auto-update for ${esc(selectedInst)}</button>`
    }
    <h4 style="margin-top:16px;">Your auto-updating packs</h4>
    ${mine.length ? mine.map((p) => row(p, `
      <button class="btn btn-secondary btn-sm" data-sync-copy="${esc(p.name)}">Copy code</button>
      <button class="btn btn-secondary btn-sm" data-sync-pub="${esc(p.name)}">Publish update</button>
      <button class="toggle on" data-sync-off="${esc(p.name)}" title="Auto-update on"></button>`)).join("") : `<p class="setting-desc">None yet.</p>`}
    ${received.length ? `<h4 style="margin-top:16px;">Packs you receive</h4>` + received.map((p) => row(p, `
      <span class="setting-desc" style="margin:0;">Auto-update</span>
      <button class="toggle ${p.frozen ? "" : "on"}" data-sync-freeze="${esc(p.name)}" title="Auto-update"></button>`)).join("") : ""}
  `;
  const refresh = () => renderPackSyncCard(card, selectedInst);
  const runTask = async (r) => {
    if (!r || !r.ok) return r && toast(r.error || "Failed", true), null;
    pollLoop();
    const t = await waitForTask(r.task_id, 3600000);
    if (t && t.error) return toast(t.error, true), null;
    return t;
  };
  const on = document.getElementById("sync-on");
  if (on)
    on.onclick = () =>
      withBusyButton(on, async () => {
        const hook = document.getElementById("sync-hook").value.trim();
        if (!/^https:\/\/(ptb\.|canary\.)?discord(app)?\.com\/api\/webhooks\//.test(hook)) return toast("Paste the Discord webhook URL first", true);
        const t = await runTask(await safeCall(() => api().pack_share(selectedInst, hook), "Share failed"));
        if (t && t.result_path) {
          await copyTextToClipboard(t.result_path);
          toast("Auto-update on. The code is copied: paste it to your friends.");
        }
        refresh();
      });
  const pack = (n) => res.packs.find((p) => p.name === n);
  card.querySelectorAll("[data-sync-copy]").forEach((b) => {
    b.onclick = async () => {
      await copyTextToClipboard(pack(b.dataset.syncCopy).code);
      toast("Code copied: your friends paste it in Import");
    };
  });
  card.querySelectorAll("[data-sync-pub]").forEach((b) => {
    b.onclick = () =>
      withBusyButton(b, async () => {
        const t = await runTask(await safeCall(() => api().pack_publish(b.dataset.syncPub), "Publish failed"));
        if (t) toast(t.status || "Published");
        refresh();
      });
  });
  card.querySelectorAll("[data-sync-off]").forEach((b) => {
    b.onclick = async () => {
      const ok = await confirmModal({ title: "Turn off auto-update?", message: `Your friends keep what they have of "${b.dataset.syncOff}", but get no more updates. The pack is deleted from Discord and the old code stops working.`, confirmLabel: "Turn off" });
      if (!ok) return;
      await runTask(await safeCall(() => api().pack_unshare(b.dataset.syncOff), "Failed"));
      refresh();
    };
  });
  card.querySelectorAll("[data-sync-freeze]").forEach((b) => {
    b.onclick = async () => {
      const r = await safeCall(() => api().pack_set_frozen(b.dataset.syncFreeze, b.classList.contains("on")), "Save failed");
      if (r && r.ok) b.classList.toggle("on");
    };
  });
}
