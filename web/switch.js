import { app } from "/scripts/app.js";

const TYPE = "ElvaxSwitch";
const vue = () => app.ui.settings.getSettingValue("Comfy.VueNodes.Enabled");

export function installSwitch(node, reversed = false) {
    const slots = reversed ? "outputs" : "inputs";
    const isConnected = slot => reversed ? !!slot.links?.length : slot.link != null;
    const isSelected = slot => reversed ? node.outputs.indexOf(slot) + 1 === active.value : slot.name === `input_${active.value}`;
    node.drawBadges = () => {};
    node.properties ??= {};
    node.properties.switch_labels ??= {};
    const active = node.widgets.find(w => w.name === (reversed ? "active_output" : "active_input"));
    active.hidden = true;
    active.options = { ...active.options, socketless: true };
    active.computeSize = () => [0, -4];
    const rows = new Map();
    const compact = () => !!node.properties.switch_compact;
    const toggleX = () => 30;
    const measure = document.createElement("canvas").getContext("2d");
    measure.font = "12px sans-serif";
    const contentHeight = () => {
      if (vue()) return Math.max(1, node[slots].length) * 26 + 16;
      const last = (node[slots]?.length || 1) - 1;
      return node.getConnectionPos(!reversed, last)[1] - node.pos[1] + 12;
    };
    const minimumWidth = () => compact() ? 60 : Math.ceil(Math.max(0, ...(node[slots] || []).map(input => measure.measureText(label(input)).width)) + 84);
    const fitLabels = () => {
      if (!compact()) node.setSize([minimumWidth(), contentHeight()]);
      node.graph?.setDirtyCanvas(true, true);
    };
    node.computeSize = function (...args) {
      return [minimumWidth(), contentHeight()];
    };
    const resize = node.onResize;
    node.onResize = function (size) {
      resize?.call(this, size);
      size[1] = contentHeight();
      this.size[1] = size[1];
      size[0] = minimumWidth();
      this.size[0] = size[0];
    };
    const toggleCompact = () => {
      editor?.blur();
      node.properties.switch_compact = !compact();
      refresh(false);
      node.setSize([minimumWidth(), contentHeight()]);
      node.graph?.setDirtyCanvas(true, true);
    };
    let pending;
    let editor;
    let stopDrag;
    const startDrag = event => {
      stopDrag?.();
      const move = e => {
        if ((e.buttons & 1) === 0) { stopDrag?.(); return; }
        const rect = app.canvas.canvas.getBoundingClientRect();
        const y = (e.clientY - rect.top) / app.canvas.ds.scale - app.canvas.ds.offset[1];
        let closest;
        let distance = Infinity;
        for (let i = 0; i < node[slots].length; i++) {
          const input = node[slots][i];
          if (!isConnected(input)) continue;
          const box = vue() ? rows.get(input.name)?.toggle.getBoundingClientRect() : null;
          const delta = Math.abs(box ? e.clientY - (box.top + box.height / 2) : y - node.getConnectionPos(!reversed, i)[1]);
          if (delta < distance) { closest = input; distance = delta; }
        }
        if (closest && !isSelected(closest)) select(closest);
        e.preventDefault();
      };
      stopDrag = () => {
        window.removeEventListener("pointermove", move, true);
        window.removeEventListener("pointerup", stopDrag, true);
        window.removeEventListener("mouseup", stopDrag, true);
        window.removeEventListener("pointercancel", stopDrag, true);
        window.removeEventListener("blur", stopDrag, true);
        stopDrag = null;
      };
      window.addEventListener("pointermove", move, true);
      window.addEventListener("pointerup", stopDrag, { capture: true, once: true });
      window.addEventListener("mouseup", stopDrag, { capture: true, once: true });
      window.addEventListener("pointercancel", stopDrag, { capture: true, once: true });
      window.addEventListener("blur", stopDrag, { capture: true, once: true });
      event.preventDefault();
    };
    const editLabel = (input, index) => {
      if (!isConnected(input)) return;
      editor?.blur();
      const canvas = app.canvas.canvas;
      const text = document.createElement("input");
      editor = text;
      text.value = label(input);
      text.style.cssText = "position:fixed;z-index:10000;box-sizing:border-box;background:#25272a;color:#ddd;border:1px solid #62666b;border-radius:4px;padding:0 2px;outline:none;box-shadow:none;transform-origin:top left;font:12px sans-serif";
      let frame;
      const positionEditor = () => {
        if (!text.isConnected) return;
        const slot = node[slots].indexOf(input);
        if (slot < 0 || !isConnected(input)) { text.blur(); return; }
        const rect = canvas.getBoundingClientRect();
        const ds = app.canvas.ds;
        const position = node.getConnectionPos(!reversed, slot);
        text.style.left = `${rect.left + (node.pos[0] + 48 + ds.offset[0]) * ds.scale}px`;
        text.style.top = `${rect.top + (position[1] - 10 + ds.offset[1]) * ds.scale}px`;
        text.style.width = `${Math.max(20, node.size[0] - 72)}px`;
        text.style.height = "20px";
        text.style.transform = `scale(${ds.scale})`;
        frame = requestAnimationFrame(positionEditor);
      };
      let cancelled = false;
      text.addEventListener("pointerdown", e => e.stopPropagation());
      text.addEventListener("keydown", e => {
        e.stopPropagation();
        if (e.key === "Escape") { cancelled = true; text.blur(); }
        if (e.key === "Enter") text.blur();
      });
      text.addEventListener("blur", () => {
        cancelAnimationFrame(frame);
        if (!cancelled) {
          node.properties.switch_labels[input.name] = text.value.trim();
          fitLabels();
        }
        text.remove();
        if (editor === text) editor = null;
        node.graph?.setDirtyCanvas(true, true);
      }, { once: true });
      document.body.append(text);
      positionEditor();
      text.focus(); text.select();
    };
    const sourceName = input => {
      const link = node.graph?.links?.[reversed ? input.links?.[0] : input.link];
      const source = link && node.graph.getNodeById(reversed ? link.target_id : link.origin_id);
      const output = reversed ? source?.inputs?.[link.target_slot] : source?.outputs?.[link.origin_slot];
      return output?.label || output?.name || output?.type || "input";
    };
    const label = input => {
      if (!isConnected(input)) return "(empty)";
      if (node.properties.switch_labels[input.name]) return node.properties.switch_labels[input.name];
      const name = sourceName(input);
      let count = 0;
      for (const slot of node[slots]) {
        if (isConnected(slot) && sourceName(slot) === name) count++;
        if (slot === input) break;
      }
      return count > 1 ? `${name}_${count}` : name;
    };
    const select = input => {
      if (!isConnected(input)) return;
      active.value = reversed ? node[slots].indexOf(input) + 1 : Number(input.name.split("_")[1]);
      refresh(false);
      node.graph?.setDirtyCanvas(true, true);
    };
    const refresh = (resize = true) => {
      node.resizable = false;
      const controlSlot = node.inputs?.findIndex(input => input.name === (reversed ? "active_output" : "active_input"));
      if (controlSlot >= 0) node.removeInput(controlSlot);
      if (!vue() && rows.size) {
        for (const row of rows.values()) {
          row.widget.onRemove?.();
          const index = node.widgets.indexOf(row.widget);
          if (index !== -1) node.widgets.splice(index, 1);
        }
        rows.clear();
      }
      for (const output of (reversed ? node.inputs : node.outputs) || []) output.label = " ";
      const inputs = node[slots] || [];
      const selectedSlot = reversed ? inputs[active.value - 1] : null;
      const used = inputs.filter(i => isConnected(i));
      for (let i = inputs.length - 1; i >= 0; i--) {
        if (!isConnected(inputs[i]) && (i !== inputs.length - 1 || inputs.slice(0, i).some(slot => !isConnected(slot)))) {
          const name = inputs[i].name;
          delete node.properties.switch_labels[name];
          const row = rows.get(name);
          if (row) {
            node.removeWidget(node.widgets.indexOf(row.widget));
            rows.delete(name);
          }
          (reversed ? node.removeOutput(i) : node.removeInput(i));
        }
      }
      if ((!inputs.length || isConnected(inputs[inputs.length - 1])) && inputs.length < 32) {
        const names = new Set(inputs.map(input => input.name));
        let index = 1;
        while (names.has(`input_${index}`)) index++;
        (reversed ? node.addOutput(`input_${index}`, "*") : node.addInput(`input_${index}`, "*"));
      }
      if (reversed && selectedSlot && inputs.includes(selectedSlot) && isConnected(selectedSlot)) {
        active.value = inputs.indexOf(selectedSlot) + 1;
      }
      if (used.length && !used.some(i => isSelected(i))) {
        active.value = reversed ? node[slots].indexOf(used[0]) + 1 : Number(used[0].name.split("_")[1]);
      }
      for (const input of node[slots]) {
        delete input.widget;
        input.type = "*";
        if (!vue()) delete input.pos;
        if (!isConnected(input) || isSelected(input)) {
          delete input.color_on;
          delete input.color_off;
        } else {
          input.color_on = input.color_off = "#4c4e52";
        }
        input.label = "\u200b";
        if (!vue()) continue;
        let row = rows.get(input.name);
        if (!row) {
          const element = document.createElement("div");
          element.style.cssText = "display:flex;align-items:center;gap:9px;padding:0 24px 0 19px;height:26px;box-sizing:border-box;width:100%;pointer-events:none";
          const text = document.createElement("input");
          text.style.cssText = "min-width:0;flex:0 1 auto;background:transparent;border:0;padding:0;color:var(--input-text,#ddd);font:12px sans-serif;outline:none;pointer-events:auto";
          text.addEventListener("pointerdown", e => e.stopPropagation());
          text.readOnly = true;
          text.addEventListener("click", () => { if (text.readOnly) select(input); });
          text.addEventListener("dblclick", e => {
            e.stopPropagation();
            if (!isConnected(input)) return;
            text.readOnly = false;
            text.style.background = "#25272a";
            text.style.borderRadius = "4px";
            text.style.outline = "1px solid #62666b";
            text.focus(); text.select();
          });
          text.addEventListener("blur", () => {
            text.readOnly = true;
            text.style.background = "transparent";
            text.style.outline = "none";
          });
          text.addEventListener("input", () => {
            if (!isConnected(input)) return;
            node.properties.switch_labels[input.name] = text.value;
            fitLabels();
            node.graph?.setDirtyCanvas(true, true);
          });
          text.addEventListener("keydown", e => { e.stopPropagation(); if (e.key === "Enter") text.blur(); });
          const toggle = document.createElement("button");
          toggle.style.cssText = "display:flex;align-items:center;justify-content:center;flex:none;width:22px;height:22px;border:1px solid #44474b;border-radius:6px;cursor:pointer;padding:0;pointer-events:auto;transition:background .12s,border-color .12s";
          toggle.addEventListener("pointerdown", e => {
            e.stopPropagation();
            if (e.button === 0 && isConnected(input)) { select(input); startDrag(e); }
          });
          toggle.addEventListener("click", () => { if (!isConnected(input)) toggleCompact(); });
          element.append(toggle, text);
          const widget = node.addDOMWidget(input.name, "elvax_switch_row", element, { serialize: false, hideOnZoom: false });
          widget.computeSize = () => [0, 26];
          widget.computeLayoutSize = () => ({ minHeight: 26, maxHeight: 26 });
          row = { text, toggle, widget, element };
          rows.set(input.name, row);
        }
        if (!isConnected(input)) row.text.readOnly = true;
        row.text.title = !isConnected(input) ? "Connect an input" : "Click to select. Double-click to rename.";
        row.text.style.cursor = !isConnected(input) ? "default" : "pointer";
        row.text.style.color = isConnected(input) && isSelected(input) ? "var(--input-text,#ddd)" : "#777";
        row.text.style.display = compact() ? "none" : "";
        row.text.style.width = `${measure.measureText(label(input)).width + 4}px`;
        row.text.style.pointerEvents = isConnected(input) ? "auto" : "none";
        row.element.style.justifyContent = "flex-start";
        if (document.activeElement !== row.text) row.text.value = label(input);
        const selected = isSelected(input);
        const empty = !isConnected(input);
        const icon = empty ? (compact() ? '<path d="M5 9V5h4M11 5h4v4M15 11v4h-4M9 15H5v-4"/>' : '<path d="M6 10h8"/>') : (selected ? '<circle cx="10" cy="10" r="3" fill="currentColor" stroke="none"/>' : '<circle cx="10" cy="10" r="3"/>');
        row.toggle.innerHTML = `<svg width="16" height="16" viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${icon}</svg>`;
        row.toggle.style.visibility = "visible";
        row.toggle.disabled = false;
        row.toggle.title = !isConnected(input) ? (compact() ? "Expand node" : "Minimize node") : selected ? "Selected input" : "Select input";
        row.toggle.style.background = empty ? "#25272a" : selected ? "#45474a" : "#292b2e";
        row.toggle.style.borderColor = empty ? "#44474b" : selected ? "#a5a7aa" : "#56585c";
        row.toggle.style.color = empty ? "#d6d9dc" : selected ? "#eceef0" : "#898c90";
        if (!empty) {
          const connected = node[slots].filter(slot => isConnected(slot));
          const first = connected[0] === input;
          const last = connected[connected.length - 1] === input;
          row.toggle.style.height = "26px";
          row.toggle.style.width = "22px";
          row.toggle.style.background = "#25272a";
          row.toggle.style.borderColor = "#44474b";
          row.toggle.style.borderWidth = `${first ? 1 : 0}px 1px ${last ? 1 : 0}px`;
          row.toggle.style.borderRadius = `${first ? "6px 6px" : "0 0"} ${last ? "6px 6px" : "0 0"}`;
          row.toggle.innerHTML = selected
            ? '<svg width="18" height="18" viewBox="0 0 18 18" aria-hidden="true"><rect x="3" y="3" width="12" height="12" rx="3" fill="#d6d9dc"/></svg>'
            : '<svg width="18" height="18" viewBox="0 0 18 18" aria-hidden="true"><circle cx="9" cy="9" r="2" fill="#72767a"/></svg>';
        } else {
          row.toggle.style.height = row.toggle.style.width = "22px";
          row.toggle.style.borderWidth = "1px";
          row.toggle.style.borderRadius = "6px";
        }
      }
      for (const [name, row] of rows) {
        if (!node[slots].some(i => i.name === name)) {
          node.removeWidget(node.widgets.indexOf(row.widget));
          rows.delete(name);
        }
      }
      if (vue()) node[slots] = [...node[slots]];
      if (resize) node.setSize([minimumWidth(), contentHeight()]);
    };
    const connections = node.onConnectionsChange;
    const connectInput = node.onConnectInput;
    node.onConnectInput = function (slot, type, output, source, sourceSlot) {
      if (this.inputs[slot]?.name === (reversed ? "active_output" : "active_input")) return false;
      if (!reversed && this.inputs[slot]?.name.startsWith("input_")) {
        this.inputs[slot].type = "*";
        delete this.inputs[slot].widget;
        return true;
      }
      return connectInput?.call(this, slot, type, output, source, sourceSlot);
    };
    node.onConnectionsChange = function (...args) {
      const result = connections?.apply(this, args);
      clearTimeout(pending);
      pending = setTimeout(refresh, 0);
      return result;
    };
    const configure = node.onConfigure;
    node.onConfigure = function (...args) {
      const result = configure?.apply(this, args);
      node.properties.switch_labels ??= {};
      clearTimeout(pending);
      pending = setTimeout(refresh, 0);
      return result;
    };
    const draw = node.onDrawForeground;
    node.onDrawForeground = function (ctx, ...args) {
      draw?.call(this, ctx, ...args);
      if (vue() || this.flags.collapsed) return;
      ctx.font = "12px sans-serif";
      const connected = this[slots].map((input, index) => isConnected(input) ? index : -1).filter(index => index >= 0);
      if (connected.length) {
        const top = this.getConnectionPos(!reversed, connected[0])[1] - this.pos[1] - 8;
        const bottom = this.getConnectionPos(!reversed, connected[connected.length - 1])[1] - this.pos[1] + 8;
        ctx.save();
        ctx.fillStyle = "#25272a";
        ctx.strokeStyle = "#44474b";
        ctx.lineWidth = 1;
        ctx.beginPath(); ctx.roundRect(toggleX() - 7, top, 14, bottom - top, 4);
        ctx.fill(); ctx.stroke();
        ctx.restore();
      }
      for (let i = 0; i < this[slots].length; i++) {
        const y = this.getConnectionPos(!reversed, i)[1] - this.pos[1];
        ctx.save();
        ctx.beginPath(); ctx.rect(48, y - 9, this.size[0] - 72, 18); ctx.clip();
        ctx.fillStyle = isConnected(this[slots][i]) && isSelected(this[slots][i]) ? "#ddd" : "#777";
        if (!compact()) ctx.fillText(label(this[slots][i]), 50, y + 4);
        ctx.restore();
        const x = toggleX();
        const empty = !isConnected(this[slots][i]);
        const selected = !empty && isSelected(this[slots][i]);
        ctx.save();
        ctx.lineWidth = 1;
        ctx.fillStyle = empty ? "#25272a" : selected ? "#45474a" : "#292b2e";
        ctx.strokeStyle = empty ? "#44474b" : selected ? "#a5a7aa" : "#56585c";
        if (empty || selected) {
          if (selected) {
            ctx.fillStyle = "#d6d9dc"; ctx.strokeStyle = "#d6d9dc";
          }
          const half = selected ? 4.5 : 7;
          ctx.beginPath(); ctx.roundRect(x - half, y - half, half * 2, half * 2, selected ? 2.5 : 4); ctx.fill(); ctx.stroke();
        }
        ctx.strokeStyle = empty ? "#d6d9dc" : "#898c90";
        ctx.fillStyle = "#eceef0";
        if (!isConnected(this[slots][i])) {
          ctx.beginPath();
          if (compact()) {
            ctx.moveTo(x - 1, y - 3); ctx.lineTo(x - 3, y - 3); ctx.lineTo(x - 3, y - 1);
            ctx.moveTo(x + 1, y - 3); ctx.lineTo(x + 3, y - 3); ctx.lineTo(x + 3, y - 1);
            ctx.moveTo(x + 3, y + 1); ctx.lineTo(x + 3, y + 3); ctx.lineTo(x + 1, y + 3);
            ctx.moveTo(x - 1, y + 3); ctx.lineTo(x - 3, y + 3); ctx.lineTo(x - 3, y + 1);
          } else { ctx.moveTo(x - 3, y); ctx.lineTo(x + 3, y); }
          ctx.stroke();
          ctx.restore();
          continue;
        }
        if (!selected) {
          ctx.fillStyle = "#72767a";
          ctx.beginPath(); ctx.arc(x, y, 2, 0, Math.PI * 2); ctx.fill();
        }
        ctx.restore();
      }
    };
    const down = node.onMouseDown;
    node.onMouseDown = function (event, pos, ...args) {
      if (!vue() && event.button === 0 && !this.flags.collapsed) {
        for (let i = 0; i < this[slots].length; i++) {
          const y = this.getConnectionPos(!reversed, i)[1] - this.pos[1];
          const input = this[slots][i];
          const toggleHit = Math.hypot(pos[0] - toggleX(), pos[1] - y) <= 8;
          const labelHit = !compact() && isConnected(input) && Math.abs(pos[1] - y) <= 8 &&
            pos[0] >= 50 && pos[0] <= Math.min(50 + measure.measureText(label(input)).width, this.size[0] - 24);
          if (!toggleHit && !labelHit) continue;
          if (!isConnected(input)) toggleCompact();
          else { select(input); if (toggleHit) startDrag(event); }
          return true;
        }
      }
      return down?.call(this, event, pos, ...args);
    };
    const doubleClick = node.onDblClick;
    node.onDblClick = function (event, pos, ...args) {
      if (!vue() && pos && !this.flags.collapsed && !compact()) {
        for (let i = 0; i < this[slots].length; i++) {
          const y = this.getConnectionPos(!reversed, i)[1] - this.pos[1];
          if (Math.abs(pos[1] - y) <= 8 && pos[0] >= 50 &&
              pos[0] <= Math.min(50 + measure.measureText(label(this[slots][i])).width, this.size[0] - 24)) {
            editLabel(this[slots][i], i);
            return true;
          }
        }
      }
      return doubleClick?.call(this, event, pos, ...args);
    };
    const removed = node.onRemoved;
    node.onRemoved = function (...args) { stopDrag?.(); clearTimeout(pending); editor?.remove(); editor = null; return removed?.apply(this, args); };
    queueMicrotask(refresh);
    node.elvaxRefreshSwitch = refresh;
}

