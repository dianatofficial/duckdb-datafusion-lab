WITH daily AS (
    SELECT day_id, channel, SUM(cents) AS gross
    FROM sales GROUP BY day_id, channel
)
SELECT day_id, channel, SUM(gross) OVER (
    PARTITION BY channel ORDER BY day_id
    ROWS BETWEEN 6 PRECEDING AND CURRENT ROW
) AS rolling_gross
FROM daily ORDER BY day_id, channel
