CREATE EXTENSION IF NOT EXISTS postgis;

CREATE TABLE profiles (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  email text NOT NULL UNIQUE CHECK (email = lower(email)),
  full_name text NOT NULL,
  organisation text NOT NULL DEFAULT '',
  password_hash text NOT NULL,
  role text NOT NULL DEFAULT 'analyst' CHECK (role IN ('admin','analyst','viewer')),
  is_active boolean NOT NULL DEFAULT true,
  token_version int NOT NULL DEFAULT 0,
  created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE password_resets (
  token_hash text PRIMARY KEY,
  profile_id uuid NOT NULL REFERENCES profiles ON DELETE CASCADE,
  expires_at timestamptz NOT NULL,
  used_at timestamptz
);
CREATE TABLE app_settings (key text PRIMARY KEY, value jsonb NOT NULL, updated_at timestamptz NOT NULL DEFAULT now());

CREATE TABLE workspaces (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  owner_id uuid NOT NULL REFERENCES profiles,
  name text NOT NULL CHECK (length(name) BETWEEN 1 AND 200),
  description text NOT NULL DEFAULT '',
  country text NOT NULL DEFAULT 'Ghana',
  region text NOT NULL DEFAULT '',
  municipality text NOT NULL DEFAULT '',
  study_area geometry(MultiPolygon,4326),
  study_area_source text NOT NULL DEFAULT '',
  is_published boolean NOT NULL DEFAULT false,
  is_demo boolean NOT NULL DEFAULT false,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX ON workspaces (owner_id);
CREATE INDEX ON workspaces USING gist (study_area);
CREATE TABLE workspace_members (
  workspace_id uuid REFERENCES workspaces ON DELETE CASCADE,
  profile_id uuid REFERENCES profiles ON DELETE CASCADE,
  can_edit boolean NOT NULL DEFAULT false,
  PRIMARY KEY (workspace_id, profile_id)
);
CREATE INDEX ON workspace_members (profile_id);

CREATE TABLE datasets (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  workspace_id uuid NOT NULL REFERENCES workspaces ON DELETE CASCADE,
  uploaded_by uuid REFERENCES profiles,
  name text NOT NULL,
  category text NOT NULL,
  kind text CHECK (kind IN ('vector','raster')),
  file_format text NOT NULL,
  original_filename text NOT NULL,
  storage_key text NOT NULL,
  processed_key text,
  size_bytes bigint NOT NULL,
  sha256 text NOT NULL,
  status text NOT NULL DEFAULT 'uploaded' CHECK (status IN ('uploaded','processing','ready','invalid')),
  crs text,
  assigned_crs text,
  extent geometry(Polygon,4326),
  geometry_type text,
  feature_count int,
  meta jsonb NOT NULL DEFAULT '{}',
  issues jsonb NOT NULL DEFAULT '[]',
  data_source text NOT NULL DEFAULT '',
  licence text NOT NULL DEFAULT '',
  acquisition_date date,
  is_synthetic boolean NOT NULL DEFAULT false,
  created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX ON datasets (workspace_id, category);
CREATE INDEX ON datasets USING gist (extent);

CREATE TABLE criteria (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  code text NOT NULL UNIQUE,
  name text NOT NULL,
  description text NOT NULL DEFAULT '',
  category text NOT NULL CHECK (category IN ('environmental','geographical','socioeconomic')),
  dataset_category text NOT NULL,
  unit text NOT NULL DEFAULT '',
  derivation text NOT NULL CHECK (derivation IN ('distance','slope','raster','categorical','attribute','presence')),
  attribute text,
  criterion_type text NOT NULL CHECK (criterion_type IN ('benefit','cost','constraint')),
  direction text NOT NULL CHECK (direction IN ('higher_better','lower_better','custom')),
  standardisation jsonb,
  exclusion jsonb,
  justification text NOT NULL DEFAULT '',
  justification_status text NOT NULL DEFAULT 'illustrative'
    CHECK (justification_status IN ('illustrative','regulation','literature','expert')),
  sort_order int NOT NULL DEFAULT 0,
  is_active boolean NOT NULL DEFAULT true
);
CREATE TABLE workspace_criteria (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  workspace_id uuid NOT NULL REFERENCES workspaces ON DELETE CASCADE,
  criterion_id uuid REFERENCES criteria ON DELETE SET NULL,
  dataset_id uuid REFERENCES datasets ON DELETE SET NULL,
  weight double precision CHECK (weight BETWEEN 0 AND 1),
  code text NOT NULL,
  name text NOT NULL,
  description text NOT NULL DEFAULT '',
  category text NOT NULL CHECK (category IN ('environmental','geographical','socioeconomic')),
  dataset_category text NOT NULL,
  unit text NOT NULL DEFAULT '',
  derivation text NOT NULL CHECK (derivation IN ('distance','slope','raster','categorical','attribute','presence')),
  attribute text,
  criterion_type text NOT NULL CHECK (criterion_type IN ('benefit','cost','constraint')),
  direction text NOT NULL CHECK (direction IN ('higher_better','lower_better','custom')),
  standardisation jsonb,
  exclusion jsonb,
  justification text NOT NULL DEFAULT '',
  justification_status text NOT NULL DEFAULT 'illustrative'
    CHECK (justification_status IN ('illustrative','regulation','literature','expert')),
  sort_order int NOT NULL DEFAULT 0,
  is_active boolean NOT NULL DEFAULT true,
  UNIQUE (workspace_id, code)
);

CREATE TABLE ahp_configurations (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  workspace_id uuid NOT NULL REFERENCES workspaces ON DELETE CASCADE,
  created_by uuid REFERENCES profiles,
  name text NOT NULL,
  criteria_codes jsonb NOT NULL,
  matrix jsonb NOT NULL,
  method text NOT NULL,
  results jsonb NOT NULL,
  expert_source text NOT NULL DEFAULT '',
  notes text NOT NULL DEFAULT '',
  created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX ON ahp_configurations (workspace_id);

CREATE TABLE analyses (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  workspace_id uuid NOT NULL REFERENCES workspaces ON DELETE CASCADE,
  created_by uuid NOT NULL REFERENCES profiles,
  name text NOT NULL,
  objective text NOT NULL DEFAULT '',
  status text NOT NULL DEFAULT 'draft'
    CHECK (status IN ('draft','pending','preparing','processing','completed','failed')),
  progress int NOT NULL DEFAULT 0 CHECK (progress BETWEEN 0 AND 100),
  stage text NOT NULL DEFAULT '',
  configuration jsonb NOT NULL,
  results jsonb,
  error text,
  uses_synthetic boolean NOT NULL DEFAULT false,
  created_at timestamptz NOT NULL DEFAULT now(),
  queued_at timestamptz,
  heartbeat_at timestamptz,
  completed_at timestamptz
);
CREATE INDEX ON analyses (workspace_id, created_at DESC);
CREATE INDEX ON analyses (queued_at) WHERE status = 'pending';

CREATE TABLE candidate_locations (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  analysis_id uuid NOT NULL REFERENCES analyses ON DELETE CASCADE,
  label text NOT NULL,
  rank int NOT NULL,
  geom geometry(MultiPolygon,4326) NOT NULL,
  area_ha double precision NOT NULL,
  mean_score double precision NOT NULL,
  suitability_class text NOT NULL,
  properties jsonb NOT NULL DEFAULT '{}',
  UNIQUE (analysis_id, label)
);
CREATE INDEX ON candidate_locations USING gist (geom);

CREATE TABLE sensitivity_runs (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  analysis_id uuid NOT NULL REFERENCES analyses ON DELETE CASCADE,
  created_by uuid REFERENCES profiles,
  kind text NOT NULL CHECK (kind IN ('scenario','one_at_a_time')),
  name text NOT NULL,
  parameters jsonb NOT NULL,
  results jsonb NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX ON sensitivity_runs (analysis_id);

CREATE TABLE reports (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  analysis_id uuid NOT NULL REFERENCES analyses ON DELETE CASCADE,
  created_by uuid REFERENCES profiles,
  title text NOT NULL,
  storage_key text NOT NULL,
  size_bytes bigint NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX ON reports (analysis_id);

CREATE TABLE audit_logs (
  id bigserial PRIMARY KEY,
  actor_id uuid,
  action text NOT NULL,
  entity_type text NOT NULL,
  entity_id text,
  detail jsonb NOT NULL DEFAULT '{}',
  created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX ON audit_logs (created_at DESC);

-- Row-level security ---------------------------------------------------------
-- The API sets app.user_id for each transaction. Helper functions run as the
-- owner so that policies do not recurse into each other.
CREATE FUNCTION app_uid() RETURNS uuid LANGUAGE sql STABLE AS
$$ SELECT nullif(current_setting('app.user_id', true), '')::uuid $$;

CREATE FUNCTION app_role() RETURNS text LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public, pg_temp AS
$$ SELECT role FROM profiles WHERE id = app_uid() AND is_active $$;

CREATE FUNCTION member_of(ws uuid, needs_edit boolean) RETURNS boolean
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public, pg_temp AS
$$ SELECT EXISTS (SELECT 1 FROM workspace_members m
     WHERE m.workspace_id = ws AND m.profile_id = app_uid() AND (m.can_edit OR NOT needs_edit)) $$;

CREATE FUNCTION can_read_workspace(ws uuid) RETURNS boolean
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public, pg_temp AS
$$ SELECT app_role() IS NOT NULL AND EXISTS (SELECT 1 FROM workspaces w WHERE w.id = ws
     AND (w.owner_id = app_uid() OR w.is_published OR app_role() = 'admin' OR member_of(ws, false))) $$;

CREATE FUNCTION can_edit_workspace(ws uuid) RETURNS boolean
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public, pg_temp AS
$$ SELECT EXISTS (SELECT 1 FROM workspaces w WHERE w.id = ws AND (app_role() = 'admin'
     OR (app_role() = 'analyst' AND (w.owner_id = app_uid() OR member_of(ws, true))))) $$;

CREATE FUNCTION owns_workspace(ws uuid) RETURNS boolean
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public, pg_temp AS
$$ SELECT EXISTS (SELECT 1 FROM workspaces w WHERE w.id = ws
     AND (app_role() = 'admin' OR (app_role() = 'analyst' AND w.owner_id = app_uid()))) $$;

CREATE FUNCTION can_edit_analysis(a uuid) RETURNS boolean
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public, pg_temp AS
$$ SELECT can_edit_workspace((SELECT workspace_id FROM analyses WHERE id = a)) $$;

-- Queue: hands one pending analysis to a worker, and fails abandoned ones.
CREATE FUNCTION claim_analysis() RETURNS TABLE (analysis_id uuid, user_id uuid)
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp AS $$
BEGIN
  UPDATE analyses SET status = 'failed', error = 'The worker stopped before the analysis finished. Run it again.'
   WHERE status IN ('preparing','processing') AND heartbeat_at < now() - interval '10 minutes';
  RETURN QUERY UPDATE analyses a SET status = 'preparing', heartbeat_at = now(), progress = 1, stage = 'Preparing datasets'
   WHERE a.id = (SELECT q.id FROM analyses q WHERE q.status = 'pending'
                 ORDER BY q.queued_at LIMIT 1 FOR UPDATE SKIP LOCKED)
  RETURNING a.id, a.created_by;
END $$;

ALTER TABLE workspaces ENABLE ROW LEVEL SECURITY;
CREATE POLICY r ON workspaces FOR SELECT USING (app_role() IS NOT NULL AND
  (owner_id = app_uid() OR is_published OR app_role() = 'admin' OR member_of(id, false)));
CREATE POLICY i ON workspaces FOR INSERT WITH CHECK (owner_id = app_uid() AND app_role() IN ('admin','analyst'));
CREATE POLICY u ON workspaces FOR UPDATE USING (can_edit_workspace(id)) WITH CHECK (can_edit_workspace(id));
CREATE POLICY d ON workspaces FOR DELETE USING (owns_workspace(id));

ALTER TABLE workspace_members ENABLE ROW LEVEL SECURITY;
CREATE POLICY r ON workspace_members FOR SELECT USING (profile_id = app_uid() OR can_edit_workspace(workspace_id));
CREATE POLICY w ON workspace_members FOR ALL USING (owns_workspace(workspace_id)) WITH CHECK (owns_workspace(workspace_id));

DO $$ DECLARE t text; BEGIN
  FOREACH t IN ARRAY ARRAY['datasets','workspace_criteria','ahp_configurations','analyses'] LOOP
    EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', t);
    EXECUTE format('CREATE POLICY r ON %I FOR SELECT USING (can_read_workspace(workspace_id))', t);
    EXECUTE format('CREATE POLICY w ON %I FOR ALL USING (can_edit_workspace(workspace_id)) WITH CHECK (can_edit_workspace(workspace_id))', t);
  END LOOP;
  FOREACH t IN ARRAY ARRAY['candidate_locations','sensitivity_runs','reports'] LOOP
    EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', t);
    EXECUTE format('CREATE POLICY r ON %I FOR SELECT USING (EXISTS (SELECT 1 FROM analyses a WHERE a.id = analysis_id))', t);
    EXECUTE format('CREATE POLICY w ON %I FOR ALL USING (can_edit_analysis(analysis_id)) WITH CHECK (can_edit_analysis(analysis_id))', t);
  END LOOP;
END $$;

ALTER TABLE criteria ENABLE ROW LEVEL SECURITY;
CREATE POLICY r ON criteria FOR SELECT USING (true);
CREATE POLICY w ON criteria FOR ALL USING (app_role() = 'admin') WITH CHECK (app_role() = 'admin');
ALTER TABLE app_settings ENABLE ROW LEVEL SECURITY;
CREATE POLICY r ON app_settings FOR SELECT USING (true);
CREATE POLICY w ON app_settings FOR ALL USING (app_role() = 'admin') WITH CHECK (app_role() = 'admin');
ALTER TABLE audit_logs ENABLE ROW LEVEL SECURITY;
CREATE POLICY r ON audit_logs FOR SELECT USING (app_role() = 'admin');
CREATE POLICY i ON audit_logs FOR INSERT WITH CHECK (actor_id IS NOT DISTINCT FROM app_uid());

-- profiles and password_resets have no row policies: sign-in must look accounts
-- up before a user is known. The API never exposes them except to admins.
GRANT USAGE ON SCHEMA public TO ecosite_app;
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO ecosite_app;
REVOKE UPDATE, DELETE ON audit_logs FROM ecosite_app;
REVOKE INSERT, UPDATE, DELETE ON spatial_ref_sys FROM ecosite_app;
GRANT USAGE ON ALL SEQUENCES IN SCHEMA public TO ecosite_app;
