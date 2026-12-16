// Builds the demo site for GitHub Pages: the landing page in portable/site, plus the rubric editor tutorial as one
// self-contained page at rubric-editor/.
import { cp, mkdir, readFile, rm, writeFile } from "node:fs/promises";
import { createRequire } from "node:module";
import path from "node:path";
import { fileURLToPath } from "node:url";

const appRoot = fileURLToPath(new URL("../", import.meta.url));
const outDir = path.join(appRoot, "dist/tutorial-site");
const require = createRequire(path.join(appRoot, "node_modules/tsx/package.json"));
const { build } = require("esbuild");
const appRequire = createRequire(path.join(appRoot, "package.json"));
const postcss = appRequire("postcss");
const tailwind = appRequire("@tailwindcss/postcss");

const bundle = await build({
  absWorkingDir: appRoot, entryPoints: ["portable/tutorial.tsx"], outfile: "tutorial.js", write: false,
  bundle: true, minify: true, format: "iife", platform: "browser", target: "es2020", jsx: "automatic",
  define: { "process.env.NODE_ENV": '"production"' },
  alias: { "next/navigation": path.join(appRoot, "portable/navigation.ts"), "next/link": path.join(appRoot, "portable/link.tsx") },
});
const js = bundle.outputFiles.find((file) => file.path.endsWith(".js")).text;
const moduleCss = bundle.outputFiles.find((file) => file.path.endsWith(".css"))?.text ?? "";
const globalsPath = path.join(appRoot, "app/globals.css");
const globals = await postcss([tailwind({ base: appRoot, optimize: true })]).process(await readFile(globalsPath, "utf8"), { from: globalsPath });
const extraCss = await Promise.all(["app/severity-colors.css", "../../../apps/web/shared/noharm-theme.css"].map((file) => readFile(path.join(appRoot, file), "utf8")));
const css = [globals.css, ...extraCss, moduleCss].join("\n");
const version = (await readFile(path.join(appRoot, "../../../VERSION"), "utf8")).trim();

const csp = "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data:; font-src data:; connect-src 'none'; object-src 'none'; base-uri 'none'; form-action 'none'";
const html = `<!doctype html><html lang="en" data-theme="berry"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta http-equiv="Content-Security-Policy" content="${csp}"><title>NOHARM Rubric Editor | ARISEKit</title><meta name="description" content="A walkthrough of the ARISEKit rubric editor on an example case. Nothing is saved."><meta name="generator" content="ARISEKit ${version}"><style>${css.replace(/<\/style/gi, "<\\/style")}</style></head><body class="antialiased"><div id="tutorial"></div><noscript>Open this page in a browser with JavaScript enabled to try the rubric editor.</noscript><script>${js.replace(/<\/script/gi, "<\\/script")}</script><small style="position:fixed;right:12px;bottom:8px;z-index:10000;pointer-events:none">${version}</small></body></html>`;

await rm(outDir, { recursive: true, force: true });
await cp(path.join(appRoot, "portable/site"), outDir, { recursive: true });
const index = path.join(outDir, "index.html");
await writeFile(index, (await readFile(index, "utf8")).replace("__VERSION__", version));
await mkdir(path.join(outDir, "rubric-editor"));
await writeFile(path.join(outDir, "rubric-editor/index.html"), html);
console.log(`Built demo site (${version}, rubric editor ${(html.length / 1024).toFixed(0)} KB) at ${path.relative(process.cwd(), outDir)}/`);
