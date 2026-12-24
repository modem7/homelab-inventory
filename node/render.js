// stdin: {"cmd": "layout", "graph": <elk graph>}, {"cmd": "png", "svg": "...", "width": n}
// or {"cmd": "shot", "html": path, "tabs": [key], "out": dir, "prefix": text} (needs Chromium).
// stdout: the laid-out graph as JSON, or the PNG bytes.
const fs = require("fs");

const input = JSON.parse(fs.readFileSync(0, "utf8"));

async function main() {
  if (input.cmd === "layout") {
    const ELK = require("elkjs");
    process.stdout.write(JSON.stringify(await new ELK().layout(input.graph)));
  } else if (input.cmd === "png") {
    const { Resvg } = require("@resvg/resvg-js");
    const font = require.resolve("dejavu-fonts-ttf/ttf/DejaVuSansMono.ttf");
    const image = new Resvg(input.svg, {
      fitTo: { mode: "width", value: input.width },
      font: { fontFiles: [font], loadSystemFonts: false, defaultFontFamily: "DejaVu Sans Mono" },
    });
    process.stdout.write(image.render().asPng());
  } else if (input.cmd === "shot") {
    const { chromium } = require("playwright-core");
    let browser;
    try {
      browser = await chromium.launch();
    } catch (error) {
      throw new Error("Chromium did not start: run `npx playwright-core install chromium`");
    }
    try {
      const page = await browser.newPage({ viewport: { width: 1600, height: 1000 } });
      await page.goto("file://" + input.html);
      for (const key of input.tabs) {
        await page.click(`[data-view="${key}"]`);
        await page.screenshot({ path: `${input.out}/${input.prefix}${key}.png`, fullPage: true });
      }
    } finally {
      await browser.close();
    }
  } else {
    throw new Error(`unknown command ${input.cmd}`);
  }
}

main().catch((error) => {
  process.stderr.write(`${error.message}\n`);
  process.exit(1);
});
