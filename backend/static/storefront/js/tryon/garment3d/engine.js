// Live 3D garment engine (P14-T04, ADR-038): a rigged garment template drawn over the camera picture and driven by
// MediaPipe Pose. Standalone module: it takes a canvas and plain pose results, knows nothing about Django pages,
// so it can be embedded elsewhere later. Camera frames never reach this module; only landmarks do.

import * as THREE from '../../../../vendor/three/build/three.module.js';
import { GLTFLoader } from '../../../../vendor/three/examples/jsm/loaders/GLTFLoader.js';
import { RoomEnvironment } from '../../../../vendor/three/examples/jsm/environments/RoomEnvironment.js';
import { OneEuro, PoseFilter } from '../smoothing.js';
import { garmentPose } from './retarget.js';

/** Flips the left and right halves of the atlas each in place (see `readablePrint`). */
function mirrorHalves(texture) {
  const image = texture.image;
  const canvas = document.createElement('canvas');
  canvas.width = image.width;
  canvas.height = image.height;
  const context = canvas.getContext('2d');
  const half = image.width / 2;
  for (const x of [0, half]) {
    context.save();
    context.translate(x + half, 0);
    context.scale(-1, 1);
    context.drawImage(image, x, 0, half, image.height, 0, 0, half, image.height);
    context.restore();
  }
  texture.dispose();
  return new THREE.CanvasTexture(canvas);
}

/** glTF node names lose '.' (three.js sanitises them): "upper_arm.L" → "upper_armL". */
const clean = (name) => name.replace(/[[\]./:\s]/g, '');

const DEFAULTS = {
  fovDeg: 63,
  minVisibility: 0.6,
  armVisibility: 0.5,
  smoothing: { minCutoff: 1.2, beta: 0.02 },
  holdMs: 1200,         // keep the last pose this long when tracking drops, then fade out
  fadeMs: 250,
  scaleRange: [0.75, 1.35],
  // MediaPipe's shoulder landmarks are joint centres: for the person the template's size fits, their distance is
  // about this many metres. Calibration value (console); scale = measured / this.
  shoulderReference: 0.34,
  // Same for the shoulder-centre to hip-centre distance (torso length of the template's size).
  torsoReference: 0.55,
  environment: 0.45,
  keyLight: 0.9,
  ambient: 0.25,
  exposure: 0.95,
  // The page shows the camera like a mirror; prints would read backwards. When true, each atlas half (front panel,
  // back panel, sleeve strips) is flipped so text and logos read the right way in the mirrored view.
  readablePrint: true,
};

export class GarmentEngine {
  /**
   * @param {HTMLCanvasElement} canvas  sized and placed exactly like the video (same CSS box, mirror and crop)
   * @param {Partial<typeof DEFAULTS>} options
   */
  constructor(canvas, options = {}) {
    // console values may be missing: undefined never overrides a default
    this.o = { ...DEFAULTS, ...Object.fromEntries(Object.entries(options).filter(([, v]) => v !== undefined && v !== null)) };
    this.renderer = new THREE.WebGLRenderer({ canvas, alpha: true, antialias: true, powerPreference: 'high-performance' });
    this.renderer.outputColorSpace = THREE.SRGBColorSpace;
    // Neutral tone mapping keeps the product's own colour (ACES shifts greys towards warm/bright).
    this.renderer.toneMapping = THREE.NeutralToneMapping;
    this.renderer.toneMappingExposure = this.o.exposure;
    this.scene = new THREE.Scene();
    this.camera = new THREE.PerspectiveCamera(this.o.fovDeg, 4 / 3, 0.05, 20);
    const pmrem = new THREE.PMREMGenerator(this.renderer);
    this.envMap = pmrem.fromScene(new RoomEnvironment(), 0.04).texture;
    this.scene.environment = this.envMap;
    this.scene.environmentIntensity = this.o.environment;
    this.key = new THREE.DirectionalLight(0xffffff, this.o.keyLight);
    this.key.position.set(0.3, 1, 1);
    this.scene.add(this.key, new THREE.HemisphereLight(0xffffff, 0x444444, this.o.ambient));
    this.root = new THREE.Group();
    this.scene.add(this.root);
    this.rootFilter = new PoseFilter(this.o.smoothing);
    this.lengthFilter = new OneEuro(this.o.smoothing);
    this.armFilters = Array.from({ length: 12 }, () => new OneEuro(this.o.smoothing));
    this.lastSeen = -Infinity;
    this.visible = 0;
    this.textures = new Map();
  }

