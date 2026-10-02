// Colour-variant editor (P6-T10): changing a colour or metal/rough value previews it on the model at once.
// CSP-safe: no inline JS. Applies to every material ("*" overrides), like the live try-on does.
const viewer = document.getElementById('asset-viewer');

function apply(form) {
  if (!viewer?.model) return;
  const color = form.querySelector('[name=base_color]').value;
  const metal = form.querySelector('[name=metalness]').value;
  const rough = form.querySelector('[name=roughness]').value;
  const rgb = [1, 3, 5].map((i) => parseInt(color.slice(i, i + 2), 16) / 255);
  for (const material of viewer.model.materials) {
    const pbr = material.pbrMetallicRoughness;
    pbr.setBaseColorFactor([...rgb, 1]);
    if (metal !== '') pbr.setMetallicFactor(Number(metal));
    if (rough !== '') pbr.setRoughnessFactor(Number(rough));
  }
}

document.querySelectorAll('form[data-material]').forEach((form) => {
  form.addEventListener('input', () => apply(form));
  form.addEventListener('focusin', () => apply(form));
});
