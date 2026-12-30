// Vision worker (docs/08 §5, ADR-012): runs MediaPipe on camera frames inside the browser. Frames arrive as
// ImageBitmaps and never leave this worker; only poses, a face box and a light level go back to the page.
//
// Messages in:  {type: 'init', tracker: 'face'|'hand'|'pose', bundleUrl, wasmBase, modelUrl, minConfidence}
//               {type: 'frame', bitmap: ImageBitmap, time: number}
// Messages out: {type: 'ready', delegate} | {type: 'error', reason} |
//               {type: 'result', time, found, confidence, box?, light, matrix?, landmarks?, world?, handedness?}
// Pose (photo guide, live garments): landmarks carry {x, y, visibility}, world {x, y, z} in metres.

/** @type {any} */
let tracker = null;
/** @type {'face'|'hand'|'pose'} */
let kind = 'face';
/** @type {OffscreenCanvas|null} */
let probe = null;

/** Average brightness 0..1 from a tiny copy of the frame (guidance: "find more light"). */
function lightLevel(bitmap) {
  probe ??= new OffscreenCanvas(16, 12);
  const context = probe.getContext('2d', { willReadFrequently: true });
  context.drawImage(bitmap, 0, 0, 16, 12);
  const { data } = context.getImageData(0, 0, 16, 12);
  let sum = 0;
  for (let i = 0; i < data.length; i += 4) sum += 0.2126 * data[i] + 0.7152 * data[i + 1] + 0.0722 * data[i + 2];
  return sum / (data.length / 4) / 255;
}

/** @param {{x: number, y: number}[]} points */
function box(points) {
  const xs = points.map((p) => p.x);
  const ys = points.map((p) => p.y);
  return [Math.min(...xs), Math.min(...ys), Math.max(...xs), Math.max(...ys)];
}

async function init({ tracker: wanted, bundleUrl, wasmBase, modelUrl, minConfidence }) {
  kind = wanted;
  const vision = await import(bundleUrl);
  const files = await vision.FilesetResolver.forVisionTasks(wasmBase, true);
  const Task = { face: vision.FaceLandmarker, hand: vision.HandLandmarker, pose: vision.PoseLandmarker }[kind];
  const options = (delegate) => ({
    baseOptions: { modelAssetPath: modelUrl, delegate },
    runningMode: 'VIDEO',
    ...{
      face: { numFaces: 1, outputFacialTransformationMatrixes: true, minFacePresenceConfidence: minConfidence,
              minFaceDetectionConfidence: minConfidence, minTrackingConfidence: minConfidence },
      hand: { numHands: 1, minHandPresenceConfidence: minConfidence, minHandDetectionConfidence: minConfidence,
              minTrackingConfidence: minConfidence },
      pose: { numPoses: 2, minPoseDetectionConfidence: minConfidence, minPosePresenceConfidence: minConfidence,
              minTrackingConfidence: minConfidence },
    }[kind],
  });
  // GPU delegate first; devices without worker WebGL fall back to the CPU.
  for (const delegate of ['GPU', 'CPU']) {
    try {
      tracker = await Task.createFromOptions(files, options(delegate));
      return delegate;
    } catch (error) {
      if (delegate === 'CPU') throw error;
    }
  }
  return 'CPU';
}

function detect(bitmap, time) {
  const light = lightLevel(bitmap);
  const result = tracker.detectForVideo(bitmap, time);
  bitmap.close();
  if (kind === 'pose') {
    const poses = result.landmarks ?? [];
    if (!poses.length) return { found: false, confidence: 0, light, people: 0 };
    // The tallest pose is the shopper. Another pose counts as a second person only when it is at least half as tall:
    // a small figure (a picture on the wall, someone far behind) must not block the photo.
    const tall = poses.map((pose) => {
      const [, top, , bottom] = box(pose);
      return bottom - top;
    });
    const main = tall.indexOf(Math.max(...tall));
    const people = tall.filter((height) => height >= tall[main] * 0.5).length;
    const points = poses[main].map(({ x, y, visibility }) => ({ x, y, visibility: visibility ?? 0 }));
    // metric landmarks (origin between the hips) for the 3D garment rig (ADR-038); poses and the photo guide ignore them
    const world = result.worldLandmarks?.[main]?.map(({ x, y, z }) => ({ x, y, z }));
    return { found: true, confidence: 1, light, people, box: box(points), landmarks: points, world };
  }
  if (kind === 'face') {
    const landmarks = result.faceLandmarks?.[0];
    const matrix = result.facialTransformationMatrixes?.[0]?.data;
    if (!landmarks || !matrix) return { found: false, confidence: 0, light };
    return { found: true, confidence: 1, light, box: box(landmarks), matrix: Array.from(matrix) };
  }
  const landmarks = result.landmarks?.[0];
  const world = result.worldLandmarks?.[0];
  if (!landmarks || !world) return { found: false, confidence: 0, light };
  const side = result.handedness?.[0]?.[0] ?? result.handednesses?.[0]?.[0];
  return {
    found: true,
    confidence: side?.score ?? 1,
    light,
    box: box(landmarks),
    landmarks: landmarks.map(({ x, y }) => ({ x, y })),
    world: world.map(({ x, y, z }) => ({ x, y, z })),
    handedness: side?.categoryName ?? 'Right',
  };
}

self.onmessage = async ({ data }) => {
  if (data.type === 'init') {
    try {
      self.postMessage({ type: 'ready', delegate: await init(data) });
    } catch {
      self.postMessage({ type: 'error', reason: 'MODEL_LOAD_FAILED' });
    }
    return;
  }
  if (data.type === 'frame') {
    if (!tracker) {
      data.bitmap.close();
      return;
    }
    try {
      self.postMessage({ type: 'result', time: data.time, ...detect(data.bitmap, data.time) });
    } catch {
      self.postMessage({ type: 'result', time: data.time, found: false, confidence: 0, light: 0 });
    }
  }
};
