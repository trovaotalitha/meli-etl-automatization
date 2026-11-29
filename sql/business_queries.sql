-- ============================================================================
-- QUERIES DE NEGÓCIO - Desafio Técnico ETL Mercado Livre
-- ============================================================================

-- 1. Existe algum vendedor com múltiplas publicações? Em caso afirmativo, com quantas?
SELECT
  s.seller_id,
  s.seller_nickname,
  COUNT(DISTINCT f.item_id) AS total_listings
FROM `SEU_PROJETO_GCP.meli_etl.fact_listings` AS f
INNER JOIN `SEU_PROJETO_GCP.meli_etl.dim_sellers` AS s
  ON f.seller_id = s.seller_id
GROUP BY
  s.seller_id,
  s.seller_nickname
HAVING COUNT(DISTINCT f.item_id) > 1
ORDER BY total_listings DESC;


-- 2. Qual é a média de vendas por vendedor (seller)?
WITH sales_per_seller AS (
  SELECT
    seller_id,
    SUM(COALESCE(sold_quantity, 0)) AS total_sold
  FROM `SEU_PROJETO_GCP.meli_etl.fact_listings`
  WHERE seller_id IS NOT NULL
  GROUP BY seller_id
)
SELECT
  COUNT(seller_id) AS total_sellers,
  SUM(total_sold) AS total_units_sold,
  ROUND(AVG(total_sold), 2) AS avg_sales_per_seller
FROM sales_per_seller;


-- 3. Qual é o preço médio em dólares?
SELECT
  COUNT(item_id) AS total_items,
  ROUND(AVG(price_usd), 2) AS avg_price_usd,
  ROUND(MIN(price_usd), 2) AS min_price_usd,
  ROUND(MAX(price_usd), 2) AS max_price_usd
FROM `SEU_PROJETO_GCP.meli_etl.fact_listings`
WHERE price_usd IS NOT NULL;


-- 4. Qual é a percentagem de artigos com garantia?
SELECT
  COUNT(*) AS total_items,
  COUNTIF(has_warranty IS TRUE) AS items_with_warranty,
  COUNTIF(has_warranty IS FALSE) AS items_without_warranty,
  ROUND(SAFE_DIVIDE(COUNTIF(has_warranty IS TRUE), COUNT(*)) * 100, 2) AS pct_with_warranty
FROM `SEU_PROJETO_GCP.meli_etl.fact_listings`;


-- 5. Quais são os métodos de envio (Shipping) que oferecem?
SELECT
  sh.mode,
  sh.logistic_type,
  sh.free_shipping,
  sh.store_pick_up,
  COUNT(f.item_id) AS total_listings,
  ROUND(
    SAFE_DIVIDE(COUNT(f.item_id), SUM(COUNT(f.item_id)) OVER ()) * 100,
    2
  ) AS pct_listings
FROM `SEU_PROJETO_GCP.meli_etl.fact_listings` AS f
INNER JOIN `SEU_PROJETO_GCP.meli_etl.dim_shipping` AS sh
  ON f.shipping_id = sh.shipping_id
GROUP BY
  sh.mode,
  sh.logistic_type,
  sh.free_shipping,
  sh.store_pick_up
ORDER BY total_listings DESC;