# Airport time zones and the airport reference

`navigation/airports/airport_timezones.csv` comes from [airportsdata](https://github.com/mborsetti/airportsdata)
(MIT licence, about 28,400 airports with their IANA time zone). Workflow `update-airport-timezones.yml`
refreshes it weekly from the latest PyPI release. The MIT notice is in `LICENSES/airportsdata-MIT.txt`
and must ship with any copy of the data, including inside the app.

`airports/airports.csv` (`airport_reference`) is rebuilt every day from verified sources only:

* airport list, names, positions, elevations, runways and metadata: OurAirports (Public Domain),
  selected by a published rule (large and medium airports, small airports with an ICAO/GPS/IATA code,
  seaplane bases with an IATA code; no heliports or closed airports);
* time zone: airportsdata. The last column `timeZoneSource` says how it was found: same ICAO code,
  same IATA code within 25 km, nearest code-matched airport in the same state/region within 400 km,
  nearest listed airport in the same country within 400 km, or the country's only zone.

The first nine columns keep the layout the Android parser reads. Use the IANA zone with
`java.time.ZoneId` (daylight saving included); never store fixed UTC offsets.
