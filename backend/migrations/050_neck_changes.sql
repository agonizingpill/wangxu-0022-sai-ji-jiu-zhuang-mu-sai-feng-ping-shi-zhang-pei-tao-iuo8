CREATE TABLE run_neck_changes (
    run_code text PRIMARY KEY REFERENCES bottling_runs(code),
    change_ref text NOT NULL UNIQUE,
    request_digest text NOT NULL CHECK (length(request_digest) = 64),
    from_trial text NOT NULL REFERENCES lot_fit_releases(trial_code),
    from_release_ref text NOT NULL,
    to_trial text NOT NULL REFERENCES lot_fit_releases(trial_code),
    to_release_ref text NOT NULL,
    neck_code text NOT NULL REFERENCES neck_groups(code),
    stopped_filled integer NOT NULL CHECK (stopped_filled >= 0),
    hopper_carry integer NOT NULL CHECK (hopper_carry >= 0),
    changed_by text NOT NULL REFERENCES users(username),
    changed_at timestamptz NOT NULL DEFAULT now()
);
ALTER TABLE hopper_loads ADD COLUMN segment integer NOT NULL DEFAULT 1 CHECK (segment >= 1);
CREATE TABLE bottling_segment_seals (
    run_code text NOT NULL REFERENCES bottling_runs(code),
    seq integer NOT NULL CHECK (seq >= 1),
    trial_code text NOT NULL REFERENCES lot_fit_releases(trial_code),
    release_ref text NOT NULL,
    filled_bottles integer NOT NULL CHECK (filled_bottles >= 0),
    sealed_by text NOT NULL REFERENCES users(username),
    sealed_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (run_code, seq)
);
