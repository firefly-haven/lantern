import asyncio

import numpy as np

from conftest import true_projector_px
from lantern.vision import sim
from lantern.vision.structured_light import decode, pattern_sequence, render_pattern


def test_sequence_has_inverse_pairs_and_complements():
    seq = pattern_sequence(1280, 800, 8)
    names = [s.name for s in seq]
    assert names[:2] == ["white", "black"]
    assert len(seq) == 2 + 2 * (7 + 6)  # 10 px x-stripes, 12.5 px y-stripes
    for s in seq[2:]:
        if not s.inverted:
            a = render_pattern(s.name, 1280, 800)
            b = render_pattern(s.name[:-1] + "i", 1280, 800)
            assert np.all(a.astype(int) + b == 255)


def test_adjacent_stripes_differ_in_exactly_one_bit():
    bits = np.stack([render_pattern(f"gray-x-{b}-p", 1280, 8)[0] > 0 for b in range(7)])
    cells = bits[:, ::10]  # one column per 10 px cell
    flips = np.abs(np.diff(cells.astype(int), axis=1)).sum(axis=0)
    assert np.all(flips == 1)


async def _capture(world, names):
    cam, proj = sim.SimCamera(world), sim.SimProjector(world)
    frames = {}
    for n in names:
        await proj.show(n)
        frames[n] = await cam.capture()
    return frames


def test_decode_matches_ground_truth(make_world):
    world = make_world(sim.wall(1.5), sim.Pose(yaw=12, pitch=4))
    frames = asyncio.run(_capture(world, [s.name for s in pattern_sequence(1280, 800)]))
    corr = decode(frames, 1280, 800)
    assert len(corr.cam) > 3000
    err = np.linalg.norm(true_projector_px(world, corr.cam) - corr.proj, axis=1)
    assert np.median(err) < 1.0
    assert np.percentile(err, 95) < 3.0


def test_decode_survives_defocus_by_dropping_fine_bits(make_world):
    # ~26 px blur: the finest 10 px stripes wash out completely
    world = make_world(sim.wall(2.4), servo_deg=-45.0, blur_px_per_deg=0.3)
    frames = asyncio.run(_capture(world, [s.name for s in pattern_sequence(1280, 800)]))
    assert len(decode(frames, 1280, 800).cam) < 150
    coarse = decode(frames, 1280, 800, drop_bits=2)
    assert len(coarse.cam) >= 400
    err = np.linalg.norm(true_projector_px(world, coarse.cam) - coarse.proj, axis=1)
    assert np.median(err) < 2.0


def test_moderate_defocus_still_decodes_at_full_resolution(make_world):
    world = make_world(sim.wall(2.4), servo_deg=-45.0, blur_px_per_deg=0.12)  # ~11 px blur
    frames = asyncio.run(_capture(world, [s.name for s in pattern_sequence(1280, 800)]))
    corr = decode(frames, 1280, 800)
    assert len(corr.cam) > 3000
    err = np.linalg.norm(true_projector_px(world, corr.cam) - corr.proj, axis=1)
    assert np.median(err) < 1.5
