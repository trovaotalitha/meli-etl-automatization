import os
import sys
from pathlib import Path

# Garante importação dos módulos de src/ ao executar python scripts/report.py
ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

import matplotlib.pyplot as plt
import pandas as pd
import seaborn as sns
from dotenv import load_dotenv
from google.api_core.exceptions import NotFound
from google.cloud import bigquery

from src.utils.config_loader import load_config

# Paleta visual alinhada ao documento executivo
NAVY = "#1B2A4A"
GOLD = "#F5C400"
TEAL = "#0D9488"
SLATE = "#64748B"
LIGHT_BG = "#F8FAFC"


def fetch_listings_data(project_id: str, dataset_id: str) -> pd.DataFrame:
    """Consulta a view vw_looker_listings no BigQuery (com fallback para Star Schema)."""
    client = bigquery.Client(project=project_id)

    view_query = f"SELECT * FROM `{project_id}.{dataset_id}.vw_looker_listings`"
    try:
        return client.query(view_query).to_dataframe()
    except NotFound:
        fallback_query = f"""
        SELECT
          f.item_id,
          i.title AS item_title,
          f.seller_id,
          COALESCE(s.seller_nickname, 'Desconhecido') AS seller_nickname,
          COALESCE(s.power_seller_status, 'Sem selo') AS power_seller_status,
          sh.mode AS shipping_mode,
          sh.logistic_type,
          sh.free_shipping,
          sh.store_pick_up,
          f.price_usd,
          f.sold_quantity,
          f.has_warranty,
          CASE WHEN f.has_warranty THEN 'Com Garantia' ELSE 'Sem Garantia' END AS warranty_label,
          CASE WHEN sh.free_shipping THEN 'Frete Grátis' ELSE 'Frete Pago' END AS free_shipping_label
        FROM `{project_id}.{dataset_id}.fact_listings` AS f
        LEFT JOIN `{project_id}.{dataset_id}.dim_items` AS i ON f.item_id = i.item_id
        LEFT JOIN `{project_id}.{dataset_id}.dim_sellers` AS s ON f.seller_id = s.seller_id
        LEFT JOIN `{project_id}.{dataset_id}.dim_shipping` AS sh ON f.shipping_id = sh.shipping_id
        """
        return client.query(fallback_query).to_dataframe()


def compute_business_metrics(df: pd.DataFrame) -> dict[str, pd.DataFrame]:
    """Calcula as respostas para as 5 perguntas de negócio do desafio."""
    # 1. Vendedores com múltiplas publicações
    q1_sellers = (
        df.dropna(subset=["seller_id"])
        .groupby(["seller_id", "seller_nickname", "power_seller_status"], as_index=False)
        .agg(
            total_listings=("item_id", "nunique"),
            total_sold=("sold_quantity", "sum"),
        )
        .query("total_listings > 1")
        .sort_values(by=["total_listings", "total_sold"], ascending=False)
    )

    # 2. Média de vendas por vendedor
    sales_per_seller = (
        df.dropna(subset=["seller_id"])
        .groupby("seller_id", as_index=False)["sold_quantity"]
        .sum()
    )
    q2_avg_sales = pd.DataFrame(
        [
            {
                "Total de Vendedores": int(sales_per_seller["seller_id"].nunique()),
                "Unidades Vendidas (Total)": int(sales_per_seller["sold_quantity"].sum()),
                "Média de Vendas por Seller": round(float(sales_per_seller["sold_quantity"].mean()), 2),
            }
        ]
    )

    # 3. Preço médio em dólares (USD)
    valid_prices = df["price_usd"].dropna()
    q3_prices = pd.DataFrame(
        [
            {
                "Total de Anúncios": int(len(valid_prices)),
                "Preço Médio (USD)": f"$ {valid_prices.mean():,.2f}",
                "Mediana (USD)": f"$ {valid_prices.median():,.2f}",
                "Preço Mínimo (USD)": f"$ {valid_prices.min():,.2f}",
                "Preço Máximo (USD)": f"$ {valid_prices.max():,.2f}",
            }
        ]
    )

    # 4. Percentagem de artigos com garantia
    total_items = len(df)
    with_warranty = int(df["has_warranty"].fillna(False).sum())
    without_warranty = total_items - with_warranty
    q4_warranty = pd.DataFrame(
        [
            {
                "Status da Garantia": "Com Garantia",
                "Quantidade": with_warranty,
                "Percentual (%)": round((with_warranty / total_items) * 100, 2) if total_items else 0.0,
            },
            {
                "Status da Garantia": "Sem Garantia",
                "Quantidade": without_warranty,
                "Percentual (%)": round((without_warranty / total_items) * 100, 2) if total_items else 0.0,
            },
        ]
    )

    # 5. Métodos de envio (Shipping)
    q5_shipping = (
        df.groupby(["shipping_mode", "logistic_type", "free_shipping", "store_pick_up"], as_index=False)
        .agg(total_listings=("item_id", "nunique"))
        .sort_values(by="total_listings", ascending=False)
    )
    q5_shipping["pct_listings"] = (
        (q5_shipping["total_listings"] / q5_shipping["total_listings"].sum()) * 100
    ).round(2)

    return {
        "q1": q1_sellers,
        "q2": q2_avg_sales,
        "q3": q3_prices,
        "q4": q4_warranty,
        "q5": q5_shipping,
    }


