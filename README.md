# Mercado Livre ETL Automation (MLA — Samsung Galaxy)

Pipeline **ETL automatizado em Python (Pandas)** que consome as APIs do **Mercado Livre Argentina (`MLA`)**, modela os dados em **Star Schema** e realiza carga **idempotente no Google BigQuery** para análise competitiva de publicações de aparelhos *Samsung Galaxy* (produtos novos).

> **Visão Executiva:** Para uma apresentação orientada a negócio e impacto do projeto, abra [`docs/index.html`](docs/index.html) no navegador ou consulte o roteiro em [`docs/source.txt`](docs/source.txt).

> **Observação sobre a Origem dos Dados (Mock vs. API Real):** A API do mercado livre tem resposta `403`em requisições sem autenticação ativa. Enquanto o acesso ao `MELI_ACCESS_TOKEN` permanece pendente de liberação no DevCenter, o pipeline suporta a flag `USE_MOCK_DATA=true` no `.env` (devidamente sinalizada em comentários no código). Nesse modo, o módulo `src/utils/mock_data.py` gera uma massa sintética realista e reprodutível no **mesmo contrato JSON dos 4 endpoints oficiais**, passando por **100% do fluxo real de Transformação (Pandas), validação de integridade, carga idempotente no BigQuery e visualização no README.md usando matplotlib**. Assim que o token estiver disponível, basta alterar para `USE_MOCK_DATA=false`.

---

## 1. Arquitetura da Solução

```text
+-----------------------------------+      +-----------------------------+      +-------------------------------+
|  Fonte de Dados (Extract)         |      |    Python ETL (Pandas)      |      |       Google BigQuery         |
|  • API Mercado Livre              | ---> | 1. Extract (pag. 50, batch  | ---> | 1. Staging Tables (TRUNCATE)  |
|    (/search, /items, /currencies, |      |    multiget 20, retry)      |      | 2. MERGE Idempotente (Upsert) |
|     /currency_conversions)        |      |    OU Mock Generator        |      | 3. Star Schema Final          |
|  • OU Mock Data (USE_MOCK_DATA)   |      | 2. Transform (Star Schema,  |      |    (1 Fato + 4 Dimensões)     |
+-----------------------------------+      |    USD, validação de FKs)   |      +-------------------------------+
                                           +-----------------------------+
```

### Estrutura do Repositório

