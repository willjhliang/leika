import fs from "node:fs";
import os from "node:os";
import path from "node:path";

import { build } from "vite";
import { expect, it, onTestFinished } from "vitest";

import {
  createThirdPartyNotices,
  packageRootForModule,
  renderThirdPartyNotices,
} from "../vite-plugin-third-party-notices.mts";

type Files = Record<string, string>;
type PackageOptions = {
  at?: string;
  license?: string | null;
  manifest?: object;
  entry?: string;
};

/** Write `files` (relative path to content) into a fresh directory. */
function project(files: Files): string {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), "leika-notices-"));
  onTestFinished(() => fs.rmSync(root, { recursive: true, force: true }));
  for (const [file, content] of Object.entries(files)) {
    fs.mkdirSync(path.dirname(path.join(root, file)), { recursive: true });
    fs.writeFileSync(path.join(root, file), content);
  }
  return root;
}

/** An installed package under `at`; `license: null` omits its LICENSE file. */
function installed(name: string, options: PackageOptions = {}): Files {
  const root = `${options.at ?? ""}node_modules/${name}/`;
  const license =
    options.license === undefined ? name + " license" : options.license;
  return {
    [root + "package.json"]: JSON.stringify({
      name,
      version: "1.0.0",
      license: "MIT",
      repository: { url: "https://example.test/" + name },
      ...options.manifest,
    }),
    [root + "index.js"]: options.entry ?? "export default true;\n",
    ...(license === null ? {} : { [root + "LICENSE"]: license }),
  };
}

const packageRoots = (root: string, files: Files) =>
  Object.keys(files)
    .filter((file) => file.endsWith("package.json"))
    .map((file) => path.join(root, path.dirname(file)));

const noticeKeys = (notices: string) =>
  notices
    .split("=".repeat(80) + "\n")
    .slice(1)
    .map((block) => block.split("\n")[0]);

it("lists every package of the main and worker builds, CSS and bundlers", async () => {
  const root = project({
    "src/index.css": [
      '@import "css-runtime";',
      "@import url('@scope/theme/theme.css') layer(theme);",
      "@import url(css-runtime/print.css) print;",
      '@import url("./local.css");',
      '@import url("https://example.test/external.css");',
    ].join("\n"),
    "index.html": '<script type="module" src="/main.js"></script>\n',
    "main.js": [
      'import value from "main-runtime";',
      'new Worker(new URL("./worker.js", import.meta.url), { type: "module" });',
      "console.log(value);",
    ].join("\n"),
    "worker.js": [
      'import "hast-util-to-string";',
      'import value from "worker-runtime";',
      "console.log(value);",
    ].join("\n"),
    ...installed("css-runtime"),
    ...installed("@scope/theme"),
    ...installed("esbuild"),
    ...installed("rollup"),
    ...installed("vite"),
    ...installed("main-runtime", {
      entry: 'export { default } from "@nested/dependency";\n',
    }),
    ...installed("@nested/dependency", { at: "node_modules/main-runtime/" }),
    // A second, identical copy of css-runtime, bundled into the worker.
    ...installed("worker-runtime", {
      entry: 'export { default } from "css-runtime";\n',
    }),
    ...installed("css-runtime", { at: "node_modules/worker-runtime/" }),
    // A tarball without a license file, which a reviewed override covers.
    ...installed("hast-util-to-string", {
      manifest: { version: "2.0.0" },
      license: null,
    }),
  });
  const { plugin, workerPlugins } = createThirdPartyNotices(
    path.join(root, "src/index.css"),
  );
  const outDir = path.join(root, "build");

  await build({
    build: { outDir },
    configFile: false,
    logLevel: "silent",
    plugins: [plugin],
    root,
    worker: { format: "es", plugins: workerPlugins },
  });

  const output = path.join(outDir, "THIRD_PARTY_NOTICES.txt");
  const notices = fs.readFileSync(output, "utf8");
  expect(notices).toMatch(/^LEIKA BROWSER CLIENT THIRD-PARTY NOTICES\n/);
  expect(notices).toContain(
    [
      "css-runtime@1.0.0",
      "Declared license: MIT",
      "Repository: https://example.test/css-runtime",
      "",
      "-".repeat(80),
      "License document: LICENSE",
      "-".repeat(80),
      "css-runtime license",
      "",
    ].join("\n"),
  );
  expect(notices).toContain(
    "Source: https://github.com/rehypejs/rehype-minify/",
  );
  expect(notices).toContain("Copyright (c) 2016 Titus Wormer");
  // Sorted, each once, with no local or remote stylesheet.
  expect(noticeKeys(notices)).toEqual([
    "@nested/dependency@1.0.0",
    "@scope/theme@1.0.0",
    "css-runtime@1.0.0",
    "esbuild@1.0.0",
    "hast-util-to-string@2.0.0",
    "main-runtime@1.0.0",
    "rollup@1.0.0",
    "vite@1.0.0",
    "worker-runtime@1.0.0",
  ]);
});

it("maps module ids to package roots", () => {
  const root = project(installed("@scope/example"));
  const scoped = path.join(root, "node_modules/@scope/example");
  const cases: [string, string | null][] = [
    ["\0" + path.join(scoped, "dist/index.js") + "?commonjs-entry", scoped],
    [path.join(scoped, "index.js").replaceAll("/", "\\"), scoped],
    [path.join(root, "src/index.ts"), null],
    [path.join(root, "node_modules/missing/index.js"), null],
  ];
  for (const [id, expected] of cases) {
    expect(packageRootForModule(id), id).toBe(expected);
  }
});

it.each([
  [
    "no license file or override",
    installed("bare", { license: null }),
    "Bundled package bare@1.0.0 has no top-level license file",
  ],
  [
    "no license identifier",
    installed("unlicensed", { manifest: { license: undefined } }),
    "Bundled package unlicensed@1.0.0 lacks a license identifier",
  ],
  [
    "no version",
    installed("unversioned", { manifest: { version: undefined } }),
    "Bundled package manifest lacks a string name/version",
  ],
  [
    "conflicting copies",
    {
      ...installed("twin"),
      ...installed("twin", { at: "node_modules/other/", license: "other" }),
    },
    "Conflicting bundled copies of twin@1.0.0",
  ],
])("rejects a package with %s", (_, files, message) => {
  const roots = packageRoots(project(files), files);
  expect(() => renderThirdPartyNotices(roots)).toThrow(message);
});
