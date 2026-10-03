// Three.js layer over the camera picture (docs/08 §5): camera matched to the video's field of view, GLB cache per
// asset version, room lighting, depth-only occluders (HEAD_V1 / HAND_V1) and colour overrides (ADR-018).

import * as THREE from '../../../vendor/three/build/three.module.js';
import { GLTFLoader } from '../../../vendor/three/examples/jsm/loaders/GLTFLoader.js';
import { RoomEnvironment } from '../../../vendor/three/examples/jsm/environments/RoomEnvironment.js';
import { FACE_TRIANGLES, FACE_VERTICES } from './face_mesh.js';

/** @type {Map<string, Promise<THREE.Group>>} GLB cache: a colour switch never downloads the model again. */
const cache = new Map();
/** @type {Map<string, Promise<THREE.Texture>>} 2D try-on cut-outs */
const textures = new Map();

/** @param {string} url */
export function loadModel(url) {
  if (!cache.has(url)) cache.set(url, new GLTFLoader().loadAsync(url).then((gltf) => gltf.scene));
  return /** @type {Promise<THREE.Group>} */ (cache.get(url));
}

/** Depth (metres) of the model's front part that sets its centre: the frame and lenses, not temples or earhooks. */
const FRONT_PART_M = 0.02;

/**
 * Moves the model so the point named by `pivot` sits at its origin (the anchor). For glasses ('front') the centre
 * comes from the front part only: temples and earhooks curve down behind the ears and would pull the centre
 * below the lenses, lifting the lenses above the eyes.
 * @param {THREE.Object3D} model
 * @param {'front'|'top'|'centre'} pivot
 */
function pivotModel(model, pivot) {
  model.updateMatrixWorld(true);
  const bounds = new THREE.Box3().setFromObject(model);
  const centre = bounds.getCenter(new THREE.Vector3());
  if (pivot === 'front') {
    const front = new THREE.Box3();
    const point = new THREE.Vector3();
    model.traverse((node) => {
      const position = node.isMesh ? node.geometry.attributes.position : null;
      for (let i = 0; position && i < position.count; i += 1) {
        point.fromBufferAttribute(position, i).applyMatrix4(node.matrixWorld);
        if (point.z >= bounds.max.z - FRONT_PART_M) front.expandByPoint(point);
      }
    });
    if (!front.isEmpty()) front.getCenter(centre);
    centre.z = bounds.max.z;
  }
  if (pivot === 'top') centre.y = bounds.max.y;
  model.position.sub(centre);
}

/**
 * Glass-like lenses (KHR_materials_transmission) only show the 3D scene through them — here that is empty, so they
 * render solid black. They become a see-through tint over the camera picture instead: darker lenses keep more
 * tint, clear lenses almost none; reflections are toned down (console: Live try-on settings → lens).
 * @param {THREE.Material} material
 * @param {{opacity: number, reflection: number}} lens
 * @returns {boolean} true when the material is a lens
 */
function asLens(material, lens) {
  // Glass from the source file, or a see-through material our asset pipeline kept for it (alpha-blended).
  if (!material.transmission && !(material.transparent && material.opacity < 1)) return false;
  const luminance = material.color ? 0.2126 * material.color.r + 0.7152 * material.color.g + 0.0722 * material.color.b : 0;
  material.transmission = 0;
  material.thickness = 0;
  material.iridescence = 0;
  material.transparent = true;
  material.depthWrite = false;
  material.opacity = lens.opacity * (1 - 0.85 * Math.min(luminance * 4, 1));
  material.envMapIntensity = lens.reflection;
  return true;
}

/** Depth-only material: hides what is behind the head/hand without drawing anything. */
const occluderMaterial = () => new THREE.MeshBasicMaterial({ colorWrite: false, depthWrite: true, side: THREE.DoubleSide });

export class TryOnScene {
  /**
   * @param {HTMLCanvasElement} canvas
   * @param {{fovDeg: number}} options
   */
  constructor(canvas, { fovDeg }) {
    this.renderer = new THREE.WebGLRenderer({ canvas, alpha: true, antialias: true, preserveDrawingBuffer: true });
    this.renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
    this.renderer.outputColorSpace = THREE.SRGBColorSpace;
    this.scene = new THREE.Scene();
    const environment = new THREE.PMREMGenerator(this.renderer);
    this.scene.environment = environment.fromScene(new RoomEnvironment(), 0.04).texture;
    this.camera = new THREE.PerspectiveCamera(fovDeg, 1, 0.01, 10);
    /** @type {THREE.Group[]} */
    this.instances = [];
    /** @type {THREE.Mesh|null} */
    this.occluder = null;
    /** @type {Map<THREE.Material, {color: THREE.Color, metalness: number, roughness: number}>} */
    this.originals = new Map();
  }

  /** @param {number} width @param {number} height video size */
  resize(width, height) {
    this.renderer.setSize(width, height, false);
    this.camera.aspect = width / height;
    this.camera.updateProjectionMatrix();
  }

  /**
   * @param {string} url GLB
   * @param {number} count instances (earrings: 2)
   * @param {'front'|'top'|'centre'} pivot
   * @param {{opacity: number, reflection: number}} [lens]
   */
  async setModel(url, count, pivot, lens = { opacity: 0.7, reflection: 0.1 }) {
    const source = await loadModel(url);
    this.instances.forEach((group) => this.scene.remove(group));
    this.originals.clear();
    this.instances = Array.from({ length: count }, (_, index) => {
      const model = source.clone(true);
      model.traverse((node) => {
        if (node.isMesh) {
          node.material = node.material.clone();
          // envMapIntensity only applies to a material's own envMap, not to scene.environment: give lenses one.
          if (asLens(node.material, lens)) node.material.envMap = this.scene.environment;
          node.renderOrder = 1;
          this.originals.set(node.material, {
            color: node.material.color?.clone(),
            metalness: node.material.metalness,
            roughness: node.material.roughness,
          });
        }
      });
      pivotModel(model, pivot);
      if (index === 1) model.scale.x = -1; // the second earring is the mirror image
      const group = new THREE.Group();
      group.add(model);
      group.visible = false;
      this.scene.add(group);
      return group;
    });
  }

