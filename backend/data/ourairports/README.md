# OurAirports Swiss snapshot

These CSV files are the Switzerland (`iso_country=CH`) rows from OurAirports
`airports.csv` and their matching `runways.csv` rows, downloaded on 2026-12-05.
OurAirports releases the data into the public domain without a guarantee of
accuracy or fitness for use: <https://ourairports.com/data/>.

Original full-download SHA-256:

- `airports.csv`: `FEEE91E90BDAF42ABD047B2B98F060AB39D647B822A3A0AC9D3AF87856B6B5C1`
- `runways.csv`: `A0D5A133724EAC1B111995BB6C0E9AA7D67F93DB4C11F85DB1FEA14D208390E0`

The CSV columns and remaining rows are unchanged. The importer keeps open,
fixed-wing airport types and uses the longest open runway with a known length.
This historical snapshot is not a source of real-world aviation information and
may not match the simulator's airport database.
