# Mercado Livre ETL Automation (MLA — Samsung Galaxy)

Pipeline **ETL automatizado em Python (Pandas)** que consome as APIs do **Mercado Livre Argentina (`MLA`)**, modela os dados em **Star Schema** e realiza carga **idempotente e atômica no Google BigQuery** para análise competitiva de publicações de aparelhos *Samsung Galaxy* (produtos novos).

> **Visão Executiva:** Para uma apresentação orientada a negócio e impacto do projeto, abra [`docs/index.html`](docs/index.html) no navegador ou consulte o roteiro em [`docs/source.txt`](docs/source.txt).

> **Nota sobre Origem dos Dados (`MOCK` vs. `MELI_API`):** A API pública do Mercado Livre passou a retornar `403 Forbidden` (CloudFront) em requisições sem autenticação OAuth ativa. Enquanto a liberação das credenciais OAuth no DevCenter permanece pendente, o pipeline oferece a flag `--mock` (e suporte a `--dry-run` local). Nesse modo, `src/utils/mock_data.py` gera uma massa sintética reprodutível (`seed=42`) no contrato JSON dos 4 endpoints oficiais, percorrendo **100% do fluxo de Transformação (Pandas), validação de integridade, carga no BigQuery e geração de relatórios**, gravando explicitamente `data_source = 'MOCK'` para impedir mistura com dados reais (`data_source = 'MELI_API'`).

---

## 1. Arquitetura da Solução

```text
+-----------------------------------+      +-------------------------------+      +---------------------------------+
|  Fonte de Dados (Extract)         |      |    Python ETL (Pandas)        |      |       Google BigQuery           |
|  • API Mercado Livre (OAuth)      | ---> | 1. Extract (pag. 50, category | ---> | 1. Staging Tables (TRUNCATE)    |
|    (/search, /items, /currencies, |      |    MLA1055, multiget 20,      |      | 2. Transação Atômica (5 MERGEs) |
|     /currency_conversions)        |      |    attributes, retry/backoff) |      | 3. Limpeza automática de _stg   |
|  • OU --mock (seed=42)            |      | 2. Transform (Star Schema,    |      | 4. Star Schema Final            |
+-----------------------------------+      |    NULL-safe, tri-state, FKs) |      |    (1 Fato + 4 Dimensões)       |
                                           +-------------------------------+      +---------------------------------+
                                                           |
                                                           +--> (--dry-run) output/dry_run/*.parquet -> scripts/report.py
```

### Estrutura do Repositório

