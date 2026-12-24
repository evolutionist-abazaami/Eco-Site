# Boundary sources

`GHA.geojson` is derived from geoBoundaries (gbOpen, simplified):

- Districts (ADM2, 2019): USAID Ghana HPNO and Ghana Statistical Service, CC BY 4.0.
- Region names (ADM1, 2021), joined to districts: OpenStreetMap contributors, CC BY-SA 2.0.

Runfola, D. et al. (2020) geoBoundaries: A global database of political administrative
boundaries. PLoS ONE 15(4): e0231866. https://www.geoboundaries.org

These are simplified planning boundaries, not legal boundaries.
To add a country, put a GeoJSON here with the properties `id`, `name`, `region`, `country` and `area_km2`.
