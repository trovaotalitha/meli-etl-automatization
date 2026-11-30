import argparse
import os
import sys
from pathlib import Path
from typing import Any, Dict, Optional, Sequence
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd
import seaborn as sns
from dotenv import load_dotenv
from tabulate import tabulate

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.utils.config_loader import load_config  # noqa: E402


def parse_args(argv: Optional[Sequence[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Gera relatório Markdown e painel visual a partir do Star Schema (BigQuery ou Parquet local)."
    )
    parser.add_argument(
        "--local",
        action="store_true",
        help="Lê os arquivos Parquet gerados por 'python main.py --dry-run' sem consultar o BigQuery.",
    )
    parser.add_argument(
        "--input-dir",
        default="output/dry_run",
        help="Diretório com os arquivos Parquet locais (usado com --local).",
    )
    parser.add_argument(
        "--source",
        choices=["MOCK", "MELI_API"],
        default=None,
        help="Filtra explicitamente pela origem dos dados (MOCK ou MELI_API).",
    )
    parser.add_argument(
        "--output-image",
        default="docs/images/resultados_etl.png",
        help="Caminho onde o painel PNG será salvo.",
    )
    return parser.parse_args(argv)


def fetch_listings_from_parquet(
    input_dir: str,
    data_source: Optional[str] = None,
) -> pd.DataFrame:
    """Carrega e faz o join do Star Schema a partir de arquivos Parquet locais."""
    base_dir = Path(input_dir)
    required_files = [
        "fact_listings.parquet",
        "dim_sellers.parquet",
        "dim_shipping.parquet",
        "dim_items.parquet",
    ]
    for filename in required_files:
        if not (base_dir / filename).exists():
            raise FileNotFoundError(
                f"Arquivo Parquet não encontrado: {base_dir / filename}. "
                "Execute 'python main.py --mock --dry-run' primeiro."
            )

    fact = pd.read_parquet(base_dir / "fact_listings.parquet")
    dim_sellers = pd.read_parquet(base_dir / "dim_sellers.parquet").drop(
        columns=["JOB_RUN"], errors="ignore"
    )
    dim_shipping = pd.read_parquet(base_dir / "dim_shipping.parquet").drop(
        columns=["JOB_RUN"], errors="ignore"
    )
    dim_items = pd.read_parquet(base_dir / "dim_items.parquet").drop(
        columns=["JOB_RUN"], errors="ignore"
    )

    if fact.empty:
        return fact

    if "is_active" in fact.columns:
        fact = fact[fact["is_active"] == True].copy()  # noqa: E712

    if data_source and "data_source" in fact.columns:
        fact = fact[fact["data_source"] == data_source].copy()

    if fact.empty:
        return fact

    if "JOB_RUN" in fact.columns:
        latest_job_run = fact["JOB_RUN"].max()
        fact = fact[fact["JOB_RUN"] == latest_job_run].copy()

    merged = (
        fact.merge(dim_items, on="item_id", how="left")
        .merge(dim_sellers, on="seller_id", how="left")
        .merge(dim_shipping, on="shipping_id", how="left")
    )
    return merged


def fetch_listings_from_bigquery(
    config: Dict[str, Any],
    data_source: Optional[str] = None,
) -> pd.DataFrame:
    """Consulta diretamente o Star Schema no BigQuery filtrado pelo último JOB_RUN ativo."""
    from google.cloud import bigquery

    project_id = os.getenv("GCP_PROJECT_ID")
    if not project_id:
        raise EnvironmentError("Variável de ambiente GCP_PROJECT_ID não definida.")

    dataset_id = config["bigquery"]["dataset_id"]
    location = config["bigquery"].get("location", "US")
    client = bigquery.Client(project=project_id)

    source_clause = "AND data_source = @data_source" if data_source else ""
    fact_source_clause = "AND f.data_source = @data_source" if data_source else ""

    query = f"""
    WITH latest_run AS (
      SELECT MAX(JOB_RUN) AS max_job_run
      FROM `{project_id}.{dataset_id}.fact_listings`
      WHERE is_active IS TRUE
      {source_clause}
    )
    SELECT
      f.item_id,
      i.title,
      f.seller_id,
      s.seller_nickname,
      s.power_seller_status,
      f.currency_id,
      f.price_local,
      f.price_usd,
      f.sold_quantity,
      f.available_quantity,
      f.has_warranty,
      i.warranty_description,
      sh.mode,
      sh.logistic_type,
      sh.free_shipping,
      sh.store_pick_up,
      f.data_source,
      f.JOB_RUN
    FROM `{project_id}.{dataset_id}.fact_listings` AS f
    CROSS JOIN latest_run AS lr
    LEFT JOIN `{project_id}.{dataset_id}.dim_items` AS i
      ON f.item_id = i.item_id
    LEFT JOIN `{project_id}.{dataset_id}.dim_sellers` AS s
      ON f.seller_id = s.seller_id
    LEFT JOIN `{project_id}.{dataset_id}.dim_shipping` AS sh
      ON f.shipping_id = sh.shipping_id
    WHERE f.JOB_RUN = lr.max_job_run
      AND f.is_active IS TRUE
      {fact_source_clause}
    """

    query_params = []
    if data_source:
        query_params.append(
            bigquery.ScalarQueryParameter("data_source", "STRING", data_source)
        )

    job_config = bigquery.QueryJobConfig(query_parameters=query_params)
    return client.query(query, job_config=job_config, location=location).to_dataframe()


def compute_business_metrics(df: pd.DataFrame) -> Dict[str, Any]:
    """Calcula as métricas das 5 perguntas de negócio respeitando NULL e garantia tri-state."""
    total_items = len(df)
    job_run = str(df["JOB_RUN"].max()) if ("JOB_RUN" in df.columns and not df.empty) else "N/A"
    data_sources = (
        sorted({str(v) for v in df["data_source"].dropna().unique()})
        if "data_source" in df.columns and not df.empty
        else ["DESCONHECIDA"]
    )

    if df.empty:
        return {
            "meta": {"total_items": 0, "job_run": job_run, "data_sources": data_sources},
            "q1_sellers": pd.DataFrame(columns=["seller_id", "seller_nickname", "total_listings"]),
            "q2_sales": pd.DataFrame(
                [
                    {
                        "sellers_with_reported_sales": 0,
                        "total_units_sold": 0,
                        "avg_sales_per_seller": None,
                        "listings_missing_sold_qty": 0,
                    }
                ]
            ),
            "q3_prices": pd.DataFrame(
                [
                    {
                        "total_items_with_price": 0,
                        "avg_price_usd": None,
                        "median_price_usd": None,
                        "min_price_usd": None,
                        "max_price_usd": None,
                        "items_without_price": 0,
                    }
                ]
            ),
            "q4_warranty": pd.DataFrame(
                columns=["Status Garantia", "Publicações", "% do Total", "% entre Conhecidos"]
            ),
            "q5_shipping": pd.DataFrame(
                columns=[
                    "mode",
                    "logistic_type",
                    "free_shipping",
                    "store_pick_up",
                    "total_listings",
                    "pct_listings",
                ]
            ),
        }

    # Q1: Vendedores com múltiplas publicações
    q1_sellers = (
        df.dropna(subset=["seller_id"])
        .groupby(["seller_id", "seller_nickname"], dropna=False)["item_id"]
        .nunique()
        .reset_index(name="total_listings")
    )
    q1_sellers = (
        q1_sellers[q1_sellers["total_listings"] > 1]
        .sort_values("total_listings", ascending=False)
        .reset_index(drop=True)
    )

    # Q2: Média de vendas por seller (excluindo NULL em sold_quantity)
    valid_sales_df = df.dropna(subset=["seller_id", "sold_quantity"]).copy()
    listings_missing_sold_qty = int(df["sold_quantity"].isna().sum())
    if not valid_sales_df.empty:
        sales_per_seller = valid_sales_df.groupby("seller_id")["sold_quantity"].sum()
        q2_sales = pd.DataFrame(
            [
                {
                    "sellers_with_reported_sales": int(len(sales_per_seller)),
                    "total_units_sold": int(sales_per_seller.sum()),
                    "avg_sales_per_seller": round(float(sales_per_seller.mean()), 2),
                    "listings_missing_sold_qty": listings_missing_sold_qty,
                }
            ]
        )
    else:
        q2_sales = pd.DataFrame(
            [
                {
                    "sellers_with_reported_sales": 0,
                    "total_units_sold": 0,
                    "avg_sales_per_seller": None,
                    "listings_missing_sold_qty": listings_missing_sold_qty,
                }
            ]
        )

    # Q3: Preço médio e mediana em USD (excluindo NULL)
    valid_prices = pd.to_numeric(df["price_usd"], errors="coerce").dropna()
    items_without_price = int(total_items - len(valid_prices))
    if not valid_prices.empty:
        q3_prices = pd.DataFrame(
            [
                {
                    "total_items_with_price": int(len(valid_prices)),
                    "avg_price_usd": round(float(valid_prices.mean()), 2),
                    "median_price_usd": round(float(valid_prices.median()), 2),
                    "min_price_usd": round(float(valid_prices.min()), 2),
                    "max_price_usd": round(float(valid_prices.max()), 2),
                    "items_without_price": items_without_price,
                }
            ]
        )
    else:
        q3_prices = pd.DataFrame(
            [
                {
                    "total_items_with_price": 0,
                    "avg_price_usd": None,
                    "median_price_usd": None,
                    "min_price_usd": None,
                    "max_price_usd": None,
                    "items_without_price": items_without_price,
                }
            ]
        )

    # Q4: Percentual de garantia (tri-state: True, False, NULL)
    warranty_col = df["has_warranty"]
    with_warranty = int(warranty_col.apply(lambda v: v is True).sum())
    without_warranty = int(warranty_col.apply(lambda v: v is False).sum())
    unknown_warranty = int(warranty_col.isna().sum())
    known_total = with_warranty + without_warranty

    def _pct(num: int, den: int) -> Optional[float]:
        return round((num / den) * 100, 2) if den > 0 else None

    q4_warranty = pd.DataFrame(
        [
            {
                "Status Garantia": "Com Garantia",
                "Publicações": with_warranty,
                "% do Total": _pct(with_warranty, total_items),
                "% entre Conhecidos": _pct(with_warranty, known_total),
            },
            {
                "Status Garantia": "Sem Garantia (explícito)",
                "Publicações": without_warranty,
                "% do Total": _pct(without_warranty, total_items),
                "% entre Conhecidos": _pct(without_warranty, known_total),
            },
            {
                "Status Garantia": "Não Informado (NULL)",
                "Publicações": unknown_warranty,
                "% do Total": _pct(unknown_warranty, total_items),
                "% entre Conhecidos": None,
            },
        ]
    )

    # Q5: Métodos de envio
    q5_shipping = (
        df.groupby(
            ["mode", "logistic_type", "free_shipping", "store_pick_up"],
            dropna=False,
        )["item_id"]
        .count()
        .reset_index(name="total_listings")
        .sort_values("total_listings", ascending=False)
        .reset_index(drop=True)
    )
    q5_shipping["pct_listings"] = (
        (q5_shipping["total_listings"] / total_items) * 100
    ).round(2)

    return {
        "meta": {
            "total_items": total_items,
            "job_run": job_run,
            "data_sources": data_sources,
        },
        "q1_sellers": q1_sellers,
        "q2_sales": q2_sales,
        "q3_prices": q3_prices,
        "q4_warranty": q4_warranty,
        "q5_shipping": q5_shipping,
    }


def generate_dashboard_image(
    df: pd.DataFrame,
    metrics: Dict[str, Any],
    output_path: str = "docs/images/resultados_etl.png",
) -> Path:
    """Gera o painel gráfico 2x2 com resumo das 5 perguntas (incluindo Q2 no cabeçalho)."""
    sns.set_theme(style="whitegrid")
    fig, axes = plt.subplots(2, 2, figsize=(15, 10))

    meta = metrics["meta"]
    sources_label = ", ".join(meta["data_sources"])
    is_mock = "MOCK" in meta["data_sources"]
    source_tag = (
        f"FONTE: {sources_label} (DADOS SIMULADOS)"
        if is_mock
        else f"FONTE: {sources_label}"
    )

    q2_row = metrics["q2_sales"].iloc[0]
    q3_row = metrics["q3_prices"].iloc[0]
    q4_df = metrics["q4_warranty"]
    known_warranty_pct = (
        q4_df.loc[q4_df["Status Garantia"] == "Com Garantia", "% entre Conhecidos"].iloc[0]
        if not q4_df.empty
        else None
    )

    avg_sales_txt = (
        f"{q2_row['avg_sales_per_seller']:.2f}"
        if pd.notna(q2_row["avg_sales_per_seller"])
        else "N/A"
    )
    avg_price_txt = (
        f"US$ {q3_row['avg_price_usd']:,.2f}"
        if pd.notna(q3_row["avg_price_usd"])
        else "N/A"
    )
    median_price_txt = (
        f"US$ {q3_row['median_price_usd']:,.2f}"
        if pd.notna(q3_row["median_price_usd"])
        else "N/A"
    )
    warranty_txt = f"{known_warranty_pct:.1f}%" if pd.notna(known_warranty_pct) else "N/A"

    fig.suptitle(
        f"Mercado Livre Argentina (MLA) — Samsung Galaxy S24 | {source_tag}",
        fontsize=15,
        fontweight="bold",
        color="#1b2a4a",
        y=0.98,
    )
    fig.text(
        0.5,
        0.935,
        (
            f"JOB_RUN: {meta['job_run']}  |  Anúncios: {meta['total_items']}  |  "
            f"Q2 Média Vendas/Seller: {avg_sales_txt}  |  "
            f"Q3 Preço Médio / Mediana: {avg_price_txt} / {median_price_txt}  |  "
            f"Q4 Garantia (conhecidos): {warranty_txt}"
        ),
        ha="center",
        fontsize=10.5,
        color="#334155",
        bbox={"boxstyle": "round,pad=0.4", "facecolor": "#f1f5f9", "edgecolor": "#cbd5e1"},
    )

    # 1. Q1: Top 8 vendedores com múltiplas publicações
    ax1 = axes[0, 0]
    top_sellers = metrics["q1_sellers"].head(8)
    if not top_sellers.empty:
        labels = top_sellers["seller_nickname"].fillna(
            top_sellers["seller_id"].astype(str)
        )
        bars = ax1.barh(labels[::-1], top_sellers["total_listings"][::-1], color="#1b2a4a")
        max_listings = int(top_sellers["total_listings"].max())
        ax1.set_xlim(0, max(max_listings * 1.18, 1))
        for bar in bars:
            width = bar.get_width()
            ax1.text(
                width + max(max_listings * 0.02, 0.1),
                bar.get_y() + bar.get_height() / 2,
                f"{int(width)}",
                va="center",
                fontsize=9,
            )
    else:
        ax1.text(
            0.5,
            0.5,
            "Sem vendedores com múltiplas publicações",
            ha="center",
            va="center",
            color="#64748b",
            transform=ax1.transAxes,
        )
    ax1.set_title("Q1. Top Vendedores com Múltiplas Publicações", fontweight="bold")
    ax1.set_xlabel("Quantidade de Publicações")

    # 2. Q3: Distribuição de Preços em USD (Média e Mediana)
    ax2 = axes[0, 1]
    valid_prices = (
        pd.to_numeric(df["price_usd"], errors="coerce").dropna()
        if "price_usd" in df.columns
        else pd.Series(dtype=float)
    )
    if not valid_prices.empty:
        sns.histplot(valid_prices, bins=18, kde=True, color="#2563eb", ax=ax2)
        mean_val = float(valid_prices.mean())
        median_val = float(valid_prices.median())
        ax2.axvline(
            mean_val,
            color="#dc2626",
            linestyle="--",
            linewidth=2,
            label=f"Média: US$ {mean_val:,.2f}",
        )
        ax2.axvline(
            median_val,
            color="#16a34a",
            linestyle="-.",
            linewidth=2,
            label=f"Mediana: US$ {median_val:,.2f}",
        )
        ax2.legend()
    else:
        ax2.text(
            0.5,
            0.5,
            "Sem preços válidos em USD",
            ha="center",
            va="center",
            color="#64748b",
            transform=ax2.transAxes,
        )
    ax2.set_title("Q3. Distribuição de Preços em Dólares (USD)", fontweight="bold")
    ax2.set_xlabel("Preço (USD)")
    ax2.set_ylabel("Frequência")

    # 3. Q4: Garantia Tri-State
    ax3 = axes[1, 0]
    if not q4_df.empty and q4_df["Publicações"].sum() > 0:
        colors = ["#16a34a", "#dc2626", "#94a3b8"]
        bars = ax3.bar(q4_df["Status Garantia"], q4_df["Publicações"], color=colors)
        max_w = int(q4_df["Publicações"].max())
        ax3.set_ylim(0, max(max_w * 1.2, 1))
        for bar, pct in zip(bars, q4_df["% do Total"]):
            height = bar.get_height()
            pct_str = f" ({pct:.1f}%)" if pd.notna(pct) else ""
            ax3.text(
                bar.get_x() + bar.get_width() / 2,
                height + max(max_w * 0.02, 0.2),
                f"{int(height)}{pct_str}",
                ha="center",
                fontsize=9,
            )
    else:
        ax3.text(
            0.5,
            0.5,
            "Sem dados de garantia",
            ha="center",
            va="center",
            color="#64748b",
            transform=ax3.transAxes,
        )
    ax3.set_title("Q4. Cobertura de Garantia (Tri-State)", fontweight="bold")
    ax3.set_ylabel("Quantidade de Publicações")

    # 4. Q5: Métodos de Envio
    ax4 = axes[1, 1]
    top_shipping = metrics["q5_shipping"].head(6).copy()
    if not top_shipping.empty:
        top_shipping["label"] = (
            top_shipping["logistic_type"].astype(str)
            + " | "
            + top_shipping["free_shipping"].map(
                {True: "Frete Grátis", False: "Frete Pago"}
            ).fillna("N/A")
        )
        bars = ax4.barh(
            top_shipping["label"][::-1],
            top_shipping["total_listings"][::-1],
            color="#d97706",
        )
        max_ship = int(top_shipping["total_listings"].max())
        ax4.set_xlim(0, max(max_ship * 1.22, 1))
        for bar, pct in zip(bars, top_shipping["pct_listings"][::-1]):
            width = bar.get_width()
            ax4.text(
                width + max(max_ship * 0.02, 0.1),
                bar.get_y() + bar.get_height() / 2,
                f"{int(width)} ({pct:.1f}%)",
                va="center",
                fontsize=9,
            )
    else:
        ax4.text(
            0.5,
            0.5,
            "Sem dados de envio",
            ha="center",
            va="center",
            color="#64748b",
            transform=ax4.transAxes,
        )
    ax4.set_title("Q5. Métodos de Envio Oferecidos", fontweight="bold")
    ax4.set_xlabel("Quantidade de Publicações")

    plt.tight_layout(rect=[0, 0, 1, 0.90])

    out_file = Path(output_path)
    out_file.parent.mkdir(parents=True, exist_ok=True)
    plt.savefig(out_file, dpi=150, bbox_inches="tight")
    plt.close(fig)
    return out_file


def format_markdown_report(metrics: Dict[str, Any]) -> str:
    """Formata as 5 respostas de negócio em tabelas Markdown prontas para o README."""
    meta = metrics["meta"]
    sources = ", ".join(meta["data_sources"])
    banner = (
        f"> **Origem dos resultados:** `{sources}` | **JOB_RUN:** `{meta['job_run']}` | "
        f"**Total de publicações analisadas:** `{meta['total_items']}`"
    )
    if "MOCK" in meta["data_sources"]:
        banner += "\n> ⚠️ *Atenção: resultados abaixo gerados a partir do modo simulado (`--mock`, `seed=42`).*"

    sections = [
        banner,
        "### Q1. Top 10 Vendedores com Múltiplas Publicações\n"
        + tabulate(metrics["q1_sellers"].head(10), headers="keys", tablefmt="github", showindex=False),
        "### Q2. Média de Vendas por Vendedor (apenas anúncios com `sold_quantity` reportado)\n"
        + tabulate(metrics["q2_sales"], headers="keys", tablefmt="github", showindex=False),
        "### Q3. Preço Médio e Mediana em Dólares (USD)\n"
        + tabulate(metrics["q3_prices"], headers="keys", tablefmt="github", showindex=False),
        "### Q4. Percentual de Artigos com Garantia (Tri-State)\n"
        + tabulate(metrics["q4_warranty"], headers="keys", tablefmt="github", showindex=False),
        "### Q5. Métodos de Envio Oferecidos (Shipping)\n"
        + tabulate(metrics["q5_shipping"], headers="keys", tablefmt="github", showindex=False),
    ]
    return "\n\n".join(sections)


def main(argv: Optional[Sequence[str]] = None) -> None:
    load_dotenv()
    args = parse_args(argv)

    if args.local:
        df = fetch_listings_from_parquet(
            input_dir=args.input_dir,
            data_source=args.source,
        )
    else:
        config = load_config()
        df = fetch_listings_from_bigquery(
            config=config,
            data_source=args.source,
        )

    metrics = compute_business_metrics(df)
    img_path = generate_dashboard_image(df, metrics, output_path=args.output_image)
    markdown_report = format_markdown_report(metrics)

    print(markdown_report)
    print(f"\nPainel gráfico salvo em: {img_path}")


if __name__ == "__main__":
    main()