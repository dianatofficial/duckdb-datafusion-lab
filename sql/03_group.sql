SELECT day_id, channel, SUM(cents) AS gross
FROM sales GROUP BY day_id, channel ORDER BY day_id, channel
