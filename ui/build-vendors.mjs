// Distribute the same runtime libraries used by the supplied Rizz dashboard.
import { copyFileSync, mkdirSync, readFileSync, writeFileSync } from 'node:fs';
import { dirname } from 'node:path';

const assets = {
  'bootstrap/LICENSE': 'bootstrap/LICENSE',
  'simplebar/LICENSE': 'simplebar/LICENSE',
  'bootstrap/dist/js/bootstrap.bundle.min.js': 'bootstrap/bootstrap.bundle.min.js',
  'simplebar/dist/simplebar.min.js': 'simplebar/simplebar.min.js',
  'simplebar/dist/simplebar.min.css': 'simplebar/simplebar.min.css',
};
for (const [source, target] of Object.entries(assets)) {
  const destination = `../backend/static/control/vendor/${target}`;
  mkdirSync(dirname(destination), { recursive: true });
  copyFileSync(`node_modules/${source}`, destination);
}

// Source maps are not shipped; a dangling sourceMappingURL fails collectstatic's manifest storage.
const bundlePath = '../backend/static/control/vendor/bootstrap/bootstrap.bundle.min.js';
writeFileSync(bundlePath, readFileSync(bundlePath, 'utf8').replace(/\n\/\/# sourceMappingURL=.*$/m, ''));

// Normalize Sass-preserved license whitespace for reproducible clean diffs.
const iconsPath = '../backend/static/control/css/icons.min.css';
writeFileSync(iconsPath, readFileSync(iconsPath, 'utf8').replace(/[\t ]+$/gm, ''));

// model-viewer (Apache-2.0): the 3D viewer for the console review queue and the 360° viewer on product pages.
const viewer = '../backend/static/vendor/model-viewer/model-viewer.min.js';
mkdirSync(dirname(viewer), { recursive: true });
writeFileSync(
  viewer,
  readFileSync('node_modules/@google/model-viewer/dist/model-viewer.min.js', 'utf8').replace(/\n\/\/# sourceMappingURL=.*$/m, ''),
);
copyFileSync('node_modules/@google/model-viewer/LICENSE', '../backend/static/vendor/model-viewer/LICENSE');
