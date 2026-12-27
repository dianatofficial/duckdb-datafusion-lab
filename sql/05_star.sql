SELECT c.region, p.category, SUM(s.cents) AS gross
FROM sales s
JOIN customers c ON s.customer_id = c.customer_id
JOIN products p ON s.product_id = p.product_id
WHERE s.day_id >= 180
GROUP BY c.region, p.category ORDER BY c.region, p.category
