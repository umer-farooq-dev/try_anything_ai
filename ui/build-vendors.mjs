// Distribute the same runtime libraries used by the supplied Rizz dashboard.
import { createHash } from 'node:crypto';
import { copyFileSync, existsSync, mkdirSync, readFileSync, writeFileSync } from 'node:fs';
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

// Live try-on (ADR-012): three.js (MIT) renders, MediaPipe tasks-vision (Apache-2.0) tracks — both served from
// our own static files. The site's CSP allows no inline import map, so `from 'three'` becomes a relative path.
const threeFiles = [
  'build/three.module.js',
  'build/three.core.js',
  'examples/jsm/loaders/GLTFLoader.js',
  'examples/jsm/utils/BufferGeometryUtils.js',
  'examples/jsm/utils/SkeletonUtils.js',
  'examples/jsm/environments/RoomEnvironment.js',
  'LICENSE',
];
for (const file of threeFiles) {
  const destination = `../backend/static/vendor/three/${file}`;
  mkdirSync(dirname(destination), { recursive: true });
  if (!file.startsWith('examples/')) {
    copyFileSync(`node_modules/three/${file}`, destination);
    continue;
  }
  const depth = file.split('/').length - 1;
  const core = `${'../'.repeat(depth)}build/three.module.js`;
  writeFileSync(destination, readFileSync(`node_modules/three/${file}`, 'utf8').replaceAll("from 'three'", `from '${core}'`));
}

// A module worker loads the "module" wasm build (SIMD; every browser that runs WebGL2 try-on has it).
const vision = '../backend/static/vendor/mediapipe';
mkdirSync(`${vision}/wasm`, { recursive: true });
writeFileSync(
  `${vision}/vision_bundle.mjs`,
  readFileSync('node_modules/@mediapipe/tasks-vision/vision_bundle.mjs', 'utf8').replace(/\n\/\/# sourceMappingURL=.*$/m, ''),
);
for (const file of ['vision_wasm_module_internal.js', 'vision_wasm_module_internal.wasm']) {
  copyFileSync(`node_modules/@mediapipe/tasks-vision/wasm/${file}`, `${vision}/wasm/${file}`);
}

// Tracker models, pinned by hash (same idea as the ingestion image's pose model).
const models = {
  'face_landmarker.task': [
    'https://storage.googleapis.com/mediapipe-models/face_landmarker/face_landmarker/float16/1/face_landmarker.task',
    '64184e229b263107bc2b804c6625db1341ff2bb731874b0bcc2fe6544e0bc9ff',
  ],
  'hand_landmarker.task': [
    'https://storage.googleapis.com/mediapipe-models/hand_landmarker/hand_landmarker/float16/1/hand_landmarker.task',
    'fbc2a30080c3c557093b5ddfc334698132eb341044ccee322ccf8bcf3607cde1',
  ],
  // Photo try-on capture guide (Phase 8); the same pinned file the server uses to count people in uploads.
  'pose_landmarker_lite.task': [
    'https://storage.googleapis.com/mediapipe-models/pose_landmarker/pose_landmarker_lite/float16/1/pose_landmarker_lite.task',
    '59929e1d1ee95287735ddd833b19cf4ac46d29bc7afddbbf6753c459690d574a',
  ],
};
mkdirSync(`${vision}/models`, { recursive: true });
for (const [name, [url, sha256]] of Object.entries(models)) {
  const target = `${vision}/models/${name}`;
  const digest = (data) => createHash('sha256').update(data).digest('hex');
  if (existsSync(target) && digest(readFileSync(target)) === sha256) continue;
  const data = Buffer.from(await (await fetch(url)).arrayBuffer());
  if (digest(data) !== sha256) throw new Error(`${name}: checksum mismatch`);
  writeFileSync(target, data);
}