  /** Video size in pixels: the drawing buffer and the camera aspect follow the camera picture. */
  resize(width, height) {
    this.renderer.setSize(width, height, false);
    this.camera.aspect = width / height;
    this.camera.updateProjectionMatrix();
  }

  /** Loads the template GLB once and records the rest pose of the rig. */
  async load(url) {
    const gltf = await new GLTFLoader().loadAsync(url);
    this.model = gltf.scene;
    this.root.add(this.model);
    this.model.updateMatrixWorld(true);
    this.mesh = /** @type {THREE.SkinnedMesh} */ (this.model.getObjectByProperty('isSkinnedMesh', true));
    this.mesh.frustumCulled = false; // the bind-pose bounds do not follow the bones
    const bone = (name) => this.model.getObjectByName(clean(name));
    this.bones = {};
    for (const side of ['L', 'R']) {
      this.bones[side] = { shoulder: bone(`shoulder.${side}`), upper: bone(`upper_arm.${side}`), lower: bone(`forearm.${side}`) };
    }
    const worldPos = (o) => o.getWorldPosition(new THREE.Vector3());
    const worldQuat = (o) => o.getWorldQuaternion(new THREE.Quaternion());
    this.rest = {};
    for (const side of ['L', 'R']) {
      const b = this.bones[side];
      this.rest[side] = {
        dir: worldPos(b.lower).sub(worldPos(b.upper)).normalize(),
        upper: worldQuat(b.upper), lower: worldQuat(b.lower), parent: worldQuat(b.shoulder),
        upperLocal: b.upper.quaternion.clone(), lowerLocal: b.lower.quaternion.clone(),
      };
    }
    const l = worldPos(this.bones.L.upper);
    const r = worldPos(this.bones.R.upper);
    this.templateShoulderWidth = l.distanceTo(r);
    this.templateShoulderCentre = l.add(r).multiplyScalar(0.5);
    this.material = /** @type {THREE.MeshStandardMaterial} */ (this.mesh.material);
    this.material.side = THREE.DoubleSide;
    this.root.visible = false;
  }

  /** Swaps the base colour (product variant) without reloading the template. */
  async setTexture(url) {
    if (!this.textures.has(url)) {
      this.textures.set(url, new THREE.TextureLoader().loadAsync(url).then((loaded) => {
        const texture = this.o.readablePrint ? mirrorHalves(loaded) : loaded;
        texture.flipY = false; // glTF UV convention
        texture.colorSpace = THREE.SRGBColorSpace;
        texture.anisotropy = this.renderer.capabilities.getMaxAnisotropy();
        return texture;
      }));
    }
    this.material.map = await this.textures.get(url);
    this.material.needsUpdate = true;
  }

  /** Sets named morph targets (0..1); unknown names are ignored. */
  setMorphs(weights) {
    const dict = this.mesh?.morphTargetDictionary ?? {};
    for (const [name, value] of Object.entries(weights)) {
      if (name in dict) this.mesh.morphTargetInfluences[dict[name]] = Math.max(0, Math.min(1, value));
    }
  }

