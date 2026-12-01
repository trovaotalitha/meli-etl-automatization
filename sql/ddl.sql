-- ============================================================================
-- DDL - Mercado Livre ETL (Star Schema no BigQuery)
-- ============================================================================

CREATE SCHEMA IF NOT EXISTS `SEU_PROJETO_GCP.meli_etl`
OPTIONS (
  location = 'US',
  description = 'Dataset do pipeline ETL Mercado Livre Argentina (MLA)'
);

-- ----------------------------------------------------------------------------
-- Dimensão: Moedas (/currencies)
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS `SEU_PROJETO_GCP.meli_etl.dim_currencies` (
  currency_id STRING NOT NULL OPTIONS(description='Código ISO da moeda (ex: ARS, USD)'),
  description STRING OPTIONS(description='Nome descritivo da moeda'),
  symbol STRING OPTIONS(description='Símbolo monetário'),
  decimal_places INT64 OPTIONS(description='Quantidade de casas decimais'),
  JOB_RUN DATETIME NOT NULL OPTIONS(description='Data e hora da execução do ETL (UTC)'),
  PRIMARY KEY (currency_id) NOT ENFORCED
)
OPTIONS (
  description = 'Dimensão de moedas disponíveis no Mercado Livre'
);

-- ----------------------------------------------------------------------------
-- Dimensão: Itens / Publicações (/search e /items)
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS `SEU_PROJETO_GCP.meli_etl.dim_items` (
  item_id STRING NOT NULL OPTIONS(description='Identificador único da publicação no Mercado Livre'),
  title STRING OPTIONS(description='Título da publicação'),
  condition STRING OPTIONS(description='Condição do produto (filtrado para new)'),
  warranty_description STRING OPTIONS(description='Descrição textual da garantia'),
  permalink STRING OPTIONS(description='URL pública do anúncio'),
  JOB_RUN DATETIME NOT NULL OPTIONS(description='Data e hora da execução do ETL (UTC)'),
  PRIMARY KEY (item_id) NOT ENFORCED
)
OPTIONS (
  description = 'Dimensão com atributos descritivos das publicações'
);

-- ----------------------------------------------------------------------------
-- Dimensão: Vendedores (/search)
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS `SEU_PROJETO_GCP.meli_etl.dim_sellers` (
  seller_id INT64 NOT NULL OPTIONS(description='Identificador único do vendedor'),
  seller_nickname STRING OPTIONS(description='Apelido público do vendedor'),
  power_seller_status STRING OPTIONS(description='Nível MercadoLíder (platinum, gold, silver)'),
  JOB_RUN DATETIME NOT NULL OPTIONS(description='Data e hora da execução do ETL (UTC)'),
  PRIMARY KEY (seller_id) NOT ENFORCED
)
OPTIONS (
  description = 'Dimensão de vendedores das publicações'
);

-- ----------------------------------------------------------------------------
-- Dimensão: Métodos de Envio (/search e /items)
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS `SEU_PROJETO_GCP.meli_etl.dim_shipping` (
  shipping_id STRING NOT NULL OPTIONS(description='Hash MD5 determinístico da combinação de atributos de envio'),
  mode STRING OPTIONS(description='Modo de envio (ex: me2, me1, not_specified)'),
  logistic_type STRING OPTIONS(description='Tipo logístico (ex: fulfillment, cross_docking, drop_off)'),
  free_shipping BOOL OPTIONS(description='Indica se o frete é grátis'),
  store_pick_up BOOL OPTIONS(description='Indica se permite retirada em loja/local'),
  JOB_RUN DATETIME NOT NULL OPTIONS(description='Data e hora da execução do ETL (UTC)'),
  PRIMARY KEY (shipping_id) NOT ENFORCED
)
OPTIONS (
  description = 'Dimensão de combinações de métodos e modalidades de envio'
);

-- ----------------------------------------------------------------------------
-- Tabela Fato: Publicações (Métricas, Origem e Estado)
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS `SEU_PROJETO_GCP.meli_etl.fact_listings` (
  item_id STRING NOT NULL OPTIONS(description='FK para dim_items e PK da publicação'),
  seller_id INT64 OPTIONS(description='FK para dim_sellers'),
  shipping_id STRING NOT NULL OPTIONS(description='FK para dim_shipping'),
  currency_id STRING NOT NULL OPTIONS(description='FK para dim_currencies'),
  price_local FLOAT64 OPTIONS(description='Preço original na moeda da publicação (NULL se ausente/inválido)'),
  price_usd FLOAT64 OPTIONS(description='Preço convertido para USD via /currency_conversions (NULL se ausente)'),
  exchange_rate FLOAT64 OPTIONS(description='Taxa de câmbio aplicada na conversão (NULL se indisponível)'),
  sold_quantity INT64 OPTIONS(description='Quantidade vendida reportada pela API (valor referencial; NULL se omitido)'),
  available_quantity INT64 OPTIONS(description='Quantidade disponível em estoque (NULL se omitido)'),
  has_warranty BOOL OPTIONS(description='Tri-state: TRUE (com garantia), FALSE (sem garantia explícita), NULL (desconhecido)'),
  data_source STRING NOT NULL OPTIONS(description='Origem dos dados: MOCK ou MELI_API'),
  is_active BOOL NOT NULL OPTIONS(description='Indica se o anúncio estava ativo na última execução do ETL para a mesma origem'),
  JOB_RUN DATETIME NOT NULL OPTIONS(description='Data e hora da execução do ETL (UTC)'),
  PRIMARY KEY (item_id) NOT ENFORCED,
  FOREIGN KEY (item_id) REFERENCES `SEU_PROJETO_GCP.meli_etl.dim_items`(item_id) NOT ENFORCED,
  FOREIGN KEY (seller_id) REFERENCES `SEU_PROJETO_GCP.meli_etl.dim_sellers`(seller_id) NOT ENFORCED,
  FOREIGN KEY (shipping_id) REFERENCES `SEU_PROJETO_GCP.meli_etl.dim_shipping`(shipping_id) NOT ENFORCED,
  FOREIGN KEY (currency_id) REFERENCES `SEU_PROJETO_GCP.meli_etl.dim_currencies`(currency_id) NOT ENFORCED
)
OPTIONS (
  description = 'Tabela fato contendo métricas quantitativas, origem e estado das publicações'
);