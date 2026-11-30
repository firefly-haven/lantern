# Lantern head CAD

Parametric Autodesk Fusion scripts for the V0.2 projector head (Dell M110, Raspberry Pi 4, camera, MPU-6050, SG90 focus servo). These are original models; dimensions come from part datasheets and manuals, with sources noted in each script.

- `lantern_head_v1.py`, `lantern_head_v2.py`, `lantern_head_v3.py`: head design iterations. **v3 is current.** It prints as Base, Top Deck, Focus Rail, Focus Carriage, and Focus Tab Cap.
- `flib.py`: shared Fusion helper library that gets prepended to each model script.
- `fmcp.py`, `fx.py`, `sweep.py`: drive Fusion through its MCP server to build, verify, and render models. Set `FUSION_MCP_URL` if Fusion is not on `http://127.0.0.1:27182/mcp`.
- `laser_test_kit.py` and `laser_test/`: 3 mm laser-cut tolerance coupons (projector templates, Pi/camera/IMU fit, SG90 pockets, hole/nut and kerf gauges) that check v3's fits before printing. Requires `ezdxf` and `matplotlib`.
- `*.png`: renders. `vision_wall_compare.jpg` compares uncorrected and keystone-corrected output from the simulated rig.

Cut the tolerance kit before printing to check fits.
