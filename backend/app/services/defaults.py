"""Starting criteria.

Rules marked "literature" quote the publication named in their justification. The others are
illustrative placeholders that users must replace or justify; the interface and reports flag them.
"""
import math

NOTE = ("Illustrative starting value, not a regulatory threshold. Replace it with a value justified by "
        "applicable regulations, literature or expert assessment.")
SOURCE = ("Ga South Municipality study, Heliyon 5(10), 2019 (PMC6812205), Table 1, which cites the Ghana Landfill Guidelines "
          "(EPA Ghana, 2002). Read from the paper, not from the guidelines, so check it against the original.")
WORLD_BANK = ("World Bank, Sanitary Landfill Design and Siting Criteria (S. Cointreau, 1996, updated 2004). "
              "International guidance, not Ghanaian law. ")


def classes(*rows):
    return {"method": "classes", "classes": [{"min": a, "max": b, "score": s} for a, b, s in rows]}


def percent(p: float) -> float:
    """Slope in percent to degrees."""
    return round(math.degrees(math.atan(p / 100)), 3)


# The paper scores 1, 2, 3 (unsuitable, suitable, most suitable). Here that is 1, 3, 5.
SCALE = " Its three classes, unsuitable, suitable and most suitable, are scored 1, 3 and 5."


def _c(code, name, category, dataset_category, unit, derivation, criterion_type, direction, description,
       standardisation=None, exclusion=None, attribute=None, justification=None, active=True):
    return {"code": code, "name": name, "category": category, "dataset_category": dataset_category, "unit": unit,
            "derivation": derivation, "criterion_type": criterion_type, "direction": direction, "description": description,
            "standardisation": standardisation, "exclusion": exclusion, "attribute": attribute, "justification": justification or NOTE,
            "justification_status": "literature" if justification else "illustrative", "is_active": active}


OVERLAP = " It is off to begin with because it repeats another criterion, which would count the same concern twice."
CRITERIA = [
    _c("water_distance", "Distance from water bodies", "environmental", "water", "m", "distance", "benefit", "higher_better",
       "Leachate and runoff can contaminate surface water, so sites farther away score higher.",
       classes((None, 300, 1), (300, 1000, 3), (1000, None, 5)), {"op": "lt", "value": 300},
       justification=SOURCE + SCALE + " Land within 300 m is excluded."),
    _c("soil", "Soil characteristics", "environmental", "soil", "class", "attribute", "benefit", "custom",
       "Fine-textured, low-permeability soils slow leachate movement.",
       {"method": "categorical", "scores": {"Clay": 5, "Clay loam": 4, "Loam": 3, "Sandy loam": 2, "Sand": 1}}, None, "texture"),
    _c("groundwater", "Groundwater vulnerability", "environmental", "groundwater", "index 1-5", "raster", "cost", "lower_better",
       "Areas where groundwater is easily contaminated score lower.", {"method": "linear", "min": 1, "max": 5}),
    _c("protected", "Distance from protected areas", "environmental", "protected", "m", "distance", "constraint", "custom",
       "Forest reserves, wildlife areas and other protected land are excluded, with a margin around them.", None, {"op": "lt", "value": 500},
       justification=WORLD_BANK + "No significant protected forest within 500 m."),
    _c("flood", "Flood risk", "environmental", "flood", "", "presence", "constraint", "custom",
       "Mapped flood-prone land is excluded.", None, {"op": "inside"},
       justification=WORLD_BANK + "No siting in a 10-year floodplain, and only with special design in a 100-year one. "
                                  "All mapped flood-prone land is excluded here, which is the stricter reading."),
    _c("slope", "Slope", "geographical", "elevation", "degrees", "slope", "cost", "custom",
       "Steep land raises construction cost, erosion and runoff. Very flat land drains poorly. Derived from the elevation model.",
       classes((None, percent(2), 1), (percent(2), percent(10), 5), (percent(10), percent(15), 3), (percent(15), None, 1)),
       {"op": "gt", "value": percent(15)},
       justification=SOURCE + SCALE + " Limits of 2%, 10% and 15% are converted to degrees. Land above 15% is excluded. "
                                      "Flat land below 2% scores 1 but is not excluded, because drainage can be engineered."),
    _c("elevation", "Elevation", "geographical", "elevation", "m", "raster", "cost", "lower_better",
       "Higher ground is assumed harder to reach and more exposed. It is off to begin with: slope covers terrain, and no cited "
       "threshold supports elevation.", {"method": "linear", "min": 200, "max": 500}, active=False),
    _c("landcover", "Land use and land cover", "geographical", "landcover", "class", "categorical", "benefit", "custom",
       "Uses ESA WorldCover codes: 10 tree cover, 20 shrubland, 30 grassland, 40 cropland, 50 built-up, 60 bare, "
       "80 water, 90 wetland, 95 mangroves.",
       {"method": "categorical", "scores": {"10": 2, "20": 4, "30": 4, "40": 3, "50": 1, "60": 5, "80": 1, "90": 1, "95": 1}},
       {"op": "in", "value": ["50", "80", "90", "95"]}),
    _c("settlement_distance", "Distance from settlements", "geographical", "settlements", "m", "distance", "benefit",
       "higher_better", "Distance limits odour, noise, pests and health risk for residents.",
       classes((None, 1000, 1), (1000, 2000, 3), (2000, None, 5)), {"op": "lt", "value": 1000},
       justification=SOURCE + SCALE + " The villages and hamlets row is used. Its unsuitable band, within 1,000 m, is excluded."),
    _c("road_distance", "Distance from roads", "socioeconomic", "roads", "m", "distance", "cost", "custom",
       "Close enough to serve, but not beside the road.",
       classes((None, 100, 1), (100, 1000, 5), (1000, None, 3)), {"op": "lt", "value": 100},
       justification=SOURCE + SCALE + " The feeder roads row is used. Land within 100 m is excluded."),
    _c("population", "Population density", "socioeconomic", "population", "people/km2", "raster", "cost", "lower_better",
       "Fewer residents nearby means fewer people exposed." + OVERLAP.replace("another criterion", "distance from settlements"),
       classes((None, 100, 5), (100, 300, 4), (300, 600, 3), (600, 1200, 2), (1200, None, 1)), active=False),
    _c("accessibility", "Accessibility", "socioeconomic", "accessibility", "minutes", "raster", "cost", "lower_better",
       "Travel time for collection vehicles." + OVERLAP.replace("another criterion", "distance from roads"),
       {"method": "linear", "min": 0, "max": 30}, active=False),
    _c("airport_distance", "Distance from airports", "socioeconomic", "airport", "m", "distance", "constraint", "custom",
       "Landfills attract birds, which endanger aircraft. Between 3 and 8 km, written permission from the aviation authority is also needed.",
       None, {"op": "lt", "value": 3000},
       justification=WORLD_BANK + "No siting within 3 km of a jet airport (1.6 km for piston aircraft). Between 3 and 8 km the aviation "
                                  "authority must agree in writing. Confirm with the Ghana Civil Aviation Authority."),
]
for _k, _row in enumerate(CRITERIA):
    _row["sort_order"] = _k
