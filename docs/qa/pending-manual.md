# Pending manual work (do later, before launch)

The founder decided on 2026-10-03 to finish all phases first and come back to these. Each phase's evidence file
has the details; this page is the single list to work through.

| # | Phase | What | Who | Needs |
|---|---|---|---|---|
| 1 | 4 | Publish the legal pages (privacy, terms, cookies) in Content → Pages | Founder | Legal text |
| 2 | 4 | Lighthouse (speed) and k6 (load) runs | Claude Code | Staging server |
| 3 | 4 | Khaadi and Sapphire spiders; Metro Shoes address | Claude Code / founder | Site access |
| 4 | 5 | Stripe sandbox: full subscribe → renew → cancel → refund run | Founder (guided) | Stripe test keys in the console |
| 5 | 5 | Optional: console screen for per-user access overrides (AccessOverride) | Claude Code | — |
| 6 | 6 | Pilot glasses 3D models: ≥ 80 % approved, review < 5 min (gate) | Founder + Claude Code | GPU (rented, e.g. RunPod) or the CPU TripoSR runner |
| 7 | 7 | Device QA on iPhone/Safari, Android/Chrome and a desktop browser (gate) | Founder | Staging over HTTPS + one published model |
| 8 | 7 | Confirm the glasses fit on the founder's own webcam after the fit fixes (`0c03d9e`) | Founder | Local servers or staging |
| 9 | all | Deploy staging on the Contabo VPS (24 cores, 120 GB, no GPU) | Claude Code + founder | Domain, SSH key access, whether other sites run there |
| 10 | 6/8 | GPU for 3D generation and dress try-on | Founder | Budget; Contabo GPU VPS is €999/month, RunPod RTX 4090 ≈ $0.34–0.74/hour |
| 11 | 8 | Choose a dress try-on model whose licence allows commercial use | Founder + Claude Code | Licence check |
| 12 | 9 | Watch device QA (slow wrist rotation, skin tones, light, both hands) and the watch template strap for 3D | Founder / Claude Code | Staging; GPU for 3D |
| 14 | 10 | Turn on recommendations (console → Advanced → Recommendations) after real products are imported; add a few editorial looks | Founder | Real catalog |
| 15 | 11 | Review one real brand report (Partners → brand → Make report) | Founder | Real traffic |
| 16 | 11 | Move one brand from scraping to its official API (Partners → brand → Move) | Founder + Claude Code | A brand's API access |
| 17 | 11 | Takedown drill: take a test source down and check it finishes within 24 h on the Takedowns board | Founder | Staging |
| 18 | 11 | Decide the PDF library for brand reports (OQ-13); HTML export works now | Founder | — |
| 19 | 8 | Golden set: run `manage.py vton_golden` on the GPU server, score the sheet, agree the pass mark per garment type and the cost ceiling; then turn on `vton_enabled` | Founder + Claude Code | GPU + model (#10, #11), consenting test models |
| 20 | 8 | Privacy assessment for photo try-on (photos of people, 24 h / 30 d retention, age check) before beta | Founder | Legal text |
| 21 | 8 | Run the ClamAV container next to the app on the server (`CLAMAV_HOST`) and set `STORAGE_CORS_ORIGINS` to the site address | Claude Code | Staging |
| 13 | 9 | Run gpu_service on the Contabo VPS in CPU mode (rembg only) for 2D cut-outs; register rembg in AI model licences | Claude Code + founder | Staging |

Laptop testing: the local website (port 8017) and local storage (port 9000) stop after two hours or a restart, and
the sample 3D glasses live in that storage. Ask Claude Code to "run the servers" to bring them back.
