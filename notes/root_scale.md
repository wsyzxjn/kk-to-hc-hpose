# Root offset / scale

Calibration for the first pose: HC `sou_f_00` M_Idle hips local pos ≈ (0, 0.0747, −0.1641) versus KK `khs_f_00` mapped ≈ (0, 0.0709, −0.2050) with near-identical rotation — same lying pose, ~4cm Z gap, both sides in meters — so root translation scaling stays off during retarget and height differences are handled afterwards through `rootmotionoffset`; `cf_n_height` has no track in these clips, height still goes through HC's own scale bone.
