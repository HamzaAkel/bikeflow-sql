-- Inspect with SQLite after running pipeline.py at least twice.
-- Make late corrections visible, including the batch that supplied each value.
SELECT slot, revision, batch, cnt,
       cnt - LAG(cnt) OVER (PARTITION BY slot ORDER BY revision) AS delta
FROM observations WHERE slot IN (
    SELECT slot FROM observations GROUP BY slot HAVING COUNT(*) > 1
) ORDER BY slot, revision;

-- A replay contributes audit rows but zero additional observations.
SELECT b.id, b.loaded_at, b.source_digest, s.status, s.rows
FROM batches b JOIN batch_summary s ON b.id=s.batch
ORDER BY b.id, s.status;

-- Missing clock slots in observed dates. Calendar gaps between dates are separate.
WITH RECURSIVE hours(h) AS (SELECT 0 UNION ALL SELECT h+1 FROM hours WHERE h<23)
SELECT d.day, h AS missing_hour
FROM daily d CROSS JOIN hours
LEFT JOIN current_hour c ON c.slot=printf('%sT%02d:00',d.day,h)
WHERE d.missing_hours>0 AND c.slot IS NULL ORDER BY d.day,h;

SELECT batch, line, reason, raw FROM audit WHERE status='rejected';
