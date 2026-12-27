SELECT c.region, SUM(s.cents) AS gross
FROM sales s JOIN customers c ON s.customer_id = c.customer_id
GROUP BY c.region ORDER BY c.region
