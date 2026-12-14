import numpy as np
import scipy.sparse as sp


def bus_index(tables):
    """Bus name -> row/column number in Ybus (0 .. n-1)."""
    return {name: k for k, name in enumerate(tables["Node"]["name"])}


def build_branch_ybus(tables, idx):
    """Ybus with lines and transformers only, as a sparse matrix. Shunts are added separately."""
    base_mva = tables["Network"]["base_mva"][0]
    f_hz = tables["Network"]["f_hz"][0]
    base_kv = dict(zip(tables["Node"]["name"], tables["Node"]["base_kv"]))

    n = len(idx)
    # Ybus is collected as a list of stamps (row, column, value) instead of a full n x n array.
    rows, cols, vals = [], [], []

    def stamp(r, c, value):
        """Add value to Y[r, c]. Stamps on the same (r, c) are added up when the matrix is built."""
        rows.append(r)
        cols.append(c)
        vals.append(value)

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

        # the four stamps
        stamp(i, i, y_series + y_charge / 2)
        stamp(j, j, y_series + y_charge / 2)
        stamp(i, j, -y_series)
        stamp(j, i, -y_series)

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
        stamp(h, h, (y_series + y_shunt) / (abs(t) ** 2))
        stamp(h, l, -y_series / np.conj(t))
        stamp(l, h, -y_series / t)
        stamp(l, l, y_series + y_shunt)

    # Build the sparse matrix from the stamps. Converting to CSR adds up the stamps that
    # land on the same (r, c), exactly like += did. CSR is fast for Ybus @ V.
    return sp.coo_matrix((vals, (rows, cols)), shape=(n, n), dtype=complex).tocsr()

def shunt_admittances(tables, idx):
    """Shunt admittance at each bus (pu), as a vector of length n."""
    base_mva = tables["Network"]["base_mva"][0]
    base_kv = dict(zip(tables["Node"]["name"], tables["Node"]["base_kv"]))

    y_sh = np.zeros(len(idx), dtype=complex)
    for sh in tables["Shunt"].itertuples():
        k = idx[sh.node]

        # (S1 shunt formula, with sections and nom_u_kv)
        y_sh[k] += sh.sections * (sh.p_mw - 1j * sh.q_mvar) / base_mva * (
            base_kv[sh.node] / sh.nom_u_kv) ** 2

    return y_sh


def build_ybus(tables, idx):
    """Full Ybus = branches + shunts on the diagonal. Returns both, as sparse matrices."""
    Y_branch = build_branch_ybus(tables, idx)
    Ybus = (Y_branch + sp.diags(shunt_admittances(tables, idx))).tocsr()
    return Ybus, Y_branch

def bus_data(tables, idx):
    """Bus types, scheduled injections (pu, generation positive) and start voltages."""
    base_mva = tables["Network"]["base_mva"][0]
    n = len(idx)

    bus_type = ["pq"] * n
    P_spec = np.zeros(n)
    Q_spec = np.zeros(n)
    V_mag = np.ones(n)    # flat start: 1 pu ...
    V_ang = np.zeros(n)   # ... and 0 rad

    for ld in tables["Load"].itertuples():
        k = idx[ld.node]
        # a load consumes, so subtract its p and q (in pu) from P_spec[k] and Q_spec[k]
        P_spec[k] -= ld.p_mw / base_mva
        Q_spec[k] -= ld.q_mvar / base_mva

    for g in tables["Generator"].itertuples():
        k = idx[g.node]
        bus_type[k] = "pv"
        # bus k becomes "pv"; add the generator's p (pu) to P_spec[k];
        P_spec[k] += g.p_mw / base_mva
        # its vm_pu becomes the voltage magnitude of bus k
        V_mag[k] = g.vm_pu

    for eg in tables["ExternalGrid"].itertuples():
        k = idx[eg.node]
        bus_type[k] = "slack"
        # bus k becomes "slack"; set V_mag[k] from vm_pu;
        V_mag[k] = eg.vm_pu
        # V_ang[k] from va_degree (converted to radians)
        V_ang[k] = np.deg2rad(eg.va_degree)

    return bus_type, P_spec, Q_spec, V_mag, V_ang

if __name__ == "__main__":
    from pathlib import Path
    from case_io import load_case

    for case in ["ieee14", "ieee30", "ieee57", "ieee118", "ieee300"]:
        tables = load_case(Path(__file__).parent.parent / "cases" / "json" / f"{case}.json")
        idx = bus_index(tables)
        Ybus, Y_branch = build_ybus(tables, idx)
        base_mva = tables["Network"]["base_mva"][0]

        V = np.zeros(len(idx), dtype=complex)
        S_ref = np.zeros(len(idx), dtype=complex)
        for r in tables["Result_Node"].itertuples():
            k = idx[r.node]
            V[k] = r.vm_pu * np.exp(1j * np.deg2rad(r.va_degree))
            S_ref[k] = -(r.p_mw + 1j * r.q_mvar) / base_mva

        S = V * np.conj(Y_branch @ V)
        n = len(idx)
        print(case, "max error (pu):", np.abs(S - S_ref).max(),
              f"| Ybus: {Ybus.nnz} nonzeros of {n * n} ({Ybus.nnz / n ** 2:.1%})")

    tables = load_case(Path(__file__).parent.parent / "cases" / "json" / "ieee14.json")
    idx = bus_index(tables)
    bus_type, P_spec, Q_spec, V_mag, V_ang = bus_data(tables, idx)
    print(bus_type)
    print("matches Node.bus_type:", bus_type == list(tables["Node"]["bus_type"]))
    print("Bus 2: P_spec =", P_spec[1], " V_mag =", V_mag[1])    