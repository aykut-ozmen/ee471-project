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

        # TODO 4: the four stamps into Y[i, i], Y[j, j], Y[i, j], Y[j, i]
        Y[i, i] += y_series + y_charge / 2
        Y[j, j] += y_series + y_charge / 2
        Y[i, j] -= y_series
        Y[j, i] -= y_series
        
    # transformers come in the next step

    return Y


if __name__ == "__main__":
    from pathlib import Path
    from case_io import load_case

    tables = load_case(Path(__file__).parent.parent / "cases" / "json" / "ieee14.json")
    idx = bus_index(tables)
    Y = build_branch_ybus(tables, idx)
    print("Y[0,1] =", np.round(Y[0, 1], 4))
    print("Y[0,0] =", np.round(Y[0, 0], 4))