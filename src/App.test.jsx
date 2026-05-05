import { act } from "react";
import { createRoot } from "react-dom/client";
import { afterEach, describe, expect, it } from "vitest";
import App from "./App.jsx";

let root;
let host;

globalThis.IS_REACT_ACT_ENVIRONMENT = true;

afterEach(() => {
  if (root) {
    act(() => root.unmount());
  }
  host?.remove();
  root = undefined;
  host = undefined;
});

describe("Smart Log Noise Reducer", () => {
  it("renders the upload workspace", () => {
    host = document.createElement("div");
    document.body.appendChild(host);
    root = createRoot(host);

    act(() => {
      root.render(<App />);
    });

    expect(host.textContent).toContain("Find the logs worth sending to your SIEM.");
    expect(host.textContent).toContain("Choose file");
    expect(host.textContent).toContain("Load sample");
  });
});
