PRAGMA foreign_keys = ON;

BEGIN IMMEDIATE;

CREATE TABLE IF NOT EXISTS publishers (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL UNIQUE CHECK (length(trim(name)) > 0),
    url TEXT,
    accounts TEXT
);

CREATE TABLE IF NOT EXISTS channels (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL UNIQUE CHECK (length(trim(name)) > 0),
    url TEXT,
    channel_types TEXT,
    collection_targets TEXT
);

CREATE TABLE IF NOT EXISTS models (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL CHECK (length(trim(name)) > 0),
    publisher_id INTEGER REFERENCES publishers (id),
    published_at TEXT,
    variant_type TEXT,
    input_modalities TEXT,
    output_modalities TEXT,
    runtimes TEXT,
    scale TEXT,
    precisions TEXT,
    weight_bits TEXT,
    task_types TEXT,
    license TEXT,
    url TEXT,
    description TEXT,
    downloads INTEGER CHECK (downloads IS NULL OR downloads >= 0),
    likes INTEGER CHECK (likes IS NULL OR likes >= 0),
    limitations TEXT
);

CREATE TABLE IF NOT EXISTS model_channels (
    model_id INTEGER NOT NULL REFERENCES models (id),
    channel_id INTEGER NOT NULL REFERENCES channels (id),
    PRIMARY KEY (model_id, channel_id)
);

CREATE TABLE IF NOT EXISTS model_parents (
    model_id INTEGER NOT NULL REFERENCES models (id),
    parent_model_id INTEGER NOT NULL REFERENCES models (id),
    PRIMARY KEY (model_id, parent_model_id)
);

CREATE UNIQUE INDEX IF NOT EXISTS models_by_identity ON models (IFNULL(publisher_id, 0), name COLLATE NOCASE);
CREATE INDEX IF NOT EXISTS models_by_publisher ON models (publisher_id);
CREATE INDEX IF NOT EXISTS model_channels_by_channel ON model_channels (channel_id);
CREATE INDEX IF NOT EXISTS model_parents_by_parent ON model_parents (parent_model_id);

COMMIT;
