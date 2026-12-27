SELECT merchant, COUNT(*) AS n, SUM(cents) AS gross
FROM sales GROUP BY merchant ORDER BY n DESC, merchant LIMIT 20
