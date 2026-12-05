"use strict";

// All file data stays in text nodes. Paths are never interpreted as HTML.
const $ = (id) => document.getElementById(id);
const state = {token: null, status: "idle", scan: null, history: [], demo_path: null};
const selected = new Set();
let activeTab = "analisis";
let pollTimer = null;
let renderedScanId = null;
let lastActionKey = null;
let pendingConfirmation = null;
let requesting = false;
const number = new Intl.NumberFormat("es-SV");

function bytes(value) {
  if (!Number.isFinite(value) || value < 0) return "—";
  if (value < 1024) return `${number.format(value)} B`;
  const units = ["KiB", "MiB", "GiB", "TiB"];
  let size = value / 1024;
  let index = 0;
  while (size >= 1024 && index < units.length - 1) {size /= 1024; index += 1;}
  return `${new Intl.NumberFormat("es-SV", {maximumFractionDigits: size < 10 ? 2 : 1}).format(size)} ${units[index]}`;
}

function icon(name, extraClass = "") {
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  svg.setAttribute("class", `icon ${extraClass}`.trim());
  svg.setAttribute("aria-hidden", "true");
  const use = document.createElementNS("http://www.w3.org/2000/svg", "use");
  use.setAttribute("href", `#i-${name}`);
  svg.append(use);
  return svg;
}