app.registerExtension({
  name: "elvax.switch",
  setup() {
    const selector = ':is(.lg-node:has([node-type="ElvaxSwitch"]),.lg-node:has([node-type="ElvaxReverseSwitch"]))';
    const style = document.createElement("style");
    style.textContent = `
      ${selector} { min-width:0 !important; min-height:0 !important; --min-node-width:0px !important; }
      ${selector} [data-testid="node-inner-wrapper"] { min-width:0 !important; min-height:0 !important; border-radius:${LiteGraph.ROUND_RADIUS}px !important; }
      ${selector} [data-testid^="node-body-"] { position:relative; padding:8px 0 !important; gap:0 !important; border-radius:${LiteGraph.ROUND_RADIUS}px !important; }
      ${selector} [data-testid^="node-body-"] > .mt-auto { display:none !important; }
      ${selector} [data-testid^="node-body-"] > .flex.justify-between { position:absolute; inset:0; pointer-events:none; }
      ${selector} .lg-slot { position:absolute; height:0; padding:0 !important; pointer-events:auto; }
      ${selector} .lg-slot--input { left:0; }
      ${selector} .lg-slot--output { right:0; }
      ${selector} .lg-slot { font-size:0 !important; }
      ${selector} .lg-node-widgets { padding:0 !important; gap:0 !important; pointer-events:none; }
      ${selector} .lg-node-widget { padding:0 !important; margin:0 !important; min-height:0 !important; pointer-events:none; }
      ${selector} .lg-node-widget > :first-child { display:none !important; }
      ${selector} [node-type] { width:100%; min-width:0 !important; pointer-events:none; }
    ` + Array.from({ length:32 }, (_, i) => `${selector} .lg-slot:nth-child(${i + 1}) { top:${21 + i * 26}px; }`).join("\n");
    document.head.append(style);
    let previous = vue();
    setInterval(() => {
      const current = vue();
      if (current === previous) return;
      previous = current;
      for (const node of app.graph?._nodes || []) node.elvaxRefreshSwitch?.();
      app.graph?.setDirtyCanvas(true, true);
    }, 300);
  },
  beforeRegisterNodeDef(nodeType, nodeData) {
    if ([TYPE, "ElvaxReverseSwitch"].includes(nodeData.name)) nodeType.title_mode = LiteGraph.NO_TITLE;
  },
  nodeCreated(node) {
    if (node.comfyClass === TYPE) installSwitch(node);
    if (node.comfyClass === "ElvaxReverseSwitch") installSwitch(node, true);
  },
});