  /** New pose result from the vision worker (landmarks + world landmarks). */
  update(result, timeMs) {
    if (!this.model) return;
    const pose = result?.found
      ? garmentPose(result.landmarks, result.world, { fovDeg: this.o.fovDeg, aspect: this.camera.aspect,
        minVisibility: this.o.minVisibility, armVisibility: this.o.armVisibility })
      : null;
    this.pose = pose && pose.facingCamera ? pose : null; // never show a guessed or mirrored back view
    if (!this.pose) {
      if (timeMs - this.lastSeen > this.o.holdMs + this.o.fadeMs) {
        this.rootFilter.reset();
        this.lengthFilter.reset();
      }
      return;
    }
    this.lastSeen = timeMs;
    const m = new THREE.Matrix4().makeBasis(new THREE.Vector3(...this.pose.frame.right),
      new THREE.Vector3(...this.pose.frame.up), new THREE.Vector3(...this.pose.frame.forward));
    const quaternion = new THREE.Quaternion().setFromRotationMatrix(m);
    const clamp = (v) => Math.min(this.o.scaleRange[1], Math.max(this.o.scaleRange[0], v));
    const s = clamp(this.pose.shoulderWidth / this.o.shoulderReference);  // width and depth
    const sy = clamp(this.pose.torsoLength / this.o.torsoReference);      // length
    const offset = this.templateShoulderCentre.clone().multiply(new THREE.Vector3(s, sy, s)).applyQuaternion(quaternion);
    const position = new THREE.Vector3(...this.pose.shoulderCentre).sub(offset);
    const filtered = this.rootFilter.filter({ position: position.toArray(), quaternion: quaternion.toArray(), scale: s }, timeMs);
    this.lengthScale = this.lengthFilter.filter(sy, timeMs);
    this.root.position.fromArray(filtered.position);
    this.root.quaternion.fromArray(filtered.quaternion);
    this.root.scale.set(filtered.scale, this.lengthScale, filtered.scale);
    this.#arm('L', this.pose.left, timeMs, 0);
    this.#arm('R', this.pose.right, timeMs, 6);
  }

  #arm(side, target, timeMs, f) {
    const rest = this.rest[side];
    const bones = this.bones[side];
    if (!target?.upper) { // not tracked: ease the sleeve back to its rest direction
      bones.upper.quaternion.slerp(rest.upperLocal, 0.15);
      bones.lower.quaternion.slerp(rest.lowerLocal, 0.15);
      return;
    }
    const smooth = (v, at) => new THREE.Vector3(...v.map((x, i) => this.armFilters[at + i].filter(x, timeMs))).normalize();
    const upperDir = smooth(target.upper, f);
    const upperWorld = new THREE.Quaternion().setFromUnitVectors(rest.dir, upperDir).multiply(rest.upper);
    bones.upper.quaternion.copy(rest.parent.clone().invert().multiply(upperWorld));
    if (target.lower) {
      const lowerWorld = new THREE.Quaternion().setFromUnitVectors(rest.dir, smooth(target.lower, f + 3)).multiply(rest.lower);
      bones.lower.quaternion.copy(upperWorld.clone().invert().multiply(lowerWorld));
    }
  }

  /** Draws one frame (call from requestAnimationFrame; independent of the inference rate). */
  render(timeMs) {
    if (!this.model) return;
    const since = timeMs - this.lastSeen;
    const target = since <= this.o.holdMs ? 1 : Math.max(0, 1 - (since - this.o.holdMs) / this.o.fadeMs);
    this.visible += (target - this.visible) * 0.3;
    this.root.visible = this.visible > 0.02;
    // Opaque while tracked (transparency + double-sided cloth would show the inside through the front);
    // blending only while fading in or out.
    this.material.transparent = this.visible < 0.99;
    this.material.opacity = this.visible;
    this.renderer.render(this.scene, this.camera);
  }

  /** Releases GPU memory (call when the try-on stops). */
  dispose() {
    this.textures.forEach((p) => p.then((t) => t.dispose()));
    this.scene.traverse((o) => {
      o.geometry?.dispose?.();
      (Array.isArray(o.material) ? o.material : [o.material]).forEach((mat) => mat?.dispose?.());
    });
    this.envMap.dispose();
    this.renderer.dispose();
  }
}