```text
meli-etl-automatization/
├── config/
│   └── config.yaml                  # Parâmetros da API, categoria MLA1055, filtros e BigQuery
├── docs/
│   ├── images/
│   │   └── resultados_etl.png       # Painel gráfico gerado pelo relatório analítico Python
│   ├── index.html                   # Documento executivo visual (apresentação)
│   └── source.txt                   # Resumo executivo e roteiro de apresentação
├── scripts/
│   └── report.py                    # Relatório analítico Python (BigQuery ou Parquet local)
├── sql/
│   ├── ddl.sql                      # DDL de criação do dataset e tabelas (BigQuery)
│   └── business_queries.sql         # Queries SQL escopadas por JOB_RUN para as 5 perguntas
├── src/
│   ├── schemas/
│   │   └── bq_schemas.py            # Definição única de schemas, descrições e PKs/FKs
│   ├── services/
│   │   ├── extract.py               # Classe MeliExtractor (paginação 50, multiget 20, OAuth)
│   │   ├── transform.py             # Classe MeliTransformer (Pandas, NULL-safe, integridade)
│   │   └── load.py                  # Classe BigQueryLoader (staging, transação MERGE, cleanup)
│   └── utils/
│       ├── config_loader.py         # Leitura e validação do config.yaml
│       ├── http_client.py           # Sessão HTTP com retry/backoff e OAuth client_credentials
│       ├── mock_data.py             # Gerador de massa simulada (--mock, excluído do Docker)
│       └── transform_helpers.py     # Garantia tri-state e hash MD5 de envio
├── tests/
│   ├── fixtures/                    # Payloads JSON gravados simulando o contrato real da API
│   ├── conftest.py                  # Fixtures compartilhadas do Pytest
│   ├── test_extract.py              # Testes de extração, multiget, contrato e fallback de câmbio
│   ├── test_transform.py            # Testes de modelagem, NULLs, relevância e integridade
│   ├── test_load.py                 # Testes de staging, transação atômica, MERGE e cleanup
│   ├── test_utils.py                # Testes de config, OAuth e garantia tri-state
│   ├── test_main.py                 # Testes de CLI, --dry-run, --mock e falha em carga vazia
│   ├── test_sql.py                  # Validação das 5 queries reais em DuckDB em memória
│   └── test_report.py               # Testes do gerador de métricas e painel gráfico
├── .dockerignore                    # Exclui segredos, testes e mock_data.py da imagem Docker
├── .env.example                     # Modelo de variáveis de ambiente (USE_MOCK_DATA=false)
├── .gitignore                       # Regras de arquivos ignorados pelo Git
├── docker-compose.yml               # Orquestração dos containers
├── Dockerfile                       # Imagem Python 3.11-slim (usuário não-root)
├── main.py                          # Orquestrador CLI (--mock, --dry-run, JOB_RUN único UTC)
├── requirements.txt                 # Dependências fixadas de produção (runtime)
├── requirements-dev.txt             # Dependências de testes, DuckDB e gráficos
└── README.md                        # Documentação técnica e guia de execução
```

---

## 2. Modelo de Dados (Star Schema)

Todas as tabelas incluem a coluna `JOB_RUN` (`DATETIME`, UTC) com a mesma data e hora para todos os registros de uma mesma execução.

### `fact_listings` (Tabela Fato)

| Campo | Tipo | Modo | Descrição |
| :--- | :--- | :--- | :--- |
| `item_id` | `STRING` | `REQUIRED` | PK da publicação e FK para `dim_items` |
| `seller_id` | `INT64` | `NULLABLE` | FK para `dim_sellers` |
| `shipping_id` | `STRING` | `REQUIRED` | FK para `dim_shipping` |
| `currency_id` | `STRING` | `REQUIRED` | FK para `dim_currencies` |
| `price_local` | `FLOAT64` | `NULLABLE` | Preço original na moeda da publicação (`NULL` se ausente/inválido) |
| `price_usd` | `FLOAT64` | `NULLABLE` | Preço convertido para dólares americanos (`NULL` se ausente) |
| `exchange_rate` | `FLOAT64` | `NULLABLE` | Taxa de câmbio aplicada via `/currency_conversions` (`NULL` se indisponível) |
| `sold_quantity` | `INT64` | `NULLABLE` | Quantidade vendida reportada pela API (valor referencial; `NULL` se omitido) |
| `available_quantity` | `INT64` | `NULLABLE` | Quantidade disponível em estoque (`NULL` se omitido) |
| `has_warranty` | `BOOL` | `NULLABLE` | Tri-state: `TRUE` (com garantia), `FALSE` (sem garantia explícita), `NULL` (desconhecido) |
| `data_source` | `STRING` | `REQUIRED` | Origem dos dados: `MELI_API` ou `MOCK` |
| `is_active` | `BOOL` | `REQUIRED` | Indica se o anúncio permaneceu ativo na última execução da mesma origem |
| `JOB_RUN` | `DATETIME` | `REQUIRED` | Data e hora da execução do ETL (UTC) |

### `dim_items` (Dimensão de Publicações)

| Campo | Tipo | Modo | Descrição |
| :--- | :--- | :--- | :--- |
| `item_id` | `STRING` | `REQUIRED` | PK da publicação |
| `title` | `STRING` | `NULLABLE` | Título do anúncio |
| `condition` | `STRING` | `NULLABLE` | Condição do produto (filtrado para `new`) |
| `warranty_description` | `STRING` | `NULLABLE` | Descrição textual da garantia |
| `permalink` | `STRING` | `NULLABLE` | Link público da publicação |
| `JOB_RUN` | `DATETIME` | `REQUIRED` | Data e hora da execução do ETL (UTC) |

