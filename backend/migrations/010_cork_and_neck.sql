CREATE TABLE cork_lots (
    code text PRIMARY KEY,
    supplier text NOT NULL,
    material text NOT NULL CHECK (material IN ('natural','agglomerate')),
    available integer NOT NULL CHECK (available >= 0),
    quarantine_note text
);
CREATE TABLE neck_groups (
    code text PRIMARY KEY,
    bore_mm numeric(5,2) NOT NULL CHECK (bore_mm BETWEEN 15 AND 25),
    min_pull_n numeric(7,2) NOT NULL CHECK (min_pull_n > 0),
    max_pull_n numeric(7,2) NOT NULL CHECK (max_pull_n > min_pull_n)
);
