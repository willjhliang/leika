import { describe, expect, it } from "vitest";

import { serverUrl, websocketServer } from "./SearchParamsUtils";

describe("websocketServer", () => {
  it("maps the page scheme and keeps its host and path", () => {
    expect(websocketServer("http://localhost:8080/")).toBe(
      "ws://localhost:8080",
    );
    expect(
      websocketServer("https://example.com/apps/viewer/?session=1#controls"),
    ).toBe("wss://example.com/apps/viewer");
  });

  it("prefers an explicit websocket override", () => {
    const server = "ws://other.example:9000/live?token=a+b&scope=read";
    expect(
      websocketServer(
        `https://example.com/viewer/?websocket=${encodeURIComponent(server)}`,
      ),
    ).toBe(server);
  });
});

describe("serverUrl", () => {
  it.each([
    ["ws://127.0.0.1:8080", "http://127.0.0.1:8080/leika-assets/a.png"],
    [
      "ws://127.0.0.1:8080/index.html",
      "http://127.0.0.1:8080/leika-assets/a.png",
    ],
    [
      "wss://lab.test/user/proxy/8080",
      "https://lab.test/user/proxy/8080/leika-assets/a.png",
    ],
    [
      "wss://lab.test/user/proxy/8080/",
      "https://lab.test/user/proxy/8080/leika-assets/a.png",
    ],
  ])("resolves against the root of the server at %s", (server, url) => {
    expect(serverUrl(server, "/leika-assets/a.png")).toBe(url);
  });

  it("follows the page's server, under a prefix or an override", () => {
    const asset = "/leika-assets/a.png?w=8&h=6";
    const prefixed = websocketServer("https://lab.test/user/proxy/8080/");
    expect(serverUrl(prefixed, asset)).toBe(
      "https://lab.test/user/proxy/8080/leika-assets/a.png?w=8&h=6",
    );
    const override = websocketServer(
      "http://localhost:3000/?websocket=ws://box.test:8080/lab/",
    );
    expect(serverUrl(override, asset)).toBe(
      "http://box.test:8080/lab/leika-assets/a.png?w=8&h=6",
    );
  });

  it.each([
    "https://media.example/clip.mp4",
    "//media.example/clip.mp4",
    "#section",
    "figure.png",
    "data:image/png;base64,AAAA",
  ])("uses %s as it is", (url) => {
    expect(serverUrl("wss://lab.test/user/proxy/8080", url)).toBe(url);
  });
});
