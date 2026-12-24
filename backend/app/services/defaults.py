"""Starting criteria. Every threshold is an illustrative placeholder.

None of these values is quoted from a regulation. Users must replace or justify
them, and the interface and reports flag them until they do.
"""
NOTE = ("Illustrative starting value, not a regulatory threshold. Replace it with a value justified by "
        "applicable regulations, literature or expert assessment.")


def classes(*rows):
    return {"method": "classes", "classes": [{"min": a, "max": b, "score": s} for a, b, s in rows]}


def _c(code, name, category, dataset_category, unit, derivation, criterion_type, direction, description,
       standardisation=None, exclusion=None, attribute=None):
    return {"code": code, "name": name, "category": category, "dataset_category": dataset_category, "unit": unit,
            "derivation": derivation, "criterion_type": criterion_type, "direction": direction, "description": description,
            "standardisation": standardisation, "exclusion": exclusion, "attribute": attribute, "justification": NOTE}


CRITERIA = [
    _c("water_distance", "Distance from water bodies", "environmental", "water", "m", "distance", "benefit", "higher_better",
       "Leachate and runoff can contaminate surface water, so sites farther away score higher.",
       classes((None, 500, 1), (500, 1000, 2), (1000, 1500, 3), (1500, 2000, 4), (2000, None, 5)), {"op": "lt", "value": 300}),
    _c("soil", "Soil characteristics", "environmental", "soil", "class", "attribute", "benefit", "custom",
       "Fine-textured, low-permeability soils slow leachate movement.",
       {"method": "categorical", "scores": {"Clay": 5, "Clay loam": 4, "Loam": 3, "Sandy loam": 2, "Sand": 1}}, None, "texture"),
    _c("groundwater", "Groundwater vulnerability", "environmental", "groundwater", "index 1-5", "raster", "cost", "lower_better",
       "Areas where groundwater is easily contaminated score lower.", {"method": "linear", "min": 1, "max": 5}),
    _c("protected", "Protected areas", "environmental", "protected", "", "presence", "constraint", "custom",
       "Forest reserves, wildlife areas and other protected land are excluded.", None, {"op": "inside"}),
    _c("flood", "Flood risk", "environmental", "flood", "", "presence", "constraint", "custom",
       "Mapped flood-prone land is excluded.", None, {"op": "inside"}),
    _c("slope", "Slope", "geographical", "elevation", "degrees", "slope", "cost", "lower_better",
       "Steep land raises construction cost, erosion and runoff. Derived from the elevation model.",
       classes((None, 5, 5), (5, 10, 4), (10, 15, 3), (15, 20, 2), (20, None, 1)), {"op": "gt", "value": 25}),
    _c("elevation", "Elevation", "geographical", "elevation", "m", "raster", "cost", "lower_better",
       "Higher ground is assumed harder to reach and more exposed. The bounds depend on the study area.",
       {"method": "linear", "min": 200, "max": 500}),
    _c("landcover", "Land use and land cover", "geographical", "landcover", "class", "categorical", "benefit", "custom",
       "Uses ESA WorldCover codes: 10 tree cover, 20 shrubland, 30 grassland, 40 cropland, 50 built-up, 60 bare, "
       "80 water, 90 wetland, 95 mangroves.",
       {"method": "categorical", "scores": {"10": 2, "20": 4, "30": 4, "40": 3, "50": 1, "60": 5, "80": 1, "90": 1, "95": 1}},
       {"op": "in", "value": ["50", "80", "90", "95"]}),
    _c("settlement_distance", "Distance from settlements", "geographical", "settlements", "m", "distance", "benefit",
       "higher_better", "Distance limits odour, noise, pests and health risk for residents.",
       classes((None, 750, 1), (750, 1000, 2), (1000, 1500, 3), (1500, 2000, 4), (2000, None, 5)), {"op": "lt", "value": 500}),
    _c("road_distance", "Distance from roads", "socioeconomic", "roads", "m", "distance", "cost", "lower_better",
       "Sites near roads cost less to build and serve.",
       classes((None, 500, 5), (500, 1000, 4), (1000, 2000, 3), (2000, 3000, 2), (3000, None, 1)), {"op": "lt", "value": 100}),
    _c("population", "Population density", "socioeconomic", "population", "people/km2", "raster", "cost", "lower_better",
       "Fewer residents nearby means fewer people exposed.",
       classes((None, 100, 5), (100, 300, 4), (300, 600, 3), (600, 1200, 2), (1200, None, 1))),
    _c("accessibility", "Accessibility", "socioeconomic", "accessibility", "minutes", "raster", "cost", "lower_better",
       "Travel time for collection vehicles.", {"method": "linear", "min": 0, "max": 30}),
]
for _k, _row in enumerate(CRITERIA):
    _row["sort_order"] = _k
