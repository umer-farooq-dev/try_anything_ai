# F5 — Professional live clothing engine

Status: garment geometry and occlusion contract implemented; production
garment models remain gated by review and device QA.

`tryon/garment_engine.js` replaces the conceptual single affine rectangle with
a confidence gate, a deformable torso mesh (24 textured cells by default),
arm camera-occluder polygons and an explicit depth plan. It is pure geometry:
the shared F4 runtime supplies on-device pose landmarks and the page runner
supplies the reviewed garment layer. When shoulders/hips are not confidently
visible the engine returns no mesh, so a badly aligned shirt is hidden rather
than shown as a pasted poster.

The garment runner must provide reviewed anchors/masks for TOP, BOTTOM,
FULL_BODY, OUTERWEAR and SCARF. Product/category configuration remains the
database source of truth; no fit numbers or category decision belongs in the
storefront. Segmentation quality, hair/hand/depth masks and Pakistani garment
golden-set review are launch gates, not claims that a clean product PNG alone
is professional.