  /**
   * P9 2D try-on: the cut-out product photo as a flat, real-size card (no 3D model needed).
   * @param {string} url transparent PNG
   * @param {{width: number, height: number}} sizeMm
   * @param {number} count instances (earrings: 2)
   * @param {'front'|'top'|'centre'} pivot 'top' hangs the card from the anchor (earrings, necklace)
   */
  async setSprite(url, sizeMm, count, pivot) {
    if (!textures.has(url)) textures.set(url, new THREE.TextureLoader().loadAsync(url));
    const texture = await textures.get(url);
    texture.colorSpace = THREE.SRGBColorSpace;
    const [width, height] = [sizeMm.width / 1000, sizeMm.height / 1000];
    this.instances.forEach((group) => this.scene.remove(group));
    this.originals.clear();
    this.instances = Array.from({ length: count }, (_, index) => {
      const card = new THREE.Mesh(
        new THREE.PlaneGeometry(width, height),
        new THREE.MeshBasicMaterial({ map: texture, transparent: true, side: THREE.DoubleSide, depthWrite: false }),
      );
      card.renderOrder = 1;
      if (pivot === 'top') card.position.y = -height / 2;
      if (index === 1) card.scale.x = -1; // the second earring is the mirror image
      const group = new THREE.Group();
      group.add(card);
      group.visible = false;
      this.scene.add(group);
      return group;
    });
  }

  /**
   * HEAD_V1: an ellipsoid head; HAND_V1: an elliptic cylinder along the wrist or finger.
   * @param {'HEAD_V1'|'HAND_V1'|'NONE'} kind
   * @param {{head_size_mm: number[], head_centre_mm: number[], face_inset_mm?: number, wrist_size_mm: number[], finger_width_mm: number}} live
   * @param {string} anchor
   */
  setOccluder(kind, live, anchor) {
    if (this.occluder) this.scene.remove(this.occluder);
    this.occluder = null;
    if (kind === 'NONE') return;
    let mesh;
    if (kind === 'HEAD_V1') {
      // Centimetres, the canonical face space: the real face surface hides what is behind the face (frame centre
      // stays visible, nose and cheeks occlude correctly); an ellipsoid set back behind it hides the temples.
      mesh = new THREE.Group();
      const face = new THREE.BufferGeometry();
      face.setAttribute('position', new THREE.BufferAttribute(FACE_VERTICES, 3));
      face.setIndex(new THREE.BufferAttribute(FACE_TRIANGLES, 1));
      const faceMesh = new THREE.Mesh(face, occluderMaterial());
      faceMesh.position.z = -(live.face_inset_mm ?? 0) / 10; // mm → cm, pushed back into the head
      mesh.add(faceMesh);
      const back = new THREE.Mesh(new THREE.SphereGeometry(1, 32, 24), occluderMaterial());
      back.scale.set(...live.head_size_mm.map((mm) => mm / 20));
      back.position.set(...live.head_centre_mm.map((mm) => mm / 10));
      mesh.add(back);
      mesh.children.forEach((child) => (child.renderOrder = 0));
    } else {
      const finger = anchor === 'FINGER';
      const [width, thickness] = finger ? [live.finger_width_mm, live.finger_width_mm] : live.wrist_size_mm;
      // Cylinder along the local Y axis (forearm / finger), ellipse across X (width) and Z (thickness).
      mesh = new THREE.Mesh(new THREE.CylinderGeometry(1, 1, finger ? 0.06 : 0.2, 24), occluderMaterial());
      mesh.scale.set(width / 2000, 1, thickness / 2000);
      if (finger) mesh.rotation.x = Math.PI / 2; // the ring's frame has the finger along Z
    }
    mesh.renderOrder = 0;
    const group = new THREE.Group();
    group.add(mesh);
    group.visible = false;
    this.occluder = /** @type {any} */ (group);
    this.scene.add(group);
  }

  /** @param {THREE.Object3D} object @param {{position: number[], quaternion: number[], scale: number}|null} pose */
  static place(object, pose) {
    object.visible = Boolean(pose);
    if (!pose) return;
    object.position.fromArray(pose.position);
    object.quaternion.fromArray(pose.quaternion);
    object.scale.setScalar(pose.scale);
  }

  /** @param {({position: number[], quaternion: number[], scale: number}|null)[]|null} poses */
  update(poses, occluderPose) {
    this.instances.forEach((group, index) => TryOnScene.place(group, poses?.[index] ?? null));
    if (this.occluder) TryOnScene.place(this.occluder, poses ? occluderPose : null);
  }

  render() {
    this.renderer.render(this.scene, this.camera);
  }

  /**
   * ADR-018 colour switch: material name → {base_color, metalness, roughness}; "*" applies to every material.
   * @param {Object<string, {base_color?: string, metalness?: number, roughness?: number}>} overrides
   */
  applyMaterials(overrides = {}) {
    performance.mark('tryon-material-start');
    for (const [material, original] of this.originals) {
      const values = overrides[material.name] ?? overrides['*'];
      if (original.color) material.color.copy(values?.base_color ? new THREE.Color(values.base_color) : original.color);
      material.metalness = values?.metalness ?? original.metalness;
      material.roughness = values?.roughness ?? original.roughness;
      material.needsUpdate = true;
    }
    performance.measure('tryon-material-swap', 'tryon-material-start');
  }
}
