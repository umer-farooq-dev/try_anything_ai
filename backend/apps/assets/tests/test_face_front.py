"""AI-made glasses can face any horizontal direction; the pipeline turns the front to +Z before measuring."""

import numpy as np
import pytest
import trimesh

from apps.assets import geometry
from apps.tryon.providers.fake import fake_glb


@pytest.mark.parametrize("turn", [0, 90, 180, -90])
def test_glasses_front_ends_up_facing_plus_z(turn):
    parts = geometry.centre(geometry.load(fake_glb()))
    rotation = trimesh.transformations.rotation_matrix(np.radians(turn), [0, 1, 0])
    for part in parts:
        part.apply_transform(rotation)
    geometry.face_front(parts)
    whole = geometry.merged(geometry.centre(parts))
    width, _, depth = whole.extents
    assert width == pytest.approx(0.2, abs=1e-5) and depth == pytest.approx(0.169, abs=1e-5)  # frame across X
    front = whole.vertices[whole.vertices[:, 2] > whole.bounds[1][2] - 0.01]
    assert np.ptp(front[:, 0]) == pytest.approx(0.2, abs=1e-5)  # the full-width front plate is at +Z
