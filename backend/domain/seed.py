"""A North Ridge micro-winery's mock cork lots, bottle groups and paired gauge data."""
def seed(conn):
    conn.execute(
        "INSERT INTO cork_lots(code,supplier,material,available) VALUES "
        "('CORK-N11','North Vale Cork Co','natural',400),('CORK-N12','North Vale Cork Co','natural',250) "
        "ON CONFLICT DO NOTHING"
    )
    conn.execute(
        "INSERT INTO neck_groups(code,bore_mm,min_pull_n,max_pull_n) "
        "VALUES ('NECK-J12',18.60,250,395),('NECK-L14',19.40,230,370) ON CONFLICT DO NOTHING"
    )
    for i in range(12):
        nominal = 3.4 + i * .25
        gap_error = .02 + i % 3 * .002
        pull = 47 + 52 * nominal + (i % 3 - 1) * .4
        force_error = 2.2 + i % 2 * .15
        conn.execute(
            "INSERT INTO paired_gauge_samples(coupon,material,humidity_band,gap_a,gap_b,force_a,force_b) "
            "VALUES (%s,'natural',55,%s,%s,%s,%s) ON CONFLICT DO NOTHING",
            (f"BENCH-N-{i+1:02}", nominal-gap_error, nominal+gap_error, pull-force_error, pull+force_error),
        )
