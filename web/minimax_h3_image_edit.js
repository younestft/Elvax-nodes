import { app } from "/scripts/app.js";

const NODE_TYPE = "ElvaxMiniMaxH3ImageEdit";
let aspectRatios = {};

function alignedSize(value) {
  const units = value / 32;
  const lower = Math.floor(units);
  const rounded = units - lower === 0.5 ? lower + lower % 2 : Math.round(units);
  return Math.max(32, rounded * 32);
}

app.registerExtension({
  name: "elvax.minimax-h3-image-edit",
  beforeRegisterNodeDef(nodeType, nodeData) {
    if (nodeData.name !== NODE_TYPE) return;
    aspectRatios = nodeData.input.required.aspect_ratio[1].elvax_aspect_ratios;
  },
  nodeCreated(node) {
    if (node.comfyClass !== NODE_TYPE) return;
    const widgets = Object.fromEntries(node.widgets.map(widget => [widget.name, widget]));
    const { aspect_ratio: aspect, megapixels, width, height } = widgets;
    node.properties ??= {};
    node.properties.elvax_h3_custom_size ??= [width.value, height.value];
    let previousAspect = aspect.value;
    let referenceCleanup;
    const cleanReferences = () => {
      clearTimeout(referenceCleanup);
      referenceCleanup = setTimeout(() => {
        if (!node.graph) return;
        const empty = node.inputs.filter(input => input.name.startsWith("ref_images.ref_image_") && input.link == null);
        for (const input of empty.slice(1).reverse()) node.removeInput(node.inputs.indexOf(input));
      }, 100);
    };
    const preview = document.createElement("div");
    preview.style.cssText = "display:flex;align-items:center;justify-content:center;width:100%;height:28px;font:12px sans-serif;color:var(--descrip-text,#aaa);";
    if (!app.ui.settings.getSettingValue("Comfy.VueNodes.Enabled")) {
      preview.style.boxSizing = "border-box";
      preview.style.paddingBottom = "16px";
    }
    preview.title = "Final image dimensions after alignment.";
    const previewWidget = node.addDOMWidget("resolution preview", "div", preview, {
      serialize: false, hideOnZoom: false, getMinHeight: () => 28, getMaxHeight: () => 28,
    });
    previewWidget.computeLayoutSize = () => ({ minHeight: 28, maxHeight: 28 });
    const connected = () => node.inputs.some(input => input.link != null &&
      (input.name === "aspect_ratio" ||
        (aspect.value === "Locked Ratio" ? ["width", "height", "megapixels"] : aspect.value === "Custom" ? ["width", "height"] : ["megapixels"]).includes(input.name)));
    const showSize = (w, h, lastResult = false) => {
      preview.textContent = `${lastResult ? "Last result: " : ""}${w} × ${h} · ${(w * h / 1048576).toFixed(2)} MP`;
    };
    const refresh = () => {
      const custom = aspect.value === "Custom";
      const locked = aspect.value === "Locked Ratio";
      const editable = custom || locked;
      const wasEditable = previousAspect === "Custom" || previousAspect === "Locked Ratio";
      if (wasEditable && !editable) {
        node.properties.elvax_h3_custom_size = [width.value, height.value];
      } else if (!wasEditable && editable) {
        [width.value, height.value] = node.properties.elvax_h3_custom_size;
      }
      previousAspect = aspect.value;
      megapixels.disabled = custom;
      width.disabled = height.disabled = !editable;
      if (editable) node.properties.elvax_h3_custom_size = [width.value, height.value];
      if (connected()) {
        preview.textContent = "Resolution from connected inputs";
      } else if (custom) {
        showSize(alignedSize(width.value), alignedSize(height.value));
      } else if (locked) {
        const scale = Math.sqrt(megapixels.value * 1048576 / (width.value * height.value));
        showSize(alignedSize(width.value * scale), alignedSize(height.value * scale));
      } else {
        const ratio = aspectRatios[aspect.value];
        const scale = Math.sqrt(megapixels.value * 1048576 / (ratio[0] * ratio[1]));
        width.value = alignedSize(ratio[0] * scale);
        height.value = alignedSize(ratio[1] * scale);
        showSize(width.value, height.value);
      }
      node.graph?.setDirtyCanvas(true, true);
    };
    for (const widget of [aspect, megapixels, width, height]) {
      const callback = widget.callback;
      widget.callback = function (...args) {
        const result = callback?.apply(this, args);
        refresh();
        return result;
      };
    }
    const configure = node.onConfigure;
    node.onConfigure = function (...args) {
      const result = configure?.apply(this, args);
      previousAspect = aspect.value;
      refresh();
      cleanReferences();
      return result;
    };
    const connections = node.onConnectionsChange;
    node.onConnectionsChange = function (...args) {
      const result = connections?.apply(this, args);
      refresh();
      cleanReferences();
      return result;
    };
    const executed = node.onExecuted;
    node.onExecuted = function (message) {
      const result = executed?.apply(this, arguments);
      if (message.resolution && connected()) showSize(...message.resolution, true);
      return result;
    };
    refresh();
    node.setSize([Math.max(node.size[0], 400), node.computeSize()[1]]);
  },
});