### `dim_sellers` (Dimensão de Vendedores)

| Campo | Tipo | Modo | Descrição |
| :--- | :--- | :--- | :--- |
| `seller_id` | `INT64` | `REQUIRED` | PK do vendedor |
| `seller_nickname` | `STRING` | `NULLABLE` | Apelido público do vendedor |
| `power_seller_status` | `STRING` | `NULLABLE` | Nível MercadoLíder (`platinum`, `gold`, `silver`) |
| `JOB_RUN` | `DATETIME` | `REQUIRED` | Data e hora da execução do ETL (UTC) |

### `dim_shipping` (Dimensão de Envio)

| Campo | Tipo | Modo | Descrição |
| :--- | :--- | :--- | :--- |
| `shipping_id` | `STRING` | `REQUIRED` | PK (hash MD5 determinístico dos atributos abaixo) |
| `mode` | `STRING` | `NULLABLE` | Modo de envio (`me2`, `me1`, `not_specified`) |
| `logistic_type` | `STRING` | `NULLABLE` | Tipo logístico (`fulfillment`, `cross_docking`, `drop_off`) |
| `free_shipping` | `BOOL` | `NULLABLE` | Indica se o frete é gratuito |
| `store_pick_up` | `BOOL` | `NULLABLE` | Indica se permite retirada em loja/local |
| `JOB_RUN` | `DATETIME` | `REQUIRED` | Data e hora da execução do ETL (UTC) |

### `dim_currencies` (Dimensão de Moedas)

| Campo | Tipo | Modo | Descrição |
| :--- | :--- | :--- | :--- |
| `currency_id` | `STRING` | `REQUIRED` | PK da moeda (ex: `ARS`, `USD`) |
| `description` | `STRING` | `NULLABLE` | Nome da moeda |
| `symbol` | `STRING` | `NULLABLE` | Símbolo monetário |
| `decimal_places` | `INT64` | `NULLABLE` | Casas decimais |
| `JOB_RUN` | `DATETIME` | `REQUIRED` | Data e hora da execução do ETL (UTC) |

---

## 3. Instalação e Execução

### Pré-requisitos
- Python 3.11+ (ou Docker + Docker Compose)
- Para carga na nuvem: conta GCP com BigQuery ativado e Service Account com as roles **BigQuery Data Editor** e **BigQuery Job User**
- Para extração real: `MELI_ACCESS_TOKEN` ou par `MELI_CLIENT_ID` / `MELI_CLIENT_SECRET` do Mercado Livre Developers

### Execução Local (Python)

1. **Clone o repositório e acesse a pasta:**
```bash
git clone [https://github.com/trovaotalitha/meli-etl-automatization.git](https://github.com/trovaotalitha/meli-etl-automatization.git)
cd meli-etl-automatization
```

2. **Crie e ative o ambiente virtual:**
```bash
# Linux / macOS
python -m venv .venv
source .venv/bin/activate

# Windows (PowerShell)
python -m venv .venv
.\.venv\Scripts\Activate.ps1
```

3. **Instale as dependências:**
```bash
# Apenas produção (runtime)
pip install -r requirements.txt

# Desenvolvimento (inclui pytest, DuckDB e geração de gráficos)
pip install -r requirements-dev.txt
```

4. **Execução ponta a ponta offline (sem GCP e sem token da API):**
```bash
python main.py --mock --dry-run
python scripts/report.py --local
```
O modo `--dry-run` salva as 5 tabelas do Star Schema em `output/dry_run/*.parquet`, e o `scripts/report.py --local` calcula as métricas e regenera `docs/images/resultados_etl.png`.

5. **Execução com carga no BigQuery:**
Copie `.env.example` para `.env`, preencha suas credenciais e coloque sua chave JSON em `secrets/gcp-key.json`:
```bash
# API real do Mercado Livre -> BigQuery
python main.py

# Massa simulada (gravada com data_source='MOCK') -> BigQuery
python main.py --mock
```

