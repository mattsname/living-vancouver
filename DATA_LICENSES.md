# Data licenses and attribution

The MIT license covers the code in this repository. It does not cover data. Every source keeps its own terms; the full record for each
is in `registry/*.json` and summarized in [DATA_SOURCES.md](DATA_SOURCES.md).

## The baked city

The downloadable city tiles combine several datasets. Because they include OpenStreetMap and Overture data, **the tile package is
offered under the [Open Database License 1.0](https://opendatacommons.org/licenses/odbl/1-0/)**. Keep this attribution with it:

- © [OpenStreetMap contributors](https://www.openstreetmap.org/copyright) (ODbL): streets, rail, land use, inland water, places
- [Overture Maps Foundation](https://overturemaps.org/) (ODbL): building footprints outside Boston, coastline
- City of Boston Planning Department (PDDL): 3D building and bridge models, neighborhood boundaries, street lights
- City of Cambridge GIS: building heights
- USGS 3D Elevation Program (public domain): terrain, building heights and tree positions from LiDAR
- Terrain Tiles (Mapzen, AWS Open Data): terrain in the outer suburbs
- MBTA and MassDOT: route shapes, used under the MassDOT developers license

## Live feeds with conditions

| Source | Condition |
|---|---|
| adsb.fi (aircraft) | Personal, non-commercial use, with citation and link. `AIRCRAFT_PROVIDER=adsb.lol` switches to ODbL data. |
| Open-Meteo (weather model) | CC BY 4.0, free tier is non-commercial |
| MBTA | MassDOT developers license; no use of MBTA marks or implied endorsement |
| Open Waters AIS (ships) | Free for personal use; commercial use by arrangement. Credit Open Waters AIS (openwaters.io/ais) and, for partner data, AISHub (aishub.net). Volunteer-receiver data is CC0 and the aggregate ODbL. Not for navigation. |
| iNaturalist | Observations carry their observers' licenses; only facts and links are shown |
| Venue coordinates | Partly from OpenStreetMap (ODbL) |

## Feeds whose terms are not stated or are unclear

Included because they are openly published and this is a small non-commercial experiment. Any can be switched off with
`DISABLE_ADAPTERS`, and we will remove one on request from its publisher.

- **IODA** (Georgia Tech): no data license found
- **WHOI Robots4Whales**, **MWRA CSO and reservoir pages**: public pages with no stated data terms
- **Passio GO** shuttle feeds: listed publicly on Transitland, no terms found
- **TransitMatters** slow zones, **atis.info** (Logan ATIS), **Bluebikes** GBFS: public feeds, data terms not stated or not read
- **data.boston.gov**: robots.txt asks crawlers to skip `/api/`; the documented open-data API is polled every 3 to 12 hours

## Not used

Sources whose terms or access controls rule this use out are recorded as `restricted` in the registry and are not contacted. Adapters for
Amtrak, MLB and NHL exist but stay off until an operator confirms permission.

Living Boston is an independent experiment, not affiliated with or endorsed by the MBTA, the City of Boston or any data provider.
Names and marks belong to their owners.

## Vancouver

- **City of Vancouver** — LiDAR 2022, street lighting poles, local area boundaries.
  [Open Government Licence – Vancouver](https://opendata.vancouver.ca/pages/licence/). Attribution required; contains
  information licensed under the Open Government Licence – Vancouver.
- **Natural Resources Canada** — High Resolution Digital Elevation Model mosaic, 1 m, via CanElevation.
  [Open Government Licence – Canada 2.0](https://open.canada.ca/en/open-government-licence-canada). Attribution required;
  contains information licensed under the Open Government Licence – Canada. The ground and building heights everywhere in the
  port except the City of Vancouver come from this; inside the city they come from the city's own LiDAR.
- **Metro Vancouver** — Land Cover Classification 2020.
  [Open Government Licence – Metro Vancouver](https://open-data-portal-metrovancouver.hub.arcgis.com/pages/Open%20Government%20Licence).
  Used only to decide which tall things in the LiDAR surface are vegetation; no geometry is
  drawn from it.
- **OpenStreetMap contributors** — British Columbia extract via Geofabrik. ODbL 1.0, attribution required.
- **Overture Maps Foundation** — buildings and water. ODbL 1.0 and CDLA Permissive 2.0 by source.