function element(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

function busy() {return requesting || state.status === "scanning" || state.status === "working";}

function notify(message, isError = false) {
  $("notice-text").textContent = message;
  $("notice").classList.toggle("error", isError);
  $("notice").hidden = false;
  $("notice").setAttribute("role", isError ? "alert" : "status");
}

function announce(message) {$("live-announcement").textContent = message;}

function setTab(tab) {
  if (!["analisis", "cuarentena", "como-funciona"].includes(tab)) tab = "analisis";
  activeTab = tab;
  document.querySelectorAll("[data-tab]").forEach((button) => {
    const current = button.dataset.tab === tab;
    button.classList.toggle("active", current);
    if (current) button.setAttribute("aria-current", "page");
    else button.removeAttribute("aria-current");
  });
  document.querySelectorAll(".tab-panel").forEach((panel) => {panel.hidden = panel.id !== `panel-${tab}`;});
  $("breadcrumb").textContent = {analisis: "Análisis de archivos", cuarentena: "Historial de cuarentena", "como-funciona": "Cómo funciona"}[tab];
  history.replaceState(null, "", `#${tab}`);
  window.scrollTo(0, 0);
  syncSelection();
}

function syncSelection() {
  let count = 0;
  let total = 0;
  const isBusy = busy();
  (state.scan?.groups || []).forEach((group) => {
    const chosen = group.files.filter((file) => selected.has(file.id)).length;
    group.files.forEach((file) => {
      const checked = selected.has(file.id);
      if (checked) {count += 1; total += group.size;}
      const checkbox = document.getElementById(`file-${file.id}`);
      if (!checkbox) return;
      checkbox.checked = checked;
      checkbox.disabled = isBusy || (!checked && chosen >= group.files.length - 1);
      const row = checkbox.closest(".file-row");
      row.classList.toggle("selected", checked);
      const badge = row.querySelector(".file-state");
      badge.replaceChildren(icon(checked ? "box" : "shield"), document.createTextNode(checked ? "Apartar" : "Conservar"));
      checkbox.title = checkbox.disabled && !isBusy ? "Al menos una copia debe conservarse en su ubicación." : "";
    });
  });
  $("selection-count").textContent = `${number.format(count)} ${count === 1 ? "copia seleccionada" : "copias seleccionadas"}`;
  $("selection-size").textContent = `${bytes(total)} para apartar · sin borrar`;
  $("selection-bar").hidden = count === 0 || activeTab !== "analisis" || isBusy;
  $("quarantine-button").disabled = count === 0 || isBusy;
  $("clear-selection").disabled = isBusy;
  $("suggest-button").disabled = !state.scan?.groups?.length || isBusy;
  $("export-button").disabled = !state.scan || isBusy;
  $("scan-button").disabled = !state.token || isBusy;
  $("demo-button").disabled = !state.token || isBusy;
  $("folder-path").disabled = isBusy;
  $("recursive").disabled = isBusy;
  $("scan-button").querySelector("span").textContent = isBusy ? "Procesando…" : "Analizar carpeta";
  document.querySelectorAll(".restore-button").forEach((button) => {button.disabled = isBusy;});
}

function renderGroups() {
  const container = $("groups");
  container.replaceChildren();
  (state.scan?.groups || []).forEach((group, index) => {
    const card = element("article", "group-card");
    const header = element("div", "group-header");
    const fileIcon = element("span", "file-type-icon");
    fileIcon.append(icon("file"));
    const details = element("div");
    details.append(element("h3", "group-title", `Grupo ${String(index + 1).padStart(2, "0")} · Contenido idéntico`), element("p", "group-description", `${number.format(group.files.length)} archivos · ${bytes(group.size)} por archivo`));
    const reclaim = element("div", "group-reclaim", bytes(group.reclaimable_bytes));
    reclaim.append(element("small", "", "en copias adicionales"));
    header.append(fileIcon, details, reclaim);
    card.append(header);
    group.files.forEach((file) => {
      const row = element("div", "file-row");
      const check = document.createElement("input");
      check.type = "checkbox";
      check.id = `file-${file.id}`;
      check.setAttribute("aria-label", `Apartar ${file.relative_path}`);
      check.addEventListener("change", () => {
        if (check.checked) {
          const chosen = group.files.filter((item) => selected.has(item.id)).length;
          if (chosen >= group.files.length - 1) {
            check.checked = false;
            notify("Debes conservar al menos una copia de cada grupo.");
            return;
          }
          selected.add(file.id);
        } else selected.delete(file.id);
        syncSelection();
      });
      const info = element("div", "file-info");
      const name = element("label", "file-name", file.name);
      name.htmlFor = check.id;
      name.title = file.name;
      const path = element("span", "file-path", file.relative_path);
      path.title = file.path || file.relative_path;
      info.append(name, path);
      row.append(check, icon("file"), info, element("span", "file-size", bytes(group.size)), element("span", "file-state"));
      card.append(row);
    });
    const footer = element("div", "group-footer");
    const hash = element("details", "hash-details");
    hash.append(element("summary", "", `SHA-256 · ${group.sha256.slice(0, 12)}…`), element("code", "", group.sha256));
    footer.append(hash, element("span", "preserve-note", "Siempre se conserva una copia"));
    card.append(footer);
    container.append(card);
  });
}

function renderHistory() {
  const items = state.history || [];
  const restorable = new Set(["quarantined", "partial", "preparing", "restoring"]);
  const active = items.filter((item) => restorable.has(item.status));
  $("history-badge").textContent = number.format(active.length);
  $("history-badge").hidden = active.length === 0;
  $("history-empty").hidden = items.length > 0;
  $("history-root").textContent = state.scan ? `Carpeta: ${state.scan.root}` : "Analiza una carpeta para ver sus operaciones anteriores.";
  const container = $("history-list");
  container.replaceChildren();
  items.forEach((item) => {
    const card = element("article", "history-card");
    const symbol = element("span", "history-icon");
    symbol.append(icon(item.status === "restored" ? "check" : "box"));
    const details = element("div", "history-info");
    const date = new Date(item.created_at);
    const dateText = Number.isNaN(date.getTime()) ? item.created_at : date.toLocaleString("es-SV", {dateStyle:"medium",timeStyle:"short"});
    details.append(element("h3", "", `${number.format(item.moved_files)} ${item.moved_files === 1 ? "archivo" : "archivos"} · ${bytes(item.moved_bytes)}`), element("p", "", dateText), element("code", "", `Operación ${item.id.slice(0, 12)}`));
    card.append(symbol, details);
    if (item.status === "restored" || item.status === "rolled_back") {
      card.append(element("span", "tag", item.status === "restored" ? "RESTAURADO" : "REVERTIDO"));
    } else if (restorable.has(item.status)) {
      const restore = element("button", "button secondary small restore-button", "Restaurar");
      restore.type = "button";
      restore.prepend(icon("restore"));
      restore.addEventListener("click", () => confirmRestore(item));
      card.append(restore);
    }
    container.append(card);
  });
}

function render() {
  const scan = state.scan;
  const isBusy = busy();
  const server = state.server_info;
  $("server-strip").hidden = !server;
  if (server) {
    $("server-summary").textContent = server.lan_url ? `Red local: ${server.lan_url} | SFTP: ${server.lan_ip}:${server.sftp_port}` : `SFTP · puerto ${server.sftp_port} | Web · puerto ${server.web_port}`;
    const address = `http://${window.location.hostname}:${server.web_port}`;
    $("server-client").href = address + "/web/client";
    $("server-admin").href = address + "/web/admin";
    $("shared-folder").disabled = isBusy;
  }
  $("duplicate-meter").hidden = !scan || isBusy;
  const proportion = scan && scan.files_scanned ? 100 * scan.duplicate_files / scan.files_scanned : 0;
  $("duplicate-progress").value = proportion;
  $("duplicate-meter-text").textContent = `${new Intl.NumberFormat("es-SV", {maximumFractionDigits: 1}).format(proportion)} %`;
  if (renderedScanId !== (scan?.id || null)) {
    selected.clear();
    renderedScanId = scan?.id || null;
    renderGroups();
  }
  $("stat-files").textContent = scan ? number.format(scan.files_scanned) : "—";
  $("stat-groups").textContent = scan ? number.format(scan.duplicate_groups) : "—";
  $("stat-copies").textContent = scan ? number.format(scan.duplicate_files) : "—";
  $("stat-space").textContent = scan ? bytes(scan.reclaimable_bytes) : "—";
  $("demo-button").hidden = !state.demo_path;
  $("demo-chip").hidden = !(scan && state.demo_path && scan.root === state.demo_path);
  $("result-count").hidden = !scan;
  $("result-count").textContent = scan ? number.format(scan.duplicate_groups) : "0";
  $("busy-state").hidden = !isBusy;
  $("groups").hidden = isBusy;
  $("empty-state").hidden = isBusy || !!scan?.groups?.length;
  $("busy-title").textContent = state.status === "working" ? "Aplicando los cambios…" : "Comparando el contenido…";
  $("busy-description").textContent = state.status === "working" ? "Verificando el contenido y actualizando el análisis. No cierres el programa." : "Los archivos grandes pueden tardar un poco. Puedes dejar esta ventana abierta.";
  if (scan) {
    $("result-subtitle").textContent = scan.groups.length ? "Revisa las copias y marca solo las que quieras apartar." : "No se encontraron copias exactas entre los archivos revisados.";
    $("empty-title").textContent = "Todo claro por aquí.";
    $("empty-description").textContent = "No hay grupos duplicados en este análisis. Puedes revisar otra carpeta cuando quieras.";
    $("scan-time").textContent = `${number.format(scan.files_hashed)} archivos comparados con SHA-256 · ${Number(scan.elapsed_seconds).toFixed(2)} s`;
    const warnings = scan.warnings || [];
    $("warnings").hidden = !warnings.length || isBusy;
    $("warnings-title").textContent = `${number.format(warnings.length)} ${warnings.length === 1 ? "observación del análisis" : "observaciones del análisis"}`;
    $("warnings-list").replaceChildren(...warnings.map((warning) => element("li", "", warning)));
  }
  $("scan-meta").hidden = !scan || isBusy;
  renderHistory();
  syncSelection();
}

async function fetchState() {
  clearTimeout(pollTimer);
  try {
    const response = await fetch("/api/state", {cache:"no-store"});
    if (!response.ok) throw new Error("No se pudo obtener el estado del programa.");
    const data = await response.json();
    const previousStatus = state.status;
    Object.assign(state, data);
    if (!$("folder-path").value && (state.scan?.root || state.demo_path)) $("folder-path").value = state.scan?.root || state.demo_path;
    if (state.error) notify(state.error, true);
    if (state.last_action && !state.error) {
      const actionKey = JSON.stringify(state.last_action);
      if (actionKey !== lastActionKey) {
        lastActionKey = actionKey;
        const action = state.last_action;
        const restored = action.status === "restored" || action.action === "restore";
        notify(restored ? "Archivos restaurados en sus ubicaciones originales. El análisis está actualizado." : "Copias apartadas en cuarentena. Puedes restaurarlas desde la sección Cuarentena. Siguen ocupando espacio en el disco.");
      }
    }
    render();
    if ((previousStatus === "scanning" || previousStatus === "working") && !busy()) announce("Operación finalizada. Los resultados están actualizados.");
    if (busy()) pollTimer = setTimeout(fetchState, 700);
  } catch (error) {
    requesting = false;
    state.status = "error";
    render();
    notify("No hay respuesta del programa local. Comprueba que la terminal de ArchivoClaro siga abierta y vuelve a cargar la página.", true);
  }
}

async function post(path, payload, workingStatus) {
  if (busy() || !state.token) return;
  requesting = true;
  state.status = workingStatus;
  $("notice").hidden = true;
  render();
  try {
    const response = await fetch(path, {method:"POST", headers:{"Content-Type":"application/json","X-ArchivoClaro-Token":state.token}, body:JSON.stringify(payload)});
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || "No se pudo completar la operación.");
    requesting = false;
    await fetchState();
  } catch (error) {
    requesting = false;
    state.status = "error";
    render();
    notify(error.message || "No se pudo conectar con el programa local.", true);
  }
}