```text
meli-etl-automatization/
├── config/
│   └── config.yaml                  # Parâmetros da API, busca, paginação e BigQuery
├── docs/
│   ├── images/
│   │   └── resultados_etl.png       # Painel gráfico gerado pelo relatório analítico Python
│   ├── index.html                   # Documento executivo visual (apresentação)
│   └── source.txt                   # Resumo executivo e roteiro de apresentação
├── scripts/
│   └── report.py                    # Visão analítica em Python (BigQuery -> gráficos e tabelas MD)
├── sql/
│   ├── ddl.sql                      # DDL de criação do dataset e tabelas (BigQuery)
│   └── business_queries.sql         # Queries SQL para as 5 perguntas de negócio
├── src/
│   ├── schemas/
│   │   └── bq_schemas.py            # Definição explícita de schemas e PKs do BigQuery
│   ├── services/
│   │   ├── extract.py               # Classe MeliExtractor (HTTP, paginação e multiget)
│   │   ├── transform.py             # Classe MeliTransformer (Pandas + integridade)
│   │   └── load.py                  # Classe BigQueryLoader (Staging + MERGE)
│   └── utils/
│       ├── config_loader.py         # Leitura do config.yaml
│       ├── http_client.py           # Sessão HTTP com retry/backoff exponencial
│       ├── mock_data.py             # Gerador de massa simulada (flag USE_MOCK_DATA)
│       └── transform_helpers.py     # Extração de garantia e hash de envio (MD5)
├── tests/                           # Suíte de testes unitários (99% de cobertura)
│   ├── conftest.py                  # Fixtures compartilhadas do Pytest
│   ├── test_extract.py              # Testes da camada de extração e multiget
│   ├── test_transform.py            # Testes de modelagem Star Schema e integridade
│   ├── test_load.py                 # Testes de carga em staging e MERGE
│   ├── test_utils.py                # Testes das funções utilitárias puras
│   └── test_main.py                 # Testes da orquestração do pipeline
├── .dockerignore                    # Arquivos ignorados no build da imagem Docker
├── .env.example                     # Modelo de variáveis de ambiente (sem credenciais)
├── .gitignore                       # Regras de arquivos ignorados pelo Git
├── docker-compose.yml               # Orquestração dos containers (ETL e perfil de testes)
├── Dockerfile                       # Imagem Python 3.11-slim para execução portátil
├── main.py                          # Orquestrador do pipeline (gera JOB_RUN único)
├── requirements.txt                 # Dependências do projeto
└── README.md                        # Documentação técnica e guia de execução

---

## 2. Modelo de Dados (Star Schema)

Todas as tabelas incluem o campo obrigatório **`JOB_RUN` (`DATETIME`)**, preenchido com a mesma data e hora (UTC) para todos os registros gerados em uma mesma execução do ETL.

### `fact_listings` (Tabela Fato)
| Campo | Tipo | Modo | Descrição |
| :--- | :--- | :--- | :--- |
| `item_id` | `STRING` | `REQUIRED` | PK da publicação e FK para `dim_items` |
| `seller_id` | `INT64` | `NULLABLE` | FK para `dim_sellers` |
| `shipping_id` | `STRING` | `REQUIRED` | FK para `dim_shipping` |
| `currency_id` | `STRING` | `REQUIRED` | FK para `dim_currencies` |
| `price_local` | `FLOAT64` | `NULLABLE` | Preço original na moeda da publicação |
| `price_usd` | `FLOAT64` | `NULLABLE` | Preço convertido para dólares americanos (USD) |
| `exchange_rate` | `FLOAT64` | `NULLABLE` | Taxa de câmbio aplicada (`/currency_conversions`) |
| `sold_quantity` | `INT64` | `NULLABLE` | Quantidade vendida reportada pela API |
| `available_quantity` | `INT64` | `NULLABLE` | Quantidade disponível em estoque |
| `has_warranty` | `BOOL` | `NULLABLE` | Flag indicando se o item possui garantia válida |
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
- Python 3.10+
- Conta no Google Cloud Platform com BigQuery ativado e uma Service Account com as roles **BigQuery Data Editor** e **BigQuery Job User**
- Access Token OAuth do Mercado Livre Developers *(opcional caso utilize o modo `USE_MOCK_DATA=true`)*

### Passo a passo

1. **Clone o repositório e acesse a pasta:**
   ```bash
   git clone <url-do-repositorio>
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
   pip install -r requirements.txt
   ```

4. **Configure as variáveis de ambiente:**
   Copie `.env.example` para `.env` e preencha suas credenciais (nunca versione o `.env` nem chaves JSON):
   ```env
   # Defina como "true" para rodar com massa simulada (sem depender do token OAuth)
   # ou "false" para consumir diretamente as APIs reais do Mercado Livre
   USE_MOCK_DATA=true

   MELI_ACCESS_TOKEN=APP_USR-seu-token-aqui
   GCP_PROJECT_ID=seu-projeto-gcp
   GOOGLE_APPLICATION_CREDENTIALS=./secrets/gcp-key.json
   ```

   **Modos de Execução (`USE_MOCK_DATA`):**
  - `USE_MOCK_DATA=true`: substitui apenas a etapa de extração HTTP pelo gerador determinístico (`seed=42`) em `src/utils/mock_data.py`, produzindo volumetria variada (múltiplos modelos *Samsung Galaxy*, vendedores com diferentes níveis de reputação, moedas `ARS`/`USD`, garantias e perfis logísticos) para validar o BigQuery, as queries SQL e os relatórios analíticos.
  - `USE_MOCK_DATA=false`: executa o `MeliExtractor` contra os 4 endpoints reais da API do Mercado Livre utilizando `MELI_ACCESS_TOKEN`.

5. **Ajuste os parâmetros de busca (opcional):**
   Edite `config/config.yaml` para alterar o modelo (`search_query`), limite de registros (`max_records`) ou dataset do BigQuery.

6. **Execute o pipeline ETL:**
   ```bash
   python main.py
   ```

7. **Execute a suíte de testes unitários e cobertura:**
   ```bash
   python -m pytest --cov=src --cov=main --cov-report=term-missing
   ```
   > Resultado atual: **99% de cobertura total** (100% em todos os módulos de `src/`).

---

## 4. DDL — Criação das Tabelas no BigQuery

Disponível também em [`sql/ddl.sql`](sql/ddl.sql). Substitua `SEU_PROJETO_GCP` pelo ID do seu projeto.

```sql
CREATE SCHEMA IF NOT EXISTS `SEU_PROJETO_GCP.meli_etl`
OPTIONS (
  location = 'US',
  description = 'Dataset do desafio técnico ETL Mercado Livre Argentina (MLA)'
);