### Execução via Docker

Garanta que `.env` e `secrets/gcp-key.json` existam na raiz do projeto (caso contrário, o Docker criará um diretório vazio no ponto de montagem) e execute:

```bash
docker compose up --build
```

A imagem de produção usa usuário não-root (`app`), instala apenas `requirements.txt` e exclui `src/utils/mock_data.py` e `tests/` via `.dockerignore`.

### Testes Automatizados e Cobertura

```bash
python -m pytest --cov=src --cov=main --cov-report=term-missing
```

*95% de cobertura (45 Passed)*

---

## 4. DDL — Criação das Tabelas no BigQuery

Disponível em [`sql/ddl.sql`](sql/ddl.sql). Substitua `SEU_PROJETO_GCP` pelo ID do seu projeto no Google Cloud.

```sql
CREATE SCHEMA IF NOT EXISTS `SEU_PROJETO_GCP.meli_etl`
OPTIONS (
  location = 'US',
  description = 'Dataset do pipeline ETL Mercado Livre Argentina (MLA)'
);

CREATE TABLE IF NOT EXISTS `SEU_PROJETO_GCP.meli_etl.fact_listings` (
  item_id STRING NOT NULL,
  seller_id INT64,
  shipping_id STRING NOT NULL,
  currency_id STRING NOT NULL,
  price_local FLOAT64,
  price_usd FLOAT64,
  exchange_rate FLOAT64,
  sold_quantity INT64,
  available_quantity INT64,
  has_warranty BOOL,
  data_source STRING NOT NULL,
  is_active BOOL NOT NULL,
  JOB_RUN DATETIME NOT NULL,
  PRIMARY KEY (item_id) NOT ENFORCED,
  FOREIGN KEY (item_id) REFERENCES `SEU_PROJETO_GCP.meli_etl.dim_items`(item_id) NOT ENFORCED,
  FOREIGN KEY (seller_id) REFERENCES `SEU_PROJETO_GCP.meli_etl.dim_sellers`(seller_id) NOT ENFORCED,
  FOREIGN KEY (shipping_id) REFERENCES `SEU_PROJETO_GCP.meli_etl.dim_shipping`(shipping_id) NOT ENFORCED,
  FOREIGN KEY (currency_id) REFERENCES `SEU_PROJETO_GCP.meli_etl.dim_currencies`(currency_id) NOT ENFORCED
);
```

*(Consulte [`sql/ddl.sql`](sql/ddl.sql) para as definições completas das 4 tabelas de dimensão com todas as `OPTIONS(description=...)`.)*

---

## 5. Queries de Negócio (BigQuery)

Disponíveis em [`sql/business_queries.sql`](sql/business_queries.sql) e validadas automaticamente em [`tests/test_sql.py`](tests/test_sql.py). Todas filtram pelo `MAX(JOB_RUN)` com `is_active IS TRUE` para evitar mistura entre execuções históricas.

### 1. Existe algum vendedor com múltiplas publicações? Em caso afirmativo, com quantas?
```sql
WITH latest_run AS (
  SELECT MAX(JOB_RUN) AS max_job_run
  FROM `SEU_PROJETO_GCP.meli_etl.fact_listings`
  WHERE is_active IS TRUE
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
GROUP BY s.seller_id, s.seller_nickname
HAVING COUNT(DISTINCT f.item_id) > 1
ORDER BY total_listings DESC;
```

### 2. Qual é a média de vendas por vendedor (seller)?
```sql
WITH latest_run AS (
  SELECT MAX(JOB_RUN) AS max_job_run
  FROM `SEU_PROJETO_GCP.meli_etl.fact_listings`
  WHERE is_active IS TRUE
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
```

### 3. Qual é o preço médio em dólares? (com mediana)
```sql
WITH latest_run AS (
  SELECT MAX(JOB_RUN) AS max_job_run
  FROM `SEU_PROJETO_GCP.meli_etl.fact_listings`
  WHERE is_active IS TRUE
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
```

