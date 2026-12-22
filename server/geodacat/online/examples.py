"""Services that the dialog offers for trying. All cover the whole world, need no login, and may
be used by everybody. Tried on 22 December 2026; the terms stand where `terms_url` leads."""

EXAMPLES: tuple[dict[str, str], ...] = (
    {
        "name": "ESA WorldCover", "kind": "wmts", "subject": "Land cover",
        "address": "https://mapproxy.terrascope.be/mapproxy/wmts/1.0.0/WMTSCapabilities.xml",
        "about": "Land cover in 10 m for 2020 and 2021, and Sentinel-2 pictures of both years.",
        "terms": "CC BY 4.0", "terms_url": "https://esa-worldcover.org/en/data-access",
    },
    {
        "name": "NASA GIBS", "kind": "wmts", "subject": "Satellite pictures",
        "address": "https://gibs.earthdata.nasa.gov/wmts/epsg3857/best/1.0.0/WMTSCapabilities.xml",
        "about": "More than a thousand layers from satellites, many of them new every day.",
        "terms": "Free, with credit",
        "terms_url": "https://science.data.nasa.gov/about/license",
    },
    {
        "name": "GEBCO", "kind": "wms", "subject": "Oceans",
        "address": "https://wms.gebco.net/mapserv",
        "about": "Depths of the oceans and heights of the land. Not for navigation.",
        "terms": "Public domain",
        "terms_url": "https://www.gebco.net/data-products/gridded-bathymetry-data",
    },
    {
        "name": "SoilGrids, pH", "kind": "wms", "subject": "Soil",
        "address": "https://maps.isric.org/mapserv?map=/map/phh2o.map",
        "about": "Acidity of the soil in 250 m, in several depths.",
        "terms": "CC BY 4.0",
        "terms_url": "https://docs.isric.org/globaldata/soilgrids/SoilGrids_faqs_02.html",
    },
    {
        "name": "OpenStreetMap by terrestris", "kind": "wms", "subject": "Streets",
        "address": "https://ows.terrestris.de/osm/service",
        "about": "Street map of the world, in several looks.",
        "terms": "Free, with credit to OpenStreetMap contributors",
        "terms_url": "https://terrestris.de/en/openstreetmap-wms-usage-map/",
    },
    {
        "name": "Marine Regions", "kind": "wfs", "subject": "Oceans",
        "address": "https://geo.vliz.be/geoserver/MarineRegions/wfs",
        "about": "Boundaries at sea, such as exclusive economic zones, as shapes with a table.",
        "terms": "CC BY 4.0", "terms_url": "https://www.marineregions.org/disclaimer.php",
    },
    {
        "name": "Wildfires (GWIS)", "kind": "wms", "subject": "Hazards",
        "address": "https://maps.effis.emergency.copernicus.eu/gwis",
        "about": "Danger of fire and burnt areas, from the Copernicus programme.",
        "terms": "CC BY 4.0",
        "terms_url": "https://gwis.jrc.ec.europa.eu/about-gwis/data-license",
    },
    {
        "name": "Earth Search", "kind": "stac", "subject": "Satellite scenes",
        "address": "https://earth-search.aws.element84.com/v1",
        "about": "Outlines and dates of Sentinel and Landsat scenes, and of the Copernicus DEM.",
        "terms": "Free; the terms of the data stand with each collection",
        "terms_url": "https://element84.com/earth-search/",
    },
    {
        "name": "Copernicus Data Space", "kind": "stac", "subject": "Satellite scenes",
        "address": "https://stac.dataspace.copernicus.eu/v1/",
        "about": "Scenes of all Sentinel missions, with date and clouds.",
        "terms": "The terms stand with each collection",
        "terms_url": "https://dataspace.copernicus.eu/terms-and-conditions",
    },
)  # fmt: skip