CREATE TABLE IF NOT EXISTS `SEU_PROJETO_GCP.meli_etl.dim_currencies` (
  currency_id STRING NOT NULL,
  description STRING,
  symbol STRING,
  decimal_places INT64,
  JOB_RUN DATETIME NOT NULL,
  PRIMARY KEY (currency_id) NOT ENFORCED
);

CREATE TABLE IF NOT EXISTS `SEU_PROJETO_GCP.meli_etl.dim_items` (
  item_id STRING NOT NULL,
  title STRING,
  condition STRING,
  warranty_description STRING,
  permalink STRING,
  JOB_RUN DATETIME NOT NULL,
  PRIMARY KEY (item_id) NOT ENFORCED
);

CREATE TABLE IF NOT EXISTS `SEU_PROJETO_GCP.meli_etl.dim_sellers` (
  seller_id INT64 NOT NULL,
  seller_nickname STRING,
  power_seller_status STRING,
  JOB_RUN DATETIME NOT NULL,
  PRIMARY KEY (seller_id) NOT ENFORCED
);

CREATE TABLE IF NOT EXISTS `SEU_PROJETO_GCP.meli_etl.dim_shipping` (
  shipping_id STRING NOT NULL,
  mode STRING,
  logistic_type STRING,
  free_shipping BOOL,
  store_pick_up BOOL,
  JOB_RUN DATETIME NOT NULL,
  PRIMARY KEY (shipping_id) NOT ENFORCED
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
  JOB_RUN DATETIME NOT NULL,
  PRIMARY KEY (item_id) NOT ENFORCED,
  FOREIGN KEY (item_id) REFERENCES `SEU_PROJETO_GCP.meli_etl.dim_items`(item_id) NOT ENFORCED,
  FOREIGN KEY (seller_id) REFERENCES `SEU_PROJETO_GCP.meli_etl.dim_sellers`(seller_id) NOT ENFORCED,
  FOREIGN KEY (shipping_id) REFERENCES `SEU_PROJETO_GCP.meli_etl.dim_shipping`(shipping_id) NOT ENFORCED,
  FOREIGN KEY (currency_id) REFERENCES `SEU_PROJETO_GCP.meli_etl.dim_currencies`(currency_id) NOT ENFORCED
);
```

---

## 5. Queries de Negócio (BigQuery)

Disponíveis também em [`sql/business_queries.sql`](sql/business_queries.sql).

### 1. Existe algum vendedor com múltiplas publicações? Em caso afirmativo, com quantas?
```sql
SELECT
  s.seller_id,
  s.seller_nickname,
  COUNT(DISTINCT f.item_id) AS total_listings
FROM `SEU_PROJETO_GCP.meli_etl.fact_listings` AS f
INNER JOIN `SEU_PROJETO_GCP.meli_etl.dim_sellers` AS s
  ON f.seller_id = s.seller_id
GROUP BY s.seller_id, s.seller_nickname
HAVING COUNT(DISTINCT f.item_id) > 1
ORDER BY total_listings DESC;
```

### 2. Qual é a média de vendas por vendedor (seller)?
```sql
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
```

### 3. Qual é o preço médio em dólares?
```sql
SELECT
  COUNT(item_id) AS total_items,
  ROUND(AVG(price_usd), 2) AS avg_price_usd,
  ROUND(MIN(price_usd), 2) AS min_price_usd,
  ROUND(MAX(price_usd), 2) AS max_price_usd