function showConfirmation({title, description, detail, note, label, action}) {
  $("dialog-title").textContent = title;
  $("dialog-description").textContent = description;
  $("dialog-detail").textContent = detail;
  $("dialog-note").textContent = note;
  $("confirm-action").textContent = label;
  pendingConfirmation = action;
  $("confirm-dialog").returnValue = "";
  $("confirm-dialog").showModal();
}

function confirmQuarantine() {
  if (!selected.size || !state.scan || busy()) return;
  const ids = [...selected];
  let size = 0;
  const names = [];
  state.scan.groups.forEach((group) => group.files.forEach((file) => {if (selected.has(file.id)) {size += group.size; names.push(file.relative_path);}}));
  const preview = names.slice(0, 5).join("\n") + (names.length > 5 ? `\n… y ${names.length - 5} más` : "");
  showConfirmation({
    title:"¿Apartar las copias seleccionadas?",
    description:`Se moverán ${ids.length} ${ids.length === 1 ? "archivo" : "archivos"} (${bytes(size)}) a .archivoclaro-quarantine. Al menos una copia de cada grupo permanecerá en su lugar.`,
    detail:`Carpeta: ${state.scan.root}\n\n${preview}`,
    note:"Esta acción no elimina archivos ni libera espacio en el disco. Puedes devolver las copias a su ubicación desde Cuarentena.",
    label:`Apartar ${ids.length} ${ids.length === 1 ? "archivo" : "archivos"}`,
    action:() => post("/api/quarantine", {scan_id:state.scan.id, file_ids:ids}, "working")
  });
}

