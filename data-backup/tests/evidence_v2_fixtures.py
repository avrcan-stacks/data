"""Portable synthetic schema for independent PostgreSQL evidence comparisons."""

ARRAY_SOURCE = "label::text = ANY(ARRAY['fixture'::varchar, NULL::varchar]::text[])"
ARRAY_RESTORED = "label::text = ANY(ARRAY[('fixture'::varchar)::text, (NULL::varchar)::text])"

DDL = f"""
CREATE SCHEMA v2_fixture;
CREATE TYPE v2_fixture.state AS ENUM ('ready','closed');
CREATE DOMAIN v2_fixture.code AS text CHECK (VALUE <> '');
CREATE FUNCTION v2_fixture.same_value(text,text) RETURNS boolean
  LANGUAGE sql IMMUTABLE STRICT AS $$ SELECT $1 = $2 $$;
CREATE OPERATOR v2_fixture.=== (
  FUNCTION=v2_fixture.same_value, LEFTARG=text, RIGHTARG=text
);
CREATE TABLE v2_fixture.items (
  id integer PRIMARY KEY, label varchar(16), state v2_fixture.state,
  code v2_fixture.code, note text, happened timestamptz,
  CONSTRAINT array_check CHECK ({ARRAY_SOURCE}),
  CONSTRAINT enum_check CHECK (state = 'ready'::v2_fixture.state),
  CONSTRAINT operator_check CHECK (note OPERATOR(v2_fixture.===) label::text),
  CONSTRAINT io_check CHECK (id::text <> ''),
  CONSTRAINT empty_check CHECK (label::text <> ALL(ARRAY[]::text[]))
);
CREATE TABLE v2_fixture.child(id integer REFERENCES v2_fixture.items(id) DEFERRABLE INITIALLY DEFERRED);
CREATE INDEX partial ON v2_fixture.items (label text_pattern_ops DESC NULLS LAST) INCLUDE (state)
  WITH (fillfactor=75) WHERE {ARRAY_SOURCE};
CREATE INDEX expressions ON v2_fixture.items (lower(label) COLLATE "C");
CREATE UNIQUE INDEX nulls_equal ON v2_fixture.items (code) NULLS NOT DISTINCT;
CREATE FUNCTION v2_fixture.write_note() RETURNS trigger LANGUAGE plpgsql
  AS $$ BEGIN NEW.note := NEW.label; RETURN NEW; END $$;
CREATE TRIGGER change_note BEFORE UPDATE OF label ON v2_fixture.items FOR EACH ROW
  WHEN (OLD.label IS DISTINCT FROM NEW.label OR OLD.happened IS DISTINCT FROM NEW.happened)
  EXECUTE FUNCTION v2_fixture.write_note();
INSERT INTO v2_fixture.items (id,label,state,code,note) VALUES
  (1,'fixture','ready','value','fixture'),(2,NULL,'ready','other',NULL);
INSERT INTO v2_fixture.child VALUES (1);
"""

PARTITIONS = """
CREATE TABLE v2_fixture.parts(id int, tag text CHECK (tag IS NOT NULL)) PARTITION BY RANGE (id);
CREATE TABLE v2_fixture.parts_low PARTITION OF v2_fixture.parts FOR VALUES FROM (0) TO (100);
CREATE INDEX parts_index ON v2_fixture.parts (tag) WHERE tag IS NOT NULL;
"""
