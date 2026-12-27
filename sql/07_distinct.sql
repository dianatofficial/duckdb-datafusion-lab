SELECT channel, COUNT(DISTINCT customer_id) AS buyers
FROM sales GROUP BY channel ORDER BY channel