function confirmRestore(item) {
  if (busy()) return;
  showConfirmation({
    title:"¿Restaurar esta operación?",
    description:`Los archivos apartados volverán a sus ubicaciones originales dentro de la carpeta analizada.`,
    detail:`Carpeta: ${item.root}\nOperación: ${item.id}\n${item.moved_files} archivos · ${bytes(item.moved_bytes)}`,
    note:"Si ya existe un archivo en una ubicación de destino, ArchivoClaro detendrá la restauración para evitar sobrescribirlo.",
    label:"Restaurar archivos",
    action:() => post("/api/restore", {root:item.root, operation_id:item.id}, "working")
  });
}

document.querySelectorAll("[data-tab]").forEach((button) => button.addEventListener("click", () => setTab(button.dataset.tab)));
document.querySelector(".brand").addEventListener("click", (event) => {event.preventDefault(); setTab("analisis");});
$("scan-form").addEventListener("submit", (event) => {
  event.preventDefault();
  const path = $("folder-path").value.trim();
  if (!path) return;
  selected.clear();
  post("/api/scan", {path, recursive:$("recursive").checked}, "scanning");
});
$("shared-folder").addEventListener("click", () => {
  if (!state.server_info || busy()) return;
  setTab("analisis");
  $("folder-path").value = state.server_info.root;
  $("recursive").checked = true;
  selected.clear();
  post("/api/scan", {path: state.server_info.root, recursive: true}, "scanning");
});
$("demo-button").addEventListener("click", () => {
  if (!state.demo_path) return;
  $("folder-path").value = state.demo_path;
  $("recursive").checked = true;
  selected.clear();
  post("/api/scan", {path:state.demo_path, recursive:true}, "scanning");
});
$("suggest-button").addEventListener("click", () => {
  selected.clear();
  (state.scan?.groups || []).forEach((group) => group.files.slice(1).forEach((file) => selected.add(file.id)));
  syncSelection();
  announce("Copias adicionales marcadas. Revisa la selección antes de apartarlas.");
});
$("clear-selection").addEventListener("click", () => {selected.clear(); syncSelection();});
$("quarantine-button").addEventListener("click", confirmQuarantine);
$("export-button").addEventListener("click", () => {if (state.scan && !busy()) window.location.assign("/api/export.csv");});
$("dismiss-notice").addEventListener("click", () => {$("notice").hidden = true;});
$("confirm-dialog").addEventListener("close", () => {
  const action = pendingConfirmation;
  pendingConfirmation = null;
  if ($("confirm-dialog").returnValue === "confirm" && action) action();
});
setTab(window.location.hash.slice(1) || "analisis");
fetchState();
