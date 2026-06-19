# BikeFlow SQL

A replayable SQLite pipeline for hourly bike rentals. It answers two questions before handing data to a forecast. Did the load change a number twice? Can we trace a disputed total back to its source row?

[Schema](schema.sql) · [Failure tests](test_pipeline.py) · [Downstream forecast](https://github.com/HamzaAkel/demand-backtest)

## What the real dataset exposed

| Check | First load | Repeat of the same archive |
|---|---:|---:|
| New hourly observations | 17,379 | 0 |
| Recognized replays | 0 | 17,379 |
| Rides in the current view | 3,292,679 | 3,292,679 |
| Daily totals disagreeing with day.csv | 0 / 731 | 0 / 731 |

The daily controls all matched, yet 76 dates contained fewer than 24 hourly records. There were 165 missing local clock slots. A daily sum can reconcile while its hourly series has gaps. A downstream forecast should find last week by timestamp rather than counting back 168 records.

## Reproduce in a clean folder

Use Python 3.11+ and the standard library. Download the [UCI Bike Sharing archive](https://archive.ics.uci.edu/static/public/275/bike+sharing+dataset.zip) as `bikes.zip`.

```sh
python -m unittest -v
python pipeline.py bikes.zip --export hourly.csv
python pipeline.py bikes.zip
```

Open `bikeflow.db` in a SQLite viewer. This query traces a value to the source file digest and input record number.

```sql
SELECT o.slot, o.cnt, o.revision, b.source_digest, a.line, a.status
FROM observations o
JOIN batches b ON b.id = o.batch
JOIN audit a ON a.batch=o.batch AND a.slot=o.slot AND a.revision=o.revision
WHERE o.slot='2012-10-30T17:00' AND a.status IN ('inserted','corrected')
ORDER BY o.revision;
```

## Operating rules

- **Keys.** Each source row describes a local date and hour. Counts must be nonnegative and sum to the reported total. The schema also enforces this constraint. Time zones and repeated daylight-saving hours are outside this dataset's contract.
- **Corrections.** An exact replay adds an audit record. Conflicting values at the same revision and stale rows go to quarantine. A higher revision appends an observation. The current view selects the latest revision. For corrections, supply only affected rows in a CSV and pass `--revision 2` or higher.
- **Recovery.** Invalid rows are preserved in the audit table alongside their rejection reasons. A structural CSV parser error rolls back the batch. Failed controls or rejected rows leave the committed evidence accessible, return status 2 and suppress that run's export. Use unique export paths or check the exit code to avoid consuming an older export. CSV-only runs omit the separate daily control.
- **Limits.** The pipeline reads a whole batch into memory and serializes writers. The gap check assumes 24 nominal slots on observed days. An entirely absent date needs the day-level control to be detected. Corrections can change historical observations. A point-in-time model would need to respect when each revision arrived.

## Source and credit

Hadi Fanaee-T, [Bike Sharing](https://doi.org/10.24432/C5W894), UCI, 2013, [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). The example aggregates hourly counts. Original data is downloaded separately. The implementation and tests were developed with Codex.

Archive SHA-256 `b70182d0d0508e9abbb79306ce5c0cec34869000f8220175ac83d11dbe845401`.
