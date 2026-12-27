SELECT channel, COUNT(*) AS n, SUM(cents) AS gross
FROM sales
WHERE day_id >= 358 AND cents >= 5000
GROUP BY channel ORDER BY channel
