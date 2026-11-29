CREATE TABLE paired_gauge_samples (
    coupon text PRIMARY KEY,
    material text NOT NULL CHECK (material IN ('natural','agglomerate')),
    humidity_band integer NOT NULL CHECK (humidity_band BETWEEN 40 AND 80 AND humidity_band % 5=0),
    gap_a double precision NOT NULL CHECK (gap_a BETWEEN 0.1 AND 10),
    gap_b double precision NOT NULL CHECK (gap_b BETWEEN 0.1 AND 10),
    force_a double precision NOT NULL CHECK (force_a BETWEEN 10 AND 800),
    force_b double precision NOT NULL CHECK (force_b BETWEEN 10 AND 800)
);