FROM `SEU_PROJETO_GCP.meli_etl.fact_listings`
WHERE price_usd IS NOT NULL;
```

### 4. Qual é a percentagem de artigos com garantia?
```sql
SELECT
  COUNT(*) AS total_items,
  COUNTIF(has_warranty IS TRUE) AS items_with_warranty,
  COUNTIF(has_warranty IS FALSE) AS items_without_warranty,
  ROUND(SAFE_DIVIDE(COUNTIF(has_warranty IS TRUE), COUNT(*)) * 100, 2) AS pct_with_warranty
FROM `SEU_PROJETO_GCP.meli_etl.fact_listings`;
```

### 5. Quais são os métodos de envio (Shipping) que oferecem?
```sql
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
GROUP BY sh.mode, sh.logistic_type, sh.free_shipping, sh.store_pick_up
ORDER BY total_listings DESC;
```

---

## 6. Resultados Consolidados (Visão Analítica Python)

Além das consultas SQL no BigQuery e do painel interativo no Looker Studio, o script [`scripts/report.py`](scripts/report.py) consolida os indicadores das 5 perguntas de negócio diretamente em Python:

![Painel de Resultados Analíticos](docs/images/resultados_etl.png)

#### 1. Top 10 Vendedores com Múltiplas Publicações

|   seller_id | seller_nickname   | power_seller_status   |   total_listings |   total_sold |
|------------:|:------------------|:----------------------|-----------------:|-------------:|
|      100002 | TECH_STORE_AR_02  | platinum              |               40 |         3708 |
|      100003 | TECH_STORE_AR_03  | platinum              |               39 |         4081 |
|      100001 | TECH_STORE_AR_01  | platinum              |               36 |         3106 |
|      100005 | TECH_STORE_AR_05  | platinum              |               34 |         3766 |
|      100004 | TECH_STORE_AR_04  | platinum              |               31 |         2741 |
|      100011 | CELULARES_MLA_11  | gold                  |               30 |         1057 |
|      100008 | TECH_STORE_AR_08  | platinum              |               22 |         2445 |
|      100013 | CELULARES_MLA_13  | gold                  |               22 |          605 |
|      100007 | TECH_STORE_AR_07  | platinum              |               20 |         2228 |
|      100006 | TECH_STORE_AR_06  | platinum              |               20 |         2044 |

#### 2. Média de Vendas por Vendedor (Seller)

|   Total de Vendedores |   Unidades Vendidas (Total) |   Média de Vendas por Seller |
|----------------------:|----------------------------:|-----------------------------:|
|                    35 |                       30021 |                       857.74 |

#### 3. Preço Médio em Dólares (USD)

|   Total de Anúncios | Preço Médio (USD)   | Mediana (USD)   | Preço Mínimo (USD)   | Preço Máximo (USD)   |
|--------------------:|:--------------------|:----------------|:---------------------|:---------------------|
|                 500 | $ 1,197.87          | $ 1,177.95      | $ 825.24             | $ 1,648.65           |

#### 4. Percentagem de Artigos com Garantia

| Status da Garantia   |   Quantidade |   Percentual (%) |
|:---------------------|-------------:|-----------------:|
| Com Garantia         |          397 |             79.4 |
| Sem Garantia         |          103 |             20.6 |

#### 5. Métodos de Envio (Shipping)

| shipping_mode   | logistic_type   | free_shipping   | store_pick_up   |   total_listings |   pct_listings |
|:----------------|:----------------|:----------------|:----------------|-----------------:|---------------:|
| me2             | fulfillment     | True            | False           |              166 |           33.2 |
| me2             | cross_docking   | True            | False           |              118 |           23.6 |
| me2             | xd_drop_off     | True            | False           |               88 |           17.6 |
| me2             | drop_off        | True            | True            |               52 |           10.4 |
| me2             | drop_off        | False           | True            |               36 |            7.2 |
| me1             | default         | False           | False           |               24 |            4.8 |
| not_specified   | not_specified   | False           | True            |               16 |            3.2 |


---

### Decisões Técnicas, Desafios e Melhorias propostas

- **Star Schema no BigQuery:** Separação entre fatos e dimensões facilita consultas analíticas rápidas, agregações em SQL e extração direta para relatórios em Python.
- **Idempotência via Staging + `MERGE`:** Em vez de `APPEND` direto, os dados passam por tabelas de staging (`WRITE_TRUNCATE`) e sofrem `MERGE` por chave primária, garantindo que reexecuções nunca dupliquem registros.
- **Desacoplamento da Fonte via Feature Flag (`USE_MOCK_DATA`):** O desvio para dados simulados ocorre exclusivamente na camada de entrada (`main.py` → `src/utils/mock_data.py`), preservando o contrato JSON das APIs oficiais. Com isso, todas as regras de negócio, validações de integridade e a carga no BigQuery são exercitadas integralmente sem código paralelo.
- **Eficiência com Multiget (`/items?ids=`):** Agrupamento de até 20 itens por requisição, reduzindo em até **20x** o volume de chamadas HTTP ao endpoint `/items`.
- **Resiliência HTTP:** Uso de `urllib3.Retry` com *exponential backoff* para códigos transitórios (`429`, `5xx`).
- **Separação de Responsabilidades:** Classes de serviço (`src/services/`), funções puras (`src/utils/`) e definições de schema (`src/schemas/`) isoladas, viabilizando 99% de cobertura em testes unitários.

### Desafios Encontrados

- **Bloqueio `403 Forbidden` na API pública do Mercado Livre:** O endpoint `/sites/MLA/search` passou a exigir autenticação OAuth (`Authorization: Bearer`), bloqueando requisições abertas via CloudFront. Como a liberação do token no DevCenter ficou pendente durante o desenvolvimento (SLA de atendimento maios que o prazo de entrega deste projeto), foi implementado o modo opcional `USE_MOCK_DATA=true` (devidamente sinalizado em comentários no código) para garantir a validação ponta a ponta no BigQuery e volumetria adequada para responder às 5 perguntas de negócio, mantendo o `MeliExtractor` 100% pronto para produção.
- **Duplicatas em paginação dinâmica:** Como o marketplace muda em tempo real durante a paginação (`offset`), o mesmo item pode aparecer em páginas consecutivas. Resolvido com deduplicação por `item_id` no Pandas e `dict.fromkeys` antes do multiget.
- **Padronização de garantia:** A informação pode vir no campo `warranty` ou fragmentada em `sale_terms` (`WARRANTY_TYPE` / `WARRANTY_TIME`), além de textos negativos como `"Sin garantía"`. Implementado parser dedicado em `extract_warranty()`.
- **Restrições de campos na API:** Campos como `sold_quantity` podem ser omitidos para anúncios de terceiros dependendo do escopo do token. O pipeline aplica fallback seguro para evitar falhas de tipagem.

### Oportunidades de Melhoria

- **Ativação do fluxo em tempo real:** Assim que o token OAuth for liberado, alternar para `USE_MOCK_DATA=false` e implementar renovação automática via `refresh_token` armazenado no **Google Secret Manager**.
- **Orquestração na nuvem:** Empacotar em container Docker e agendar execuções diárias via **Cloud Run Jobs + Cloud Scheduler** ou **Apache Airflow**.
- **Histórico temporal (Snapshots / SCD Type 2):** Criar uma tabela fato particionada por `DATE(JOB_RUN)` para acompanhar a evolução histórica de preços em USD e estoque ao longo do tempo.
- **CI/CD:** Configurar GitHub Actions para executar `pytest` e linters (`ruff`/`black`) a cada Pull Request.
- **Visualização Interativa (BI):** Conectar as tabelas do BigQuery a um dashboard interativo no **Looker Studio** para exploração dinâmica com filtros em tempo real.

## 👩‍💻 Autora

**Talitha Trovão**
- **LinkedIn:** [Talitha Trovão](https://www.linkedin.com/in/talitha-trov%C3%A3o/)
- **GitHub:** [@trovaotalitha](https://github.com/trovaotalitha)
- **E-mail:** talitha.trovao@gmail.com