def generate_dashboard_image(df: pd.DataFrame, metrics: dict[str, pd.DataFrame], output_path: Path) -> None:
    """Gera painel visual 2x2 e salva em PNG para exibição no README.md."""
    sns.set_theme(style="whitegrid")
    fig, axes = plt.subplots(2, 2, figsize=(15, 10), facecolor=LIGHT_BG)
    fig.suptitle(
        "Análise Competitiva Mercado Livre (MLA) — Resultados Consolidados",
        fontsize=16,
        fontweight="bold",
        color=NAVY,
        y=0.97,
    )

    # Gráfico 1: Top 8 Vendedores com Múltiplas Publicações
    ax1 = axes[0, 0]
    top_sellers = metrics["q1"].head(8).iloc[::-1]
    bars1 = ax1.barh(top_sellers["seller_nickname"], top_sellers["total_listings"], color=NAVY)
    ax1.set_title("1. Top Vendedores com Múltiplas Publicações", fontsize=12, fontweight="bold", color=NAVY)
    ax1.set_xlabel("Quantidade de Anúncios")
    ax1.bar_label(bars1, padding=4, fontsize=9, fontweight="bold", color=NAVY)
    ax1.set_xlim(0, top_sellers["total_listings"].max() * 1.18)
    sns.despine(ax=ax1, top=True, right=True)

    # Gráfico 2: Distribuição de Preços em USD
    ax2 = axes[0, 1]
    prices = df["price_usd"].dropna()
    mean_price = prices.mean()
    sns.histplot(prices, bins=18, kde=True, color=TEAL, ax=ax2, edgecolor="white")
    ax2.axvline(mean_price, color=NAVY, linestyle="--", linewidth=2, label=f"Média: US$ {mean_price:,.2f}")
    ax2.set_title("3. Distribuição de Preços em Dólares (USD)", fontsize=12, fontweight="bold", color=NAVY)
    ax2.set_xlabel("Preço (USD)")
    ax2.set_ylabel("Qtd. Publicações")
    ax2.legend(frameon=True, facecolor="white")
    sns.despine(ax=ax2, top=True, right=True)

    # Gráfico 3: Percentual de Artigos com Garantia (Donut)
    ax3 = axes[1, 0]
    q4 = metrics["q4"]
    wedges, texts, autotexts = ax3.pie(
        q4["Quantidade"],
        labels=q4["Status da Garantia"],
        autopct="%1.1f%%",
        startangle=140,
        colors=[GOLD, SLATE],
        pctdistance=0.78,
        wedgeprops={"width": 0.42, "edgecolor": "white", "linewidth": 2},
        textprops={"fontsize": 10, "fontweight": "bold", "color": NAVY},
    )
    for autotext in autotexts:
        autotext.set_color(NAVY)
    ax3.set_title("4. Cobertura de Garantia nos Anúncios", fontsize=12, fontweight="bold", color=NAVY)

    # Gráfico 4: Métodos Logísticos e Frete Grátis
    ax4 = axes[1, 1]
    ship_summary = (
        df.groupby(["logistic_type", "free_shipping_label"], as_index=False)
        .agg(total=("item_id", "nunique"))
        .sort_values(by="total", ascending=False)
    )
    sns.barplot(
        data=ship_summary,
        x="logistic_type",
        y="total",
        hue="free_shipping_label",
        palette={"Frete Grátis": TEAL, "Frete Pago": SLATE},
        ax=ax4,
    )
    for container in ax4.containers:
        ax4.bar_label(container, padding=3, fontsize=9, fontweight="bold", color=NAVY)
    ax4.set_title("5. Métodos de Envio (Tipo Logístico x Frete)", fontsize=12, fontweight="bold", color=NAVY)
    ax4.set_xlabel("Tipo Logístico")
    ax4.set_ylabel("Qtd. Publicações")
    ax4.legend(title="Modalidade", frameon=True, facecolor="white")
    sns.despine(ax=ax4, top=True, right=True)

    plt.tight_layout(rect=[0, 0.02, 1, 0.94])
    output_path.parent.mkdir(parents=True, exist_ok=True)
    plt.savefig(output_path, dpi=300)
    plt.close(fig)


def print_markdown_report(metrics: dict[str, pd.DataFrame]) -> None:
    """Imprime as tabelas prontas em Markdown para colar no README.md."""
    print("\n" + "=" * 72)
    print("RESULTADOS FORMATADOS EM MARKDOWN (PRONTOS PARA COLAR NO README.MD)")
    print("=" * 72)

    print("\n#### 1. Top 10 Vendedores com Múltiplas Publicações\n")
    print(metrics["q1"].head(10).to_markdown(index=False))

    print("\n#### 2. Média de Vendas por Vendedor (Seller)\n")
    print(metrics["q2"].to_markdown(index=False))

    print("\n#### 3. Preço Médio em Dólares (USD)\n")
    print(metrics["q3"].to_markdown(index=False))

    print("\n#### 4. Percentagem de Artigos com Garantia\n")
    print(metrics["q4"].to_markdown(index=False))

    print("\n#### 5. Métodos de Envio (Shipping)\n")
    print(metrics["q5"].to_markdown(index=False))
    print("\n" + "=" * 72)


def main() -> None:
    load_dotenv()
    config = load_config()

    project_id = os.getenv("GCP_PROJECT_ID")
    if not project_id:
        raise EnvironmentError("Variável GCP_PROJECT_ID não configurada no .env.")

    dataset_id = config["bigquery"]["dataset_id"]
    output_image = ROOT_DIR / "docs" / "images" / "resultados_etl.png"

    df = fetch_listings_data(project_id=project_id, dataset_id=dataset_id)
    if df.empty:
        print("Nenhum dado encontrado no BigQuery. Execute 'python main.py' primeiro.")
        return

    metrics = compute_business_metrics(df)
    generate_dashboard_image(df, metrics, output_image)
    print_markdown_report(metrics)
    print(f"\nGráfico salvo com sucesso em: {output_image}")


if __name__ == "__main__":
    main()