### 4. Qual é a percentagem de artigos com garantia? (tri-state)
```sql
WITH latest_run AS (
  SELECT MAX(JOB_RUN) AS max_job_run
  FROM `SEU_PROJETO_GCP.meli_etl.fact_listings`
  WHERE is_active IS TRUE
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
```

### 5. Quais são os métodos de envio (Shipping) que oferecem?
```sql
WITH latest_run AS (
  SELECT MAX(JOB_RUN) AS max_job_run
  FROM `SEU_PROJETO_GCP.meli_etl.fact_listings`
  WHERE is_active IS TRUE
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
GROUP BY sh.mode, sh.logistic_type, sh.free_shipping, sh.store_pick_up
ORDER BY total_listings DESC;
```

---

## 6. Resultados Consolidados (Modo Simulado — `--mock`, `seed=42`)

> **Atenção:** os indicadores e gráficos desta seção foram gerados a partir do gerador sintético (`python main.py --mock --dry-run` + `python scripts/report.py --local`, `data_source='MOCK'`), enquanto o acesso OAuth à API real não é liberado.

![Painel de Resultados Analíticos (Dados Simulados)](docs/images/resultados_etl.png)

 **Origem dos resultados:** `MOCK` | **JOB_RUN:** `2026-12-01 11:03:54` | **Total de publicações analisadas:** `500`


### Q1. Top 10 Vendedores com Múltiplas Publicações
|   seller_id | seller_nickname   |   total_listings |
|-------------|-------------------|------------------|
|      100003 | TECH_STORE_AR_03  |               45 |
|      100002 | TECH_STORE_AR_02  |               42 |
|      100001 | TECH_STORE_AR_01  |               38 |
|      100004 | TECH_STORE_AR_04  |               37 |
|      100005 | TECH_STORE_AR_05  |               37 |
|      100011 | CELULARES_MLA_11  |               22 |
|      100014 | CELULARES_MLA_14  |               22 |
|      100015 | CELULARES_MLA_15  |               18 |
|      100013 | CELULARES_MLA_13  |               18 |
|      100012 | CELULARES_MLA_12  |               18 |

### Q2. Média de Vendas por Vendedor (apenas anúncios com `sold_quantity` reportado)
|   sellers_with_reported_sales |   total_units_sold |   avg_sales_per_seller |   listings_missing_sold_qty |
|-------------------------------|--------------------|------------------------|-----------------------------|
|                            35 |              27729 |                 792.26 |                          40 |

### Q3. Preço Médio e Mediana em Dólares (USD)
|   total_items_with_price |   avg_price_usd |   median_price_usd |   min_price_usd |   max_price_usd |   items_without_price |
|--------------------------|-----------------|--------------------|-----------------|-----------------|-----------------------|
|                      493 |         1165.61 |            1149.14 |          820.09 |         1647.32 |                     7 |

### Q4. Percentual de Artigos com Garantia (Tri-State)
| Status Garantia          |   Publicações |   % do Total |   % entre Conhecidos |
|--------------------------|---------------|--------------|----------------------|
| Com Garantia             |           401 |         80.2 |                86.05 |
| Sem Garantia (explícito) |            65 |         13   |                13.95 |
| Não Informado (NULL)     |            34 |          6.8 |               nan    |

### Q5. Métodos de Envio Oferecidos (Shipping)
| mode          | logistic_type   | free_shipping   | store_pick_up   |   total_listings |   pct_listings |
|---------------|-----------------|-----------------|-----------------|------------------|----------------|
| me2           | fulfillment     | True            | False           |              177 |           35.4 |
| me2           | cross_docking   | True            | False           |              130 |           26   |
| me2           | xd_drop_off     | True            | False           |               85 |           17   |
| me2           | drop_off        | True            | True            |               50 |           10   |
| me2           | drop_off        | False           | True            |               27 |            5.4 |
| me1           | default         | False           | False           |               20 |            4   |
| not_specified | not_specified   | False           | True            |               11 |            2.2 |

---

## 7. Decisões Técnicas, Desafios e Melhorias

### Decisões Técnicas
- **Star Schema com rastreabilidade (`data_source`, `is_active`, `JOB_RUN`):** Separa fatos e dimensões, isola execuções simuladas de dados reais e permite inativar anúncios que saíram da busca sem perder governança.
- **Integridade Estatística (`NULL`-safe e Garantia Tri-State):** Campos ausentes (`price_usd`, `exchange_rate`, `sold_quantity`) são preservados como `NULL` em vez de `0.0`/`0`, evitando distorções nas médias (Q2/Q3). Garantia utiliza três estados (`TRUE`, `FALSE` explícito e `NULL` desconhecido).
- **Relevância e Eficiência na Extração:** Filtro por categoria `MLA1055` (Celulares e Smartphones) + exclusão de palavras-chave de acessórios no transform; paginação fixa de 50 registros; multiget de 20 itens no `/items?ids=` com parâmetro `attributes=` para reduzir o payload; retry com *exponential backoff* e suporte a OAuth `client_credentials`.
- **Execução Local Reprodutível (`--dry-run`) e Validação SQL:** Permite rodar todo o pipeline sem GCP gerando arquivos Parquet locais e testa as 5 queries de `sql/business_queries.sql` em DuckDB em memória.

### Desafios Encontrados
- **Bloqueio `403 Forbidden` na API do Mercado Livre:** O endpoint `/sites/MLA/search` passou a exigir autenticação OAuth (`Authorization: Bearer`). Enquanto o token aguarda liberação no DevCenter, o modo `--mock` e as fixtures de contrato em `tests/fixtures/` executam o projeto na sua completude.
- **Limitação de `sold_quantity` em recursos públicos:** A documentação do Mercado Livre indica que `sold_quantity` em endpoints públicos é referencial e pode ser omitido sem o token do proprietário do anúncio. Por isso, registros `NULL` não são convertidos em zero, e a métrica da Q2 deve ser interpretada como uma estimativa baseada nos anúncios que expõem o campo.
- **Filtro `condition=new` e volume coletado:** Como o comportamento do parâmetro `condition=new` na busca pode variar, o `MeliTransformer` aplica um filtro defensivo `condition == "new"` após a coleta — o que pode reduzir o lote final abaixo de `max_records`.
- **Contaminação por acessórios na busca textual:** Buscas por `"Samsung Galaxy S24"` retornam capas e películas; mitigado com o filtro de categoria `MLA1055`, lista configurável `exclude_keywords` e inclusão da mediana na Q3.

### Oportunidades de Melhoria
- **Execução com dados reais da API:** Assim que as credenciais OAuth forem liberadas, rodar `python main.py` com `data_source='MELI_API'`, validar o campo `rate` de `/currency_conversions` em chamada real e atualizar a Seção 6 com resultados reais.
- **Orquestração na nuvem:** Agendar o container Docker via **Cloud Run Jobs + Cloud Scheduler** ou **Apache Airflow**, com segredos no **Google Secret Manager**.
- **Histórico temporal (Snapshots particionados):** Evoluir `fact_listings` para tabela particionada por `DATE(JOB_RUN)` (append-only por execução) para acompanhar séries históricas de preço em USD.
- **CI/CD:** Configurar GitHub Actions executando `pytest` (incluindo `test_sql.py`) e linters (`ruff`) a cada Pull Request.
- **Visualização Interativa (BI):** Conectar o Star Schema no BigQuery a um dashboard interativo no **Looker Studio** para exploração com filtros dinâmicos.

---

## 8. Autora

**Talitha Trovão**
- GitHub: [@trovaotalitha](https://github.com/trovaotalitha)
- LinkedIn: *[Talitha Trovão](https://www.linkedin.com/in/talitha-trov%C3%A3o/)*
- E-mail:  *[talitha.trovao@gmail.com](talitha.trovao@gmail.com)*