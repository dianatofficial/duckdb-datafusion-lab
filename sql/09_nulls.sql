SELECT channel, COUNT(discount) AS known, SUM(cents - COALESCE(discount, 0)) AS net
FROM sales GROUP BY channel ORDER BY channel
