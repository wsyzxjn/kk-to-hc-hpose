# HC insert template states

The official HC insert template controllers (`sou_f_00`/`sou_m_00` in `abdata/animator/h/{female,male}/000_01/sonyu.unity3d`) each hold 84 clips: for every height prefix `S_`/`M_`/`L_` there are Idle, Insert, WLoop1/2, SLoop1/2, OLoop, Pull, Drop and six Orgasm variants, plus a `D_`-prefixed 脱力 duplicate set with a single WLoop/SLoop. Full machine-readable list: `extract/hc_template/controller_clips.json` (regenerate with `tools/dump_states.py`).
