import os
import numpy as np
import pandas as pd

np.random.seed(42)
os.makedirs("data", exist_ok=True)

# 1. Календарь: 13 периодов по 4 недели (364 дня, начиная с 2026-01-05)
dates = pd.date_range(start="2026-01-05", periods=364, freq="D")
cal = pd.DataFrame({"date": dates})
cal["day_idx"] = np.arange(len(cal))
cal["week_num"] = (cal["day_idx"] // 7) + 1
cal["period_num"] = (cal["day_idx"] // 28) + 1
cal["period"] = cal["period_num"].apply(lambda x: f"P{x:02d}")
cal["year"] = 2026
cal = cal[["date", "year", "period", "period_num", "week_num"]]
cal.to_csv("data/dim_calendar.csv", index=False)

# 2. Справочник сетей (Key Accounts)
customers = pd.DataFrame([
    {"customer_id": "KA_01", "customer_name": "Alpha Retail", "channel": "Hypermarket", "retro_bonus_pct": 0.04, "retro_threshold_pct": 1.00},
    {"customer_id": "KA_02", "customer_name": "Beta Market",  "channel": "Supermarket", "retro_bonus_pct": 0.03, "retro_threshold_pct": 1.00},
    {"customer_id": "KA_03", "customer_name": "Gamma Hyper",  "channel": "Discounter",  "retro_bonus_pct": 0.05, "retro_threshold_pct": 0.98},
])
customers.to_csv("data/dim_customers.csv", index=False)

# 3. Справочник продуктов (12 SKU)
products = pd.DataFrame([
    {"sku_id": f"SKU_{i:02d}",
     "category": ["Snacks", "Confectionery", "Beverages"][(i - 1) // 4],
     "product_name": f"Product {i:02d}",
     "list_price_gsv": np.round(np.random.uniform(1.5, 5.5), 2)}
    for i in range(1, 13)
])
products.to_csv("data/dim_products.csv", index=False)

# 4. Контрактные условия On-Invoice (промо-скидки)
contracts = pd.DataFrame([
    {"promo_id": "PR_01", "customer_id": "KA_01", "sku_id": "SKU_01", "start_period": "P08", "end_period": "P10", "on_invoice_disc_pct": 0.10},
    {"promo_id": "PR_02", "customer_id": "KA_02", "sku_id": "SKU_01", "start_period": "P08", "end_period": "P09", "on_invoice_disc_pct": 0.15}, # Закончилась в P09!
    {"promo_id": "PR_03", "customer_id": "KA_03", "sku_id": "SKU_05", "start_period": "P09", "end_period": "P10", "on_invoice_disc_pct": 0.12},
])
contracts.to_csv("data/dim_contracts.csv", index=False)

# 5. Генерация Sell-In, Sell-Out и Plan (понедельно для P01-P10, чтобы закрывать P10)
weeks_to_gen = cal[cal["period_num"] <= 10].groupby(["period", "period_num", "week_num"], as_index=False)["date"].min()

sell_in_rows = []
sell_out_rows = []
plan_rows = []
inv_counter = 10000

for _, cust in customers.iterrows():
    for _, prod in products.iterrows():
        base_weekly_vol = np.random.randint(800, 2500)
        stock_qty = base_weekly_vol * 2  # Начальный сток ~2 недели

        for p_num in range(1, 11):
            p_str = f"P{p_num:02d}"
            plan_vol_period = int(base_weekly_vol * 4 * np.random.uniform(0.95, 1.05))
            plan_gsv = np.round(plan_vol_period * prod["list_price_gsv"], 2)
            plan_trade_spend = np.round(plan_gsv * (cust["retro_bonus_pct"] + 0.05), 2)
            plan_rows.append({
                "period": p_str, "customer_id": cust["customer_id"], "sku_id": prod["sku_id"],
                "plan_qty": plan_vol_period, "plan_gsv": plan_gsv, "plan_trade_spend": plan_trade_spend
            })

            p_weeks = weeks_to_gen[weeks_to_gen["period"] == p_str]
            for _, w in p_weeks.iterrows():
                # Базовый спрос и отгрузки
                so_qty = int(base_weekly_vol * np.random.uniform(0.90, 1.12))
                si_qty = int(base_weekly_vol * np.random.uniform(0.92, 1.10))

                # ЛОВУШКА 3: Затоваривание Gamma Hyper в P09 и просадка в P10
                if cust["customer_id"] == "KA_03" and p_str == "P09":
                    si_qty = int(si_qty * 1.40)
                elif cust["customer_id"] == "KA_03" and p_str == "P10":
                    si_qty = int(si_qty * 0.70)

                # Проверка On-invoice скидки
                disc_pct = 0.03  # базовая скидка за объем
                if cust["customer_id"] == "KA_01" and prod["sku_id"] == "SKU_01" and p_str in ["P08", "P09", "P10"]:
                    disc_pct += 0.10
                # ЛОВУШКА 2: Незакрытая скидка 15% в Beta Market в P10 (хотя акция до P09)
                if cust["customer_id"] == "KA_02" and prod["sku_id"] == "SKU_01" and p_str in ["P08", "P09", "P10"]:
                    disc_pct += 0.15
                if cust["customer_id"] == "KA_03" and prod["sku_id"] == "SKU_05" and p_str in ["P09", "P10"]:
                    disc_pct += 0.12

                gsv = np.round(si_qty * prod["list_price_gsv"], 2)
                on_inv_amt = np.round(gsv * disc_pct, 2)
                inv_counter += 1

                sell_in_rows.append({
                    "invoice_id": f"INV-{inv_counter}", "date": w["date"], "period": p_str,
                    "customer_id": cust["customer_id"], "sku_id": prod["sku_id"],
                    "sell_in_qty": si_qty, "gsv": gsv, "on_invoice_disc_pct": np.round(disc_pct, 4),
                    "on_invoice_amt": on_inv_amt
                })

                stock_qty = max(0, stock_qty + si_qty - so_qty)
                sell_out_rows.append({
                    "date": w["date"], "period": p_str, "customer_id": cust["customer_id"],
                    "sku_id": prod["sku_id"], "sell_out_qty": so_qty, "ending_stock_qty": stock_qty
                })

df_sell_in = pd.DataFrame(sell_in_rows)

# ЛОВУШКА 1: Дубли накладных в P10 для Alpha Retail (5 строк)
dups = df_sell_in[(df_sell_in["period"] == "P10") & (df_sell_in["customer_id"] == "KA_01")].head(5)
df_sell_in = pd.concat([df_sell_in, dups], ignore_index=True)

df_sell_in.to_csv("data/fact_sell_in.csv", index=False)
pd.DataFrame(sell_out_rows).to_csv("data/fact_sell_out.csv", index=False)
pd.DataFrame(plan_rows).to_csv("data/fact_plan.csv", index=False)

print("Датасет для Компании А успешно сгенерирован в папке /data!")