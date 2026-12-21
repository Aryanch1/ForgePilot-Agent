// ForgePilot icons are committed as PNG files. This step stays as a safe
// no-op so build pipelines that call it keep working. If base64 parts are
// ever added under assets, they are decoded over the PNGs.
// Author: Aryanmouli Cherupalli.
const fs = require('fs');
const path = require('path');
const root = path.join(__dirname, '..');
const assetsDir = path.join(root, 'assets');
const parts = fs.existsSync(assetsDir)
  ? fs.readdirSync(assetsDir).filter((name) => /^icon\d+\.b64$/.test(name)).sort()
  : [];
if (!parts.length) {
  console.log('Icons already present as PNG files; nothing to decode.');
  process.exit(0);
}
const encoded = parts.map((name) => fs.readFileSync(path.join(assetsDir, name), 'utf8')).join('');
const data = Buffer.from(encoded, 'base64');
for (const name of ['icon.png', 'adaptive-icon.png', 'splash.png', 'favicon.png']) {
  fs.writeFileSync(path.join(assetsDir, name), data);
}
console.log(`Icons written from ${parts.length} base64 parts`);
