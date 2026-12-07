import numpy as np


def bus_index(tables):
    """Bus name -> row/column number in Ybus (0 .. n-1)."""
    return {name: k for k, name in enumerate(tables["Node"]["name"])}


def build_branch_ybus(tables, idx):
    """Ybus with lines and transformers only. Shunts are added separately."""
    base_mva = tables["Network"]["base_mva"][0]
    f_hz = tables["Network"]["f_hz"][0]
    base_kv = dict(zip(tables["Node"]["name"], tables["Node"]["base_kv"]))

    n = len(idx)
    Y = np.zeros((n, n), dtype=complex)

    for line in tables["Line"].itertuples():
        if not line.in_service:
            continue
        i = idx[line.from_node]
        j = idx[line.to_node]

        z_base = (base_kv[line.from_node] ** 2) / base_mva  # z_base of the from-bus in ohms
        z_pu = (line.r_ohm_per_km + 1j * line.x_ohm_per_km) * line.length_km / z_base
        y_series = 1 / z_pu # series impedance and admittance in pu

        y_charge =(line.g_us_per_km * 1e-6 +
                   1j * 2 * np.pi * f_hz * line.c_nf_per_km * 1e-9
        ) * line.length_km * z_base # total charging admittance in pu

        # the four stamps into Y:
        Y[i, i] += y_series + y_charge / 2
        Y[j, j] += y_series + y_charge / 2
        Y[i, j] -= y_series
        Y[j, i] -= y_series

    for tr in tables["Transformer"].itertuples():
        if not tr.in_service:
            continue
        h = idx[tr.hv_node]
        l = idx[tr.lv_node]
        vb_hv = base_kv[tr.hv_node]
        vb_lv = base_kv[tr.lv_node]

        # series impedance z_k (complex, pu)
        zk_mag = tr.vk_percent / 100 * (base_mva / tr.sn_mva) * (tr.vn_lv_kv / vb_lv) ** 2
        rk = tr.vkr_percent / 100 * (base_mva / tr.sn_mva) * (tr.vn_lv_kv / vb_lv) ** 2
        xk = np.sqrt((zk_mag ** 2) - (rk ** 2))
        z_k = rk + 1j * xk

        # magnetizing admittance Y_m (complex, pu)
        Ym_mag = abs(tr.i0_percent) / 100 * (tr.sn_mva / base_mva) * (vb_lv / tr.vn_lv_kv) ** 2
        gm = tr.pfe_kw / (1000 * base_mva) * (vb_lv / tr.vn_lv_kv) ** 2
        bm = np.sqrt((Ym_mag ** 2) - (gm ** 2))
        Y_m = gm - 1j * bm

        # off-nominal ratio t, also accounts for per-step phase shift
        n_tap = 1 + (tr.tap_pos - tr.tap_neutral) * tr.tap_step_percent / 100
        vr_hv = tr.vn_hv_kv * n_tap  if tr.tap_side == "hv"  else tr.vn_hv_kv
        vr_lv = tr.vn_lv_kv * n_tap  if tr.tap_side == "lv"  else tr.vn_lv_kv
        angle = tr.shift_degree + (tr.tap_pos - tr.tap_neutral) * tr.tap_step_degree
        t = (vr_hv / vb_hv) / (vr_lv / vb_lv) * np.exp(1j * np.deg2rad(angle))

        if Y_m == 0:
            z_series = z_k
            y_shunt = 0
        else:
            z_a = z_k / 2
            z_m = 1 / Y_m
            z_series = ((z_a ** 2) + 2 * z_a * z_m) / z_m
            y_shunt = 1 / (z_a + 2 * z_m)

        y_series = 1 / z_series
        # the four stamps
        Y[h, h] += (y_series + y_shunt) / (abs(t) ** 2)
        Y[h, l] -= y_series / np.conj(t)
        Y[l, h] -= y_series / t
        Y[l, l] += y_series + y_shunt

    return Y


if __name__ == "__main__":
    from pathlib import Path
    from case_io import load_case

    tables = load_case(Path(__file__).parent.parent / "cases" / "json" / "ieee14.json")
    idx = bus_index(tables)
    Y = build_branch_ybus(tables, idx)
    print("Y[0,1] =", np.round(Y[0, 1], 4))
    print("Y[0,0] =", np.round(Y[0, 0], 4))
    print("Y[3,6] =", np.round(Y[3, 6], 4))
    print("Y[3,3] =", np.round(Y[3, 3], 4))