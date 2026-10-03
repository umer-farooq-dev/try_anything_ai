"""P8-T12 golden set: runs fixed (person, garment) pairs through the active photo try-on model on our GPU server and
writes a scoring sheet for people to fill in. The pictures stay in a local folder outside the repository (the sheet
holds only file names, timings and empty score columns); the photos must be of consenting test models.

    python manage.py vton_golden --manifest golden/manifest.csv --images golden/ --results golden/results/

manifest.csv columns: case, person_file, garment_file, garment_type (TOP | BOTTOM | FULL_BODY)
"""

import csv
import time
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from apps.assets import services as assets
from apps.core import storage
from apps.tryon.providers.base import InferenceError, StorageRef

SCORES = ("realism_1_5", "garment_fidelity_1_5", "arms_hands_ok", "artefacts_none", "notes")
SHEET_DIR = Path(__file__).resolve().parents[5] / "docs" / "qa" / "phase-08"


class Command(BaseCommand):
    help = "Run the photo try-on golden set and write a scoring sheet to docs/qa/phase-08/."

    def add_arguments(self, parser):
        parser.add_argument("--manifest", required=True)
        parser.add_argument("--images", required=True, help="folder with the person and garment pictures")
        parser.add_argument("--results", required=True, help="local folder for the outputs (never committed)")

    def handle(self, *args, manifest, images, results, **options):
        entry = assets.active_model("VTON")
        if entry is None:
            raise CommandError("No VTON model is cleared for commercial use in AI model licences.")
        provider, out_dir = assets.provider(), Path(results)
        out_dir.mkdir(parents=True, exist_ok=True)
        rows = list(csv.DictReader(Path(manifest).open(encoding="utf-8")))
        stamp = timezone.now().strftime("%Y%m%d-%H%M")
        sheet = SHEET_DIR / f"golden-{stamp}.csv"
        SHEET_DIR.mkdir(parents=True, exist_ok=True)
        s3, bucket = storage.client(), storage.bucket_name("private-uploads")
        with sheet.open("w", newline="", encoding="utf-8") as handle:
            writer = csv.writer(handle)
            writer.writerow(["case", "garment_type", "model", "status", "seconds", "gpu_seconds", "result_file",
                             *SCORES])  # fmt: skip
            for row in rows:
                case = row["case"]
                refs = {}
                for name in ("person_file", "garment_file"):
                    key = f"golden/{stamp}/{case}-{name}.jpg"
                    s3.put_object(Bucket=bucket, Key=key, Body=(Path(images) / row[name]).read_bytes(),
                                  ContentType="image/jpeg")  # fmt: skip
                    refs[name] = StorageRef("private-uploads", key, "image/jpeg")
                output = StorageRef("private-results", f"golden/{stamp}/{case}-result.jpg", "image/jpeg")
                started = time.monotonic()
                try:
                    result = provider.vton(person=refs["person_file"], garment=refs["garment_file"],
                                           garment_type=row["garment_type"], output=output)  # fmt: skip
                    data = s3.get_object(Bucket=storage.bucket_name("private-results"), Key=output.key)["Body"].read()
                    target = out_dir / f"{case}-result.jpg"
                    target.write_bytes(data)
                    status, gpu, model, name = (
                        "ok",
                        result.gpu_seconds,
                        f"{result.model}@{result.model_version}",
                        target.name,
                    )
                except InferenceError as error:
                    status, gpu, model, name = error.code, 0.0, f"{entry.name}@{entry.version}", ""
                for ref in (refs["person_file"], refs["garment_file"], output):  # nothing stays in storage
                    s3.delete_object(Bucket=storage.bucket_name(ref.purpose), Key=ref.key)
                writer.writerow([case, row["garment_type"], model, status, round(time.monotonic() - started, 1), gpu,
                                 name, *([""] * len(SCORES))])  # fmt: skip
                self.stdout.write(f"{case}: {status}")
        self.stdout.write(f"scoring sheet: {sheet}")
