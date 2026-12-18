// Hand-written reference plugin for the Auto-PluginS output format.
// Main-thread code runs in the Figma sandbox; it has no DOM or network access.

figma.showUI(__html__, { width: 280, height: 190 });

figma.ui.onmessage = function (msg) {
  if (!msg || !msg.type) {
    return;
  }

  if (msg.type === "cancel") {
    figma.closePlugin();
    return;
  }

  if (msg.type !== "create-rectangles") {
    return;
  }

  var requested = Number(msg.count);
  var count = isFinite(requested) ? Math.floor(requested) : 3;
  count = Math.max(1, Math.min(20, count));

  var nodes = [];
  for (var i = 0; i < count; i++) {
    var rect = figma.createRectangle();
    rect.name = "Sample Rectangle " + (i + 1);
    rect.resize(120, 80);
    rect.x = i * 140;
    rect.y = 0;
    rect.fills = [{ type: "SOLID", color: { r: 0.1, g: 0.5, b: 0.9 } }];
    nodes.push(rect);
  }

  figma.currentPage.selection = nodes;
  figma.viewport.scrollAndZoomIntoView(nodes);
  figma.notify("Created " + count + " rectangle(s).");
  figma.closePlugin();
};
