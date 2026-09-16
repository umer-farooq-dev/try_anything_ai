// Distribute the same runtime libraries used by the supplied Rizz dashboard.
import { copyFileSync, mkdirSync, readFileSync, writeFileSync } from 'node:fs';
import { dirname } from 'node:path';

const assets = {
  'bootstrap/LICENSE': 'bootstrap/LICENSE',
  'apexcharts/LICENSE': 'apexcharts/LICENSE',
  'simplebar/LICENSE': 'simplebar/LICENSE',
  'jsvectormap/LICENSE': 'jsvectormap/LICENSE',
  'bootstrap/dist/js/bootstrap.bundle.min.js': 'bootstrap/bootstrap.bundle.min.js',
  'apexcharts/dist/apexcharts.min.js': 'apexcharts/apexcharts.min.js',
  'simplebar/dist/simplebar.min.js': 'simplebar/simplebar.min.js',
  'simplebar/dist/simplebar.min.css': 'simplebar/simplebar.min.css',
  'jsvectormap/dist/jsvectormap.min.js': 'jsvectormap/jsvectormap.min.js',
  'jsvectormap/dist/jsvectormap.min.css': 'jsvectormap/jsvectormap.min.css',
  'jsvectormap/dist/maps/world.js': 'jsvectormap/maps/world.js',
};
for (const [source, target] of Object.entries(assets)) {
  const destination = `../static/control/vendor/${target}`;
  mkdirSync(dirname(destination), { recursive: true });
  copyFileSync(`node_modules/${source}`, destination);
}

// Normalize Sass-preserved license whitespace for reproducible clean diffs.
const iconsPath = '../static/control/css/icons.min.css';
writeFileSync(iconsPath, readFileSync(iconsPath, 'utf8').replace(/[\t ]+$/gm, ''));
