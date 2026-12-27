SELECT customer_id, SUM(cents) AS gross FROM sales
GROUP BY customer_id ORDER BY gross DESC, customer_id LIMIT 50
