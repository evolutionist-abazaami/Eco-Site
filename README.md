# Ecosite

**Smarter Spatial Decisions for Sustainable Waste Management.**

Ecosite is a web-based GIS decision-support platform for assessing where municipal solid-waste disposal facilities could be sited in Ghana. It combines spatial datasets with the Analytic Hierarchy Process (AHP) and a weighted linear combination, and explains why each location received its score.

> Results are preliminary planning outputs. They are not regulatory approval or permission to construct a disposal facility.

## Run it on Windows (no administrator rights)

You need Python 3.12 and Node 24.

```powershell
cd backend
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements-dev.txt
copy .env.example .env                      # then edit it, see below
.venv\Scripts\python scripts\dev_db.py start   # downloads portable PostgreSQL + PostGIS (about 400 MB) on first use
.venv\Scripts\alembic upgrade head
.venv\Scripts\python -m app.seed
.venv\Scripts\python -m uvicorn app.main:app --port 8000
```

In a second terminal:

```powershell
cd frontend
npm install
npm run dev        # http://localhost:5173
```

API documentation is at http://localhost:8000/docs. To make a registered account an administrator, run `.venv\Scripts\python -m app.make_admin EMAIL` in `backend`. Stop the database with `python scripts\dev_db.py stop`.

**If Windows Smart App Control blocks PostGIS** (`could not load library ... postgis-3.dll`), set `ECOSITE_DEV_WITHOUT_POSTGIS=true` in `backend/.env` before the first migration. Geometry is then stored as GeoJSON. All GIS analysis runs in Python and is unaffected. This mode is for development only and is refused in production. Moving to PostGIS means creating a new database.

## Host it on Vercel (free)

`vercel.json` runs the website and the API container in one Vercel project. The database is Neon, which includes PostGIS. Vercel has no permanent disk, so uploaded and calculated files are stored in the database.

1. In the Vercel project, add **Neon** from the Marketplace and choose the Frankfurt region, the same as the API.
2. Prepare the database, from `backend`, with Neon's direct (not pooled) connection string and a new random password:
   `OWNER_DATABASE_URL=... APP_PASSWORD=... python scripts/setup_hosted_db.py`
3. Set these environment variables in Vercel, then deploy:

| Variable | Value |
|---|---|
| `PORT` | `8000` |
| `ECOSITE_ENVIRONMENT` | `production` |
| `ECOSITE_DATABASE_URL` | `postgresql+pg8000://ecosite_app:APP_PASSWORD@HOST/DATABASE` |
| `ECOSITE_DATABASE_SSL`, `ECOSITE_INLINE_JOBS` | `true` |
| `ECOSITE_STORAGE` | `database` |
| `ECOSITE_STORAGE_DIR` | `/tmp/storage` |
| `ECOSITE_ROOT_PATH` | `/api` |
| `ECOSITE_SECRET_KEY` | A random value of at least 32 characters |
| `ECOSITE_FRONTEND_URL` | The site's address |
| `ECOSITE_MAX_UPLOAD_MB`, `ECOSITE_USER_QUOTA_MB` | `25`, `100` |

Limits of the free plans: 1 GB of database storage and 5 GB of database traffic a month, 5 minutes for one analysis, and a slower first visit after a quiet period. Vercel's free plan is for non-commercial use.

## Deploy it on your own server

You need a Linux server with Docker, at least 4 GB of memory, and a domain name that points to it. Open ports 80 and 443.

```bash
curl -fsSLO https://raw.githubusercontent.com/evolutionist-abazaami/Eco-Site/main/deploy/setup-server.sh
sudo sh setup-server.sh ecosite.example.org     # your own domain
```

This installs Docker if needed, puts Ecosite in `/opt/ecosite`, creates random passwords in `.env` and starts everything. Add your email settings to `.env`, then run `docker compose up -d`. To do it by hand instead, copy `.env.example` to `.env`, fill it in and run `docker compose up --build -d`.

With `SITE_ADDRESS` set to your domain, Caddy gets and renews the HTTPS certificate. To try it on your own computer, leave `SITE_ADDRESS=:80` and open http://localhost.

**Administrator.** Register your account in the app, then run this on the server. Registering never grants the role.

```bash
docker compose exec api python -m app.make_admin you@example.org
```

**Update:** `git pull && docker compose up --build -d`. Migrations run first.

**Back up** both the database and the uploaded files, and copy them off the server:

```bash
docker compose exec -T db pg_dump -U postgres -Fc ecosite > ecosite.dump
docker compose exec -T api tar -cz -C /storage . > storage.tar.gz
```

**Restore** into an empty database (this replaces the current one):

```bash
docker compose stop api worker
docker compose exec -T db psql -U postgres -c "DROP DATABASE ecosite WITH (FORCE)" -c "CREATE DATABASE ecosite"
docker compose exec -T db pg_restore -U postgres -d ecosite < ecosite.dump
docker compose run --rm -T --no-deps api tar -xz -C /storage < storage.tar.gz
docker compose up -d
```

