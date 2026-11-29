CREATE TABLE bottling_runs (
    code text PRIMARY KEY,
    released_trial text NOT NULL REFERENCES lot_fit_releases(trial_code),
    bottles integer NOT NULL CHECK (bottles > 0),
    sealed_by text REFERENCES users(username)
);
CREATE TABLE hopper_loads (
    tray_ref text PRIMARY KEY,
    run_code text NOT NULL REFERENCES bottling_runs(code),
    lot_code text NOT NULL REFERENCES cork_lots(code),
    units integer NOT NULL CHECK (units > 0),
    scanned_by text NOT NULL REFERENCES users(username)
);
