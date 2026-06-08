# Figma Plugin Development Instructions

This document defines the core coding standards, architectural patterns, and development guidelines for generating Figma plugins. It combines general agent coding principles with Figma-specific constraints and APIs.

---

## 1. Core Development Principles (Derived from CLAUDE.md)

### Think Before Coding
*   **Don't assume, don't hide confusion, and surface tradeoffs.**
*   State assumptions explicitly before writing code.
*   If multiple interpretations of a requirement exist, present them rather than deciding silently.
*   If a simpler implementation approach is possible, propose it. Push back on unnecessary complexity.
*   If any part of the requirements is unclear, stop and clarify.

### Simplicity First
*   **Write the minimum amount of code that solves the problem. Avoid speculative features.**
*   No features beyond what is explicitly asked for.
*   No abstractions (classes, generic wrappers) for single-use code.
*   No speculative "flexibility" or "configurability."
*   No error handling for impossible scenarios. Keep code lean and readable.
*   If a script is unnecessarily long or overcomplicated, rewrite and simplify it.

### Surgical Changes
*   **Touch only what is necessary.**
*   Match the existing codebase style, even if you prefer a different pattern.
*   Clean up any unused imports, variables, or helper functions that your changes introduce.
*   Do not refactor adjacent code that is functional and unrelated to the task.

### Goal-Driven Execution
*   **Define success criteria and verify them iteratively.**
*   Break tasks down into verifiable steps:
    1.  [Step] &rarr; verify: [check]
    2.  [Step] &rarr; verify: [check]
*   Write explicit check conditions for success rather than assuming "it works."

---

## 2. Figma Plugin Architecture & Sandbox Constraints

Figma plugins operate in a two-part execution model. You must strictly adhere to the boundaries of these environments.

```
┌──────────────────────────────────────┐          PostMessage (JSON)          ┌──────────────────────────────────────┐
│        Main Logic (code.js)          │ ───────────────────────────────────> │         User Interface (ui.html)     │
│  - Runs in restricted JS sandbox.    │ <─────────────────────────────────── │  - Runs in browser iframe.           │
│  - Direct access to Figma API.       │          PostMessage (JSON)          │  - Access to DOM, Web APIs, styling. │
│  - No DOM/window or network access.  │                                      │  - No direct access to Figma API.    │
└──────────────────────────────────────┘                                      └──────────────────────────────────────┘
```

### Sandbox Restrictions for `code.js`
*   **No Browser APIs:** You cannot access `window`, `document`, `localStorage`, or `fetch` inside `code.js`.
*   **No ES Modules:** Do not use `import` or `export` statements. Figma's main thread runs in a sandboxed JS VM that does not natively support modules. Output plain, self-contained JavaScript.
*   **No TypeScript/JSX:** The generator must output pure JavaScript directly.
*   **Network Calls:** All external network requests (e.g., API queries, fetching resources) must be performed inside `ui.html` and sent to `code.js` via messages.

### Constraints for `ui.html`
*   **No CDN Links / Script Tags:** Figma's Content Security Policy (CSP) blocks external network requests for script files. All CSS and JavaScript libraries must be bundled or inlined inside `ui.html`.
*   **No Inline Event Handlers:** Do not use inline attributes like `onclick="..."` in HTML tags (these violate CSP). Use `element.addEventListener('click', ...)` inside the `<script>` tag.
*   **Minimal/Single Screen:** Keep UI interfaces compact, responsive, and contained within a single screen view. Avoid complex multi-page routing.

---

## 3. Communication Protocol (postMessage)

Because `code.js` and `ui.html` run in isolated environments, they must communicate asynchronously using a JSON-based message passing system.

### From UI (`ui.html`) to Code (`code.js`)
*   **In `ui.html` Script:**
    ```javascript
    function sendToPlugin(type, data = {}) {
      parent.postMessage({ pluginMessage: { type, data } }, "*");
    }
    
    // Example: Trigger action
    document.getElementById("btn-generate").addEventListener("click", () => {
      sendToPlugin("GENERATE_LAYOUT", { padding: 16 });
    });
    ```
*   **In `code.js`:**
    ```javascript
    figma.ui.onmessage = (msg) => {
      if (msg.type === "GENERATE_LAYOUT") {
        const padding = msg.data.padding;
        // execute Figma canvas logic...
      }
    };
    ```

### From Code (`code.js`) to UI (`ui.html`)
*   **In `code.js`:**
    ```javascript
    figma.ui.postMessage({ type: "UPDATE_STATUS", data: { success: true, count: 5 } });
    ```
