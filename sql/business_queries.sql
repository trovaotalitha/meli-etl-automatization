-- ============================================================================
-- Todas as queries filtram pelo JOB_RUN mais recente e por anúncios ativos
--    (is_active IS TRUE), evitando misturar execuções históricas.
-- Para isolar estritamente execuções da API real, descomente o filtro
--    `AND data_source = 'MELI_API'` na CTE `latest_run`.
-- ============================================================================


-- 1. Existe algum vendedor com múltiplas publicações? Em caso afirmativo, com quantas?
WITH latest_run AS (
  SELECT MAX(JOB_RUN) AS max_job_run
  FROM `SEU_PROJETO_GCP.meli_etl.fact_listings`
  WHERE is_active IS TRUE
  -- AND data_source = 'MELI_API'
)
SELECT
  s.seller_id,
  s.seller_nickname,
  COUNT(DISTINCT f.item_id) AS total_listings
FROM `SEU_PROJETO_GCP.meli_etl.fact_listings` AS f
CROSS JOIN latest_run AS lr
INNER JOIN `SEU_PROJETO_GCP.meli_etl.dim_sellers` AS s
  ON f.seller_id = s.seller_id
WHERE f.JOB_RUN = lr.max_job_run
  AND f.is_active IS TRUE
GROUP BY
  s.seller_id,
  s.seller_nickname
HAVING COUNT(DISTINCT f.item_id) > 1
ORDER BY total_listings DESC;


-- 2. Qual é a média de vendas por vendedor (seller)?
-- Nota: sold_quantity em recursos públicos da API é referencial e pode vir NULL;
-- registros NULL são excluídos (nunca convertidos em 0) para não distorcer a média.
WITH latest_run AS (
  SELECT MAX(JOB_RUN) AS max_job_run
  FROM `SEU_PROJETO_GCP.meli_etl.fact_listings`
  WHERE is_active IS TRUE
  -- AND data_source = 'MELI_API'
),
sales_per_seller AS (
  SELECT
    f.seller_id,
    SUM(f.sold_quantity) AS total_sold
  FROM `SEU_PROJETO_GCP.meli_etl.fact_listings` AS f
  CROSS JOIN latest_run AS lr
  WHERE f.JOB_RUN = lr.max_job_run
    AND f.is_active IS TRUE
    AND f.seller_id IS NOT NULL
    AND f.sold_quantity IS NOT NULL
  GROUP BY f.seller_id
)
SELECT
  COUNT(seller_id) AS sellers_with_reported_sales,
  SUM(total_sold) AS total_units_sold,
  ROUND(AVG(total_sold), 2) AS avg_sales_per_seller
FROM sales_per_seller;


-- 3. Qual é o preço médio em dólares? (inclui mediana para mitigar outliers)
WITH latest_run AS (
  SELECT MAX(JOB_RUN) AS max_job_run
  FROM `SEU_PROJETO_GCP.meli_etl.fact_listings`
  WHERE is_active IS TRUE
  -- AND data_source = 'MELI_API'
)
SELECT
  COUNT(f.price_usd) AS total_items_with_price,
  ROUND(AVG(f.price_usd), 2) AS avg_price_usd,
  ROUND(APPROX_QUANTILES(f.price_usd, 2)[SAFE_OFFSET(1)], 2) AS median_price_usd,
  ROUND(MIN(f.price_usd), 2) AS min_price_usd,
  ROUND(MAX(f.price_usd), 2) AS max_price_usd
FROM `SEU_PROJETO_GCP.meli_etl.fact_listings` AS f
CROSS JOIN latest_run AS lr
WHERE f.JOB_RUN = lr.max_job_run
  AND f.is_active IS TRUE
  AND f.price_usd IS NOT NULL;


-- 4. Qual é a percentagem de artigos com garantia? (tri-state: TRUE / FALSE / NULL)
WITH latest_run AS (
  SELECT MAX(JOB_RUN) AS max_job_run
  FROM `SEU_PROJETO_GCP.meli_etl.fact_listings`
  WHERE is_active IS TRUE
  -- AND data_source = 'MELI_API'
)
SELECT
  COUNT(*) AS total_items,
  COUNTIF(f.has_warranty IS TRUE) AS items_with_warranty,
  COUNTIF(f.has_warranty IS FALSE) AS items_without_warranty,
  COUNTIF(f.has_warranty IS NULL) AS items_unknown_warranty,
  ROUND(
    SAFE_DIVIDE(
      COUNTIF(f.has_warranty IS TRUE),
      COUNTIF(f.has_warranty IS NOT NULL)
    ) * 100,
    2
  ) AS pct_with_warranty_known,
  ROUND(
    SAFE_DIVIDE(COUNTIF(f.has_warranty IS TRUE), COUNT(*)) * 100,
    2
  ) AS pct_with_warranty_total
FROM `SEU_PROJETO_GCP.meli_etl.fact_listings` AS f
CROSS JOIN latest_run AS lr
WHERE f.JOB_RUN = lr.max_job_run
  AND f.is_active IS TRUE;


-- 5. Quais são os métodos de envio (Shipping) que oferecem?
WITH latest_run AS (
  SELECT MAX(JOB_RUN) AS max_job_run
  FROM `SEU_PROJETO_GCP.meli_etl.fact_listings`
  WHERE is_active IS TRUE
  -- AND data_source = 'MELI_API'
)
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
CROSS JOIN latest_run AS lr
INNER JOIN `SEU_PROJETO_GCP.meli_etl.dim_shipping` AS sh
  ON f.shipping_id = sh.shipping_id
WHERE f.JOB_RUN = lr.max_job_run
  AND f.is_active IS TRUE
GROUP BY
  sh.mode,
  sh.logistic_type,
  sh.free_shipping,
  sh.store_pick_up
ORDER BY total_listings DESC;