# KK → HC state map

With the `S_/M_/L_` height prefixes stripped, most names map 1:1 (Idle, Insert, WLoop1/2, SLoop1/2, OLoop, Pull, Drop); KK InsertIdle fills HC `D_Idle`, KK WLoop2/SLoop2 double as the single `D_WLoop`/`D_SLoop`, the orgasm starts map onto the `Orgasm{M,S,F}_{IN,OUT}` family and every orgasm loop reuses OLoop — which covers all HC-mandatory `D_*` states KK lacks. Machine-readable version: `state_map.json`.