*   **In `ui.html` Script:**
    ```javascript
    window.onmessage = (event) => {
      const msg = event.data.pluginMessage;
      if (msg && msg.type === "UPDATE_STATUS") {
        const { success, count } = msg.data;
        // Update UI element...
        document.getElementById("status").textContent = `Processed ${count} items successfully.`;
      }
    };
    ```

---

## 4. Figma API Quirks & Critical Patterns

### Font Loading Rule (Mandatory for Text Modifications)
Before modifying any property of a `TextNode` that affects its rendering (such as `.characters`, `.fontSize`, `.fontName`, `.lineHeight`, etc.), you **must** load the node's font family and style first. Otherwise, Figma will throw an error and halt plugin execution.

Use the following helper function to handle both single and mixed font styles safely:

```javascript
async function loadFontsForNode(node) {
  if (node.type !== "TEXT") return;
  
  try {
    if (node.fontName === figma.mixed) {
      // Find all font styles present within different character segments
      const segments = node.getStyledTextSegments(["fontName"]);
      for (const segment of segments) {
        await figma.loadFontAsync(segment.fontName);
      }
    } else {
      await figma.loadFontAsync(node.fontName);
    }
  } catch (error) {
    console.error("Failed to load font:", error);
    throw new Error(`Font loading failed: ${error.message}`);
  }
}
```

### Array Assignment Rule (Getter/Setter Gotcha)
Figma API properties that represent arrays (such as `.fills`, `.effects`, `.strokes`, etc.) return a **copy** of the underlying array, not a reference. Mutating the returned array in-place has no effect on the layer:

*   **INCORRECT (will NOT update the node):**
    ```javascript
    // This mutates a detached copy; Figma will not redraw the node!
    node.fills.push({ type: "SOLID", color: { r: 1, g: 0, b: 0 } });
    ```
*   **CORRECT (assigns a new array):**
    ```javascript
    // Must reassign the array property to trigger the setter
    const currentFills = [...node.fills];
    currentFills.push({ type: "SOLID", color: { r: 1, g: 0, b: 0 } });
    node.fills = currentFills;
    ```

### Selection Handling
Always check the current selection before performing actions that require active layers. Handle empty selections gracefully with a notification:

```javascript
const selection = figma.currentPage.selection;
if (selection.length === 0) {
  figma.notify("Please select one or more layers to proceed.");
  // Close the plugin if it doesn't need to stay open for user input
  figma.closePlugin();
  return;
}
```

### Node Traversal
To search the current page structure for specific elements:
*   Find all nodes matching a criteria:
    ```javascript
    const frames = figma.currentPage.findAll(node => node.type === "FRAME");
    ```
*   Find all nodes nested within a selected node:
    ```javascript
    const textNodes = selectedParent.findAll(node => node.type === "TEXT");
    ```

### Client Storage (Persistence)
Use the asynchronous clientStorage API to store user preferences, API keys, or state across plugin runs:

```javascript
// Saving data
await figma.clientStorage.setAsync("userSettings", JSON.stringify({ theme: "dark", autoSave: true }));

// Retrieving data
const rawSettings = await figma.clientStorage.getAsync("userSettings");
const settings = rawSettings ? JSON.parse(rawSettings) : { theme: "light" };
```

---

## 5. Coding Standards & Styles

### Formatting & Syntax
*   **Vanilla JS Only:** No external framework scripts or runtimes in `code.js`.
*   **Variable Declarations:** Use `const` by default. Use `let` only for reassignable variables. Never use `var`.
*   **Naming Conventions:**
    *   Functions: `camelCase` (e.g., `updateTextProperties`, `traverseChildren`).
    *   Variables: `camelCase` (e.g., `selectedElements`, `fontLoadingPromises`).
    *   Message Types / Constants: `SCREAMING_SNAKE_CASE` (e.g., `LOAD_FONTS`, `CLOSE_IFRAME`).
*   **Figma UI Lifecycle:** If the plugin displays a UI, launch it immediately on startup with explicit dimensions:
    ```javascript
    figma.showUI(__html__, { width: 320, height: 440, themeColors: true });
    ```
*   **Clean Close:** Always invoke `figma.closePlugin()` when a process completes, or when the user clicks a "Cancel/Close" button. Never leave background instances running indefinitely.
*   **User Feedback:** Prefer `figma.notify("Message text")` for developer-to-user messages instead of printing to `console.log`.