**Before real use:** check the data in the field and get judgments from your own experts, configure email so people can reset passwords, and check that your expected traffic is within the [OpenStreetMap tile policy](https://operations.osmfoundation.org/policies/tiles/). Analyses can be scaled with `docker compose up -d --scale worker=2`.

## Configuration

| Variable | Purpose |
|---|---|
| `ECOSITE_SECRET_KEY` | Signs access tokens. Required in production, at least 32 characters |
| `SITE_ADDRESS`, `PUBLIC_URL` | Docker only. The domain to serve, and the address used in emailed links |
| `ECOSITE_SMTP_*` | Sends password-reset email. In development, links go to the API log instead |
| `VITE_SATELLITE_TILES` | Optional satellite basemap from a provider you hold a licence for |

`.env.example` is for Docker. `backend/.env.example` and `frontend/.env.example` are for development.

## Method

1. The study area is projected to its UTM zone and covered with a square grid, padded so nearby features outside the boundary count.
2. Each dataset is reprojected and aligned to the grid. Distances are Euclidean. Slope uses Horn's method.
3. Each criterion becomes a score from 1 to 5 by threshold classes, a linear scale or per-category scores. Rules that contradict the criterion's direction are refused.
4. AHP weights are the principal eigenvector of the pairwise matrix (or its geometric-mean approximation). `CI = (λmax − n)/(n − 1)`, `CR = CI/RI`, with Saaty's (1980) random index. A CR of 0.10 or more must be accepted explicitly.
5. `S = Σ(wᵢ × xᵢ)`. Exclusion rules then override the score. A cell with a missing value becomes NoData, never zero.
6. Candidate areas are connected regions above a minimum size, ranked by mean score.
7. Sensitivity runs recalculate from the stored scores and never change the original analysis.

Every analysis stores its complete configuration, dataset checksums and output checksums.

**Default thresholds.** Seven of the thirteen default criteria (water, slope, settlements, roads, protected areas, flood and airports) take their thresholds from the Ga South study or the World Bank guidance [listed below](#real-data). Soil, groundwater and land cover are illustrative, and elevation, population and accessibility start switched off because other criteria already cover them. The interface and reports flag every illustrative threshold until you record a source.

`python -m app.seed` can be run again after an update. It refreshes default criteria that still carry the original placeholder note and leaves the ones you have edited. Existing workspaces never change.

## Structure

```
backend/app/engine/     AHP and raster analysis. No web or database code
backend/app/services/   Dataset validation, job runner, rendering, PDF, demonstration data
backend/app/routers/    REST API
backend/migrations/     Schema and row-level security
frontend/src/           React application. Displays results; never calculates them
```

Analyses are queued in PostgreSQL (`FOR UPDATE SKIP LOCKED`) and run by a worker thread or by separate `python -m app.worker` processes, so Redis and Celery are not needed. The API connects as `ecosite_app`, which does not own the tables, so row-level security applies to every query.

## Tests

```powershell
cd backend;  .venv\Scripts\python -m pytest       # needs the database running
cd frontend; npm test; npm run lint; npm run build
cd frontend; npm run test:e2e                      # needs both servers; uses Microsoft Edge
```

On Windows, open the folder with a capital drive letter (`C:\`), or Vitest cannot find its tests.

## Demonstration data

**Create demonstration** builds a workspace for Ejisu Municipal. The boundary is real; all of its datasets are synthetic and labelled so on screen, in exports and in reports. Replace them on the Datasets and Criteria pages.

## Real data

```powershell
.venv\Scripts\python -m app.open_data you@example.org "Ejisu Municipal"
.venv\Scripts\python -m app.open_data you@example.org "Sunyani Municipal"     # any Ghana district; the account must exist
```

On a server, use `docker compose exec api python -m app.open_data ...`. It downloads about 130 MB, takes three to five minutes and creates a workspace ready for analysis:

| Used for | Source | Licence |
|---|---|---|
| Rivers, roads, railways, airports, protected areas, small settlements | OpenStreetMap, [Geofabrik](https://download.geofabrik.de/africa/ghana.html) extract | ODbL 1.0 |
| Streams that OpenStreetMap misses | Modelled from Copernicus DEM GLO-30 where 10 km² or more drains through a point | Free with attribution |
| Flood-prone land | [JRC river flood hazard maps](https://source.coop/nlebovits/jrc-glofas), 100-year; [Global Surface Water](https://global-surface-water.appspot.com/) 1984–2021 | CC BY 4.0; free with attribution |
| Land cover, towns and villages | ESA WorldCover 2021 | CC BY 4.0 |
| Which towns are urban (5,000 people or more) | WorldPop 2020 | CC BY 4.0 |
| Slope | Copernicus DEM GLO-30 | Free with attribution |
| Soil texture (loaded, not weighted) | ISRIC SoilGrids 2.0 | CC BY 4.0 |

Rules come from two publications, and every criterion names the one it uses:

- Scoring thresholds and pairwise judgments: a peer-reviewed study of [Ga South Municipality](https://www.ncbi.nlm.nih.gov/pmc/articles/PMC6812205/) (Heliyon, 2019), which cites the Ghana Landfill Guidelines (EPA Ghana, 2002).
- Flood, protected-area, wetland and airport exclusions: World Bank [Sanitary Landfill Design and Siting Criteria](https://documents1.worldbank.org/curated/en/461871468139209227/pdf/337800rev0Landfillsitingdesign.pdf).

Limits to state in any write-up:

- The thresholds were read from the study, not from the EPA guidelines. Check them against the original document.
- The judgments were made for another municipality, and seven of the study's nine criteria are used (six where there is no railway). A [study of Sunyani](https://doi.org/10.4236/gep.2020.811005) exists, but it weights different groups of factors, so its weights cannot be used here.
- Geology and faults are **not** assessed. Open maps show each district as a single rock unit. Ask the Ghana Geological Survey Authority.
- Groundwater is **not** assessed. Ask the Water Resources Commission or CSIR for borehole and water-table data.
- The flood model covers larger rivers only and is not an official flood map. Ask NADMO about local flooding.
- OpenStreetMap maps no forest reserve in or near Sunyani Municipal. That does not prove there is none. Ask the Forestry Commission.
- Land 3 to 8 km from a jet airport is not excluded, but the World Bank guidance asks for written permission from the aviation authority.
- Modelled streams are approximate, and the elevation model includes trees and buildings, which adds noise to slope.

Boundary sources are listed in `backend/data/boundaries/SOURCES.md`.
