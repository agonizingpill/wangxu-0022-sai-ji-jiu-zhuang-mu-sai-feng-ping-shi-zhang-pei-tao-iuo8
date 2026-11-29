CREATE TABLE cork_trials (
    code text PRIMARY KEY,
    lot_code text NOT NULL REFERENCES cork_lots(code),
    neck_code text NOT NULL REFERENCES neck_groups(code),
    humidity_pct integer NOT NULL CHECK (humidity_pct BETWEEN 40 AND 80),
    measured_cork_mm numeric(5,2) NOT NULL CHECK (measured_cork_mm BETWEEN 16 AND 35),
    phase text NOT NULL DEFAULT 'queued' CHECK (phase IN ('queued','screened','held','released'))
);
CREATE TABLE fitting_predictions (
    trial_code text PRIMARY KEY REFERENCES cork_trials(code),
    estimated_pull_n double precision NOT NULL CHECK (estimated_pull_n > 0),
    slope double precision NOT NULL CHECK (slope > 0),
    noise_ratio double precision NOT NULL CHECK (noise_ratio > 0),
    n integer NOT NULL CHECK (n >= 8),
    training_digest text NOT NULL CHECK (length(training_digest)=64)
);
CREATE TABLE physical_pull_checks (
    trial_code text NOT NULL REFERENCES cork_trials(code),
    sample_code text NOT NULL,
    humidity_pct integer NOT NULL CHECK (humidity_pct BETWEEN 40 AND 80),
    actual_pull_n numeric(7,2) NOT NULL CHECK (actual_pull_n > 0),
    PRIMARY KEY (trial_code,sample_code)
);
CREATE TABLE lot_fit_releases (
    trial_code text PRIMARY KEY REFERENCES cork_trials(code),
    release_ref text NOT NULL UNIQUE,
    signed_by text NOT NULL REFERENCES users(username)
);
