import * as THREE from 'three';
import {GLTFLoader} from 'three/addons/loaders/GLTFLoader.js';
import {FaceLandmarker, FilesetResolver} from './node_modules/@mediapipe/tasks-vision/vision_bundle.mjs';
const $ = id => document.getElementById(id);
let detector, renderer, stream, sceneToDispose, active = false, generation = 0;
let report = {status:'not_run', samples:0};
const percentile = (values, q) => values.length ? [...values].sort((a,b)=>a-b)[Math.ceil(values.length*q)-1] : null;
function stop() {
  active = false; generation++;
  stream?.getTracks().forEach(track=>track.stop()); stream = null;
  detector?.close(); detector = null;
  sceneToDispose?.traverse(object => {
    object.geometry?.dispose();
    const materials = object.material ? (Array.isArray(object.material) ? object.material : [object.material]) : [];
    for (const material of materials) {
      for (const value of Object.values(material)) if (value?.isTexture) { value.source?.data?.close?.(); value.dispose(); }
      material.dispose();
    }
  });
  sceneToDispose = null;
  renderer?.dispose(); renderer?.domElement.remove(); renderer = null;
  $('video').srcObject = null; $('start').disabled = false; $('stop').disabled = true;
}
$('stop').onclick = () => {stop(); $('status').textContent = 'Stopped. Camera released.';};
document.addEventListener('visibilitychange', () => {if(document.hidden) stop();});
window.addEventListener('pagehide', stop);
$('start').onclick = async () => {
  if (!$('consent').checked || !$('model').files[0]) { $('status').textContent = 'Select a model and consent first.'; return; }
  stop(); const run = generation;
  $('start').disabled = true; $('stop').disabled = false;
  report = {status:'initializing', samples:0, library_versions:{three:'0.186.0', mediapipe:'1.0.1'}};
  const durations = [], intervals = []; let last = 0, previousVideo = -1;
  try {
    if (!isSecureContext || !navigator.mediaDevices?.getUserMedia) throw new Error('Camera requires localhost or HTTPS.');
    const modelFile = $('model').files[0];
    if (modelFile.size > 30*1024*1024) throw new Error('Model exceeds 30 MB limit.');
    const bytes = await modelFile.arrayBuffer();
    report.model_sha256 = Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',bytes)),v=>v.toString(16).padStart(2,'0')).join('');
    const started = performance.now();
    const vision = await FilesetResolver.forVisionTasks('./node_modules/@mediapipe/tasks-vision/wasm');
    const loaded = await FaceLandmarker.createFromOptions(vision, {baseOptions:{modelAssetBuffer:new Uint8Array(bytes)}, runningMode:'VIDEO', numFaces:1});
    if (run !== generation) {loaded.close(); return;}
    detector = loaded; report.model_load_ms = performance.now()-started;
    renderer = new THREE.WebGLRenderer({alpha:true, antialias:true});
    $('stage').append(renderer.domElement);
    const scene = new THREE.Scene(), camera = new THREE.OrthographicCamera(-1,1,1,-1,0.1,100);
    sceneToDispose = scene;
    camera.position.z = 10;
    scene.add(new THREE.HemisphereLight(0xffffff,0x8899aa,3));
    const glasses = new THREE.Group(); scene.add(glasses);
    const asset = $('asset').files[0];
    if (asset) {
      if (asset.size > 3*1024*1024) throw new Error('GLB exceeds 3 MB pilot budget.');
      const manager = new THREE.LoadingManager();
      manager.setURLModifier(url => {if(url.startsWith('blob:') || url.startsWith('data:')) return url; throw new Error('GLB external resource blocked. Use a self-contained asset.');});
      const time = performance.now();
      const gltf = await new GLTFLoader(manager).parseAsync(await asset.arrayBuffer(),'');
      if (run !== generation) return;
      const box = new THREE.Box3().setFromObject(gltf.scene), size = box.getSize(new THREE.Vector3());
      const center = box.getCenter(new THREE.Vector3());
      if (!Number.isFinite(size.x) || size.x <= 0) throw new Error('GLB has invalid width.');
      gltf.scene.position.sub(center); const normalized = new THREE.Group(); normalized.add(gltf.scene); normalized.scale.setScalar(2/size.x); glasses.add(normalized);
      report.glb_load_ms = performance.now()-time; report.asset_mode = 'local_glb';
    } else {
      for (const x of [-0.55,0.55]) {
        const mesh = new THREE.Mesh(new THREE.TorusGeometry(0.4,0.045,8,32),new THREE.MeshBasicMaterial({color:0x8b70ff})); mesh.position.x = x; glasses.add(mesh);
      }
      const bridge = new THREE.Mesh(new THREE.BoxGeometry(0.35,0.05,0.05),new THREE.MeshBasicMaterial({color:0x8b70ff})); glasses.add(bridge);
      report.asset_mode = 'synthetic_no_glb_benchmark';
    }
    const acquired = await navigator.mediaDevices.getUserMedia({audio:false, video:{facingMode:'user',width:{ideal:640},height:{ideal:480}}});
    if (run !== generation) {acquired.getTracks().forEach(t=>t.stop()); return;}
    stream = acquired; $('video').srcObject = stream; await $('video').play();
    if (run !== generation) return;
    active = true; report.status = 'running'; $('status').textContent = 'Look forward, turn gently, then Stop. Test normal and low light.';
    function frame(now) {
      if (!active || run !== generation) return;
      try {
        const video = $('video');
        if (renderer.domElement.width !== video.videoWidth || renderer.domElement.height !== video.videoHeight) renderer.setSize(video.videoWidth,video.videoHeight,false);
        if (video.currentTime !== previousVideo) {
          previousVideo = video.currentTime;
          const begin = performance.now(), result = detector.detectForVideo(video,now);
          durations.push(performance.now()-begin); if(last) intervals.push(now-last); last = now;
          if(durations.length>1800) durations.shift(); if(intervals.length>1800) intervals.shift();
          const points = result.faceLandmarks[0]; glasses.visible = Boolean(points);
          if(points) {
            const a = points[33], b = points[263];
            glasses.position.set(a.x+b.x-1,1-a.y-b.y,0);
            glasses.scale.set(Math.abs(b.x-a.x)*1.4,Math.abs(b.x-a.x)*1.4*video.videoWidth/video.videoHeight,1);
            glasses.rotation.z = -Math.atan2((b.y-a.y)*video.videoHeight,(b.x-a.x)*video.videoWidth);
          }
          report.samples++; report.inference_p95_ms = percentile(durations,0.95);
          report.tracking_fps = intervals.length ? 1000/(intervals.reduce((a,b)=>a+b,0)/intervals.length) : null;
          $('metrics').textContent = JSON.stringify(report,null,2);
        }
        renderer.render(scene,camera); requestAnimationFrame(frame);
      } catch(error) {report.status='failed'; stop(); $('status').textContent=error.message;}
    }
    requestAnimationFrame(frame);
  } catch(error) {report.status='failed'; stop(); $('status').textContent = `${error.name}: ${error.message}`;}
};
$('export').onclick = () => {
  const status = report.status === 'failed' ? 'failed' : active ? 'running' : report.samples ? 'stopped' : report.status;
  const url = URL.createObjectURL(new Blob([JSON.stringify({...report,status, exported_at:new Date().toISOString()},null,2)],{type:'application/json'}));
  const a = document.createElement('a'); a.href=url; a.download='phase0-timing-report.json'; a.click(); setTimeout(()=>URL.revokeObjectURL(url),1000);
};
