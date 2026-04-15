import csv
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from dateutil import parser
import statsmodels.api as sm
from statsmodels.stats.outliers_influence import variance_inflation_factor
from statsmodels.stats.diagnostic import het_breuschpagan, het_white
from statsmodels.tsa.stattools import adfuller
from arch.unitroot import PhillipsPerron

START_DATE = pd.Timestamp("2010-01-01")
END_DATE = pd.Timestamp("2024-12-31")

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
CLEANED_DIR = BASE_DIR / "cleaned_data"
LOG_PATH = BASE_DIR / "data_cleaning_log.txt"
RESULTS_LOG_PATH = BASE_DIR / "econometric_results.txt"
PLOTS_DIR = BASE_DIR / "plots"

DESCRIPTIVE_STAT_COLUMNS = [
	"gasoline_real_usd_per_gal",
	"gasoline_supplied_mbbl_per_day",
	"gdp_per_capita_usd",
]


def _coerce_datetime(value):
	if pd.isna(value):
		return pd.NaT
	if isinstance(value, (pd.Timestamp, np.datetime64)):
		return pd.to_datetime(value, errors="coerce")
	try:
		return pd.to_datetime(value, errors="coerce")
	except Exception:
		try:
			return pd.to_datetime(parser.parse(str(value)), errors="coerce")
		except Exception:
			return pd.NaT


def _find_header_row(rows, required_columns):
	required_columns = [column.strip().lower() for column in required_columns]
	for index, row in enumerate(rows):
		normalized = [str(cell).strip().lower() for cell in row]
		if all(any(required in cell for cell in normalized) for required in required_columns):
			return index
	return None


def _read_csv_with_detected_header(path, required_columns):
	with Path(path).open("r", encoding="utf-8-sig", newline="") as handle:
		rows = list(csv.reader(handle))

	header_row = _find_header_row(rows, required_columns)
	if header_row is None:
		raise ValueError(f"Khong tim thay dong header hop le trong file: {path}")

	return pd.read_csv(path, skiprows=header_row, header=0)


def _clean_frame(df, date_col, value_cols, freq):
	out = df[[date_col] + value_cols].copy()
	diagnostics = {
		"source_rows": len(out),
	}
	out[date_col] = out[date_col].apply(_coerce_datetime)

	for column in value_cols:
		out[column] = pd.to_numeric(out[column], errors="coerce")

	diagnostics["missing_by_column"] = {
		column: int(out[column].isna().sum())
		for column in [date_col] + value_cols
	}

	before_missing = len(out)
	out = out.dropna(subset=[date_col])
	out = out.replace([np.inf, -np.inf], np.nan)
	out = out.dropna(subset=value_cols, how="all")
	diagnostics["rows_removed_missing"] = before_missing - len(out)

	before_non_positive = len(out)
	for column in value_cols:
		out = out[(out[column].isna()) | (out[column] > 0)]
	diagnostics["rows_removed_non_positive"] = before_non_positive - len(out)

	before_window = len(out)
	out = out[(out[date_col] >= START_DATE) & (out[date_col] <= END_DATE)]
	diagnostics["rows_removed_outside_window"] = before_window - len(out)

	before_duplicates = len(out)
	out = out.sort_values(date_col).drop_duplicates(subset=[date_col], keep="last").reset_index(drop=True)
	diagnostics["duplicate_dates_removed"] = before_duplicates - len(out)

	out, outlier_info = _remove_iqr_outliers(out, value_cols)
	diagnostics["outliers_removed_by_column"] = outlier_info

	if freq == "M":
		out[date_col] = out[date_col].dt.to_period("M").dt.to_timestamp("M")
	elif freq == "Q":
		out[date_col] = out[date_col].dt.to_period("Q").dt.to_timestamp("Q")

	out = out.sort_values(date_col).drop_duplicates(subset=[date_col], keep="last").reset_index(drop=True)
	diagnostics["rows_final"] = len(out)
	diagnostics["date_min"] = out[date_col].min()
	diagnostics["date_max"] = out[date_col].max()

	return out.rename(columns={date_col: "date"}), diagnostics


def _remove_iqr_outliers(df, value_cols, multiplier=1.5):
	filtered = df.copy()
	removed_counts = {}

	for column in value_cols:
		series = filtered[column].dropna()
		if len(series) < 4:
			removed_counts[column] = 0
			continue

		q1 = series.quantile(0.25)
		q3 = series.quantile(0.75)
		iqr = q3 - q1
		if pd.isna(iqr) or iqr == 0:
			removed_counts[column] = 0
			continue

		lower = q1 - multiplier * iqr
		upper = q3 + multiplier * iqr
		mask = filtered[column].between(lower, upper) | filtered[column].isna()
		removed_counts[column] = int((~mask).sum())
		filtered = filtered[mask]

	return filtered.reset_index(drop=True), removed_counts


def _describe_numeric_columns(df):
	numeric_df = df.select_dtypes(include=[np.number])
	if numeric_df.empty:
		return pd.DataFrame()

	selected_columns = [column for column in DESCRIPTIVE_STAT_COLUMNS if column in numeric_df.columns]
	if selected_columns:
		numeric_df = numeric_df[selected_columns]

	stats = numeric_df.agg(["mean", "std", "min", "max", "count"]).T
	return stats[["mean", "std", "min", "max", "count"]]


def _build_dataset_log(dataset_name, cleaned_df, diagnostics, unit_note, output_path, plot_path=None):
	lines = [
		f"=== {dataset_name} ===",
		f"Saved file: {output_path.name}",
		f"Saved plot: {plot_path.name if plot_path is not None else 'none'}",
		f"Source rows: {diagnostics['source_rows']}",
		f"Rows removed because of missing values: {diagnostics['rows_removed_missing']}",
		f"Rows removed because of non-positive values: {diagnostics['rows_removed_non_positive']}",
		f"Rows removed outside 2010-2024: {diagnostics['rows_removed_outside_window']}",
		f"Duplicate dates removed: {diagnostics['duplicate_dates_removed']}",
		f"Outliers removed by IQR: {_format_dict(diagnostics['outliers_removed_by_column'])}",
		f"Missing values detected before cleaning: {_format_dict(diagnostics['missing_by_column'])}",
		f"Unit standardization: {unit_note}",
		f"Final observations: {diagnostics['rows_final']}",
		f"Date coverage: {diagnostics['date_min']} -> {diagnostics['date_max']}",
		"Descriptive statistics (mean, std, min, max, count):",
	]

	stats = _describe_numeric_columns(cleaned_df)
	if stats.empty:
		lines.append("No numeric columns available.")
	else:
		lines.append(stats.round(3).to_string())

	return "\n".join(lines)


def _plot_time_series(df, dataset_name, plot_filename):
	plot_df = df.copy()
	plot_df["date"] = pd.to_datetime(plot_df["date"], errors="coerce")
	plot_df = plot_df.dropna(subset=["date"]).sort_values("date")
	value_cols = [column for column in plot_df.columns if column != "date"]

	fig, ax = plt.subplots(figsize=(12, 6))
	for column in value_cols:
		ax.plot(plot_df["date"], plot_df[column], linewidth=1.8, label=column)

	ax.set_title(dataset_name)
	ax.set_xlabel("Date")
	ax.set_ylabel("Value")
	ax.grid(True, alpha=0.3)
	if value_cols:
		ax.legend()
	fig.autofmt_xdate()
	fig.tight_layout()

	plot_path = PLOTS_DIR / plot_filename
	fig.savefig(plot_path, dpi=200, bbox_inches="tight")
	plt.close(fig)
	return plot_path


def _write_log_file(log_path, log_sections):
	summary_lines = [
		f"Thu muc luu ket qua: {CLEANED_DIR}",
		f"File log: {log_path}",
		"",
	]
	log_path.write_text("\n\n".join(summary_lines + log_sections) + "\n", encoding="utf-8")


def _format_dict(values):
	return ", ".join(f"{key}={value}" for key, value in values.items()) if values else "none"


def _to_quarterly(df):
	quarterly = df.copy()
	quarterly["date"] = pd.to_datetime(quarterly["date"], errors="coerce")
	value_cols = [column for column in quarterly.columns if column != "date"]
	quarterly = quarterly.dropna(subset=["date"])
	quarterly = quarterly.set_index("date").sort_index()[value_cols].resample("QE").mean().dropna(how="all")
	return quarterly.reset_index()


def build_quarterly_panel(gasoline_df, volume_df, gdp_df):
	output_path = CLEANED_DIR / "energy_macro_panel_2010_2024_quarterly.csv"

	gasoline_q = _to_quarterly(gasoline_df)
	volume_q = _to_quarterly(volume_df)
	gdp_q = gdp_df.copy()
	gdp_q["date"] = pd.to_datetime(gdp_q["date"], errors="coerce")
	gdp_q = gdp_q.sort_values("date").drop_duplicates(subset=["date"], keep="last")

	panel = gasoline_q.merge(volume_q, on="date", how="inner")
	panel = panel.merge(gdp_q, on="date", how="inner")
	panel = panel[(panel["date"] >= START_DATE) & (panel["date"] <= END_DATE)]
	panel = panel.sort_values("date").reset_index(drop=True)

	panel.to_csv(output_path, index=False)
	plot_path = None
	panel_diagnostics = {
		"source_rows": min(len(gasoline_q), len(volume_q), len(gdp_q)),
		"rows_removed_missing": 0,
		"rows_removed_non_positive": 0,
		"rows_removed_outside_window": 0,
		"duplicate_dates_removed": 0,
		"outliers_removed_by_column": {},
		"missing_by_column": panel.isna().sum().astype(int).to_dict(),
		"rows_final": len(panel),
		"date_min": panel["date"].min(),
		"date_max": panel["date"].max(),
	}
	log_text = _build_dataset_log(
		"Quarterly merged panel",
		panel,
		panel_diagnostics,
		"Monthly price and volume series are aggregated to quarterly means; GDP stays in quarterly USD per capita.",
		output_path,
		plot_path,
	)
	return panel, output_path, plot_path, log_text


def clean_regular_gasoline_prices():
	source_path = DATA_DIR / "Regular_Gasoline_Retail_Prices.csv"
	output_path = CLEANED_DIR / "Regular_Gasoline_Retail_Prices_clean.csv"

	raw = _read_csv_with_detected_header(source_path, ["Month", "Real Values"])
	cleaned, diagnostics = _clean_frame(
		raw,
		date_col="Month",
		value_cols=["Real Values"],
		freq="M",
	)
	cleaned = cleaned.rename(columns={"Real Values": "gasoline_real_usd_per_gal"})

	cleaned.to_csv(output_path, index=False)
	plot_path = _plot_time_series(cleaned, "Regular gasoline retail prices", "Regular_Gasoline_Retail_Prices_clean.png")
	log_text = _build_dataset_log(
		"Regular gasoline retail prices",
		cleaned,
		diagnostics,
		"Column is standardized to gasoline_real_usd_per_gal.",
		output_path,
		plot_path,
	)
	return cleaned, output_path, plot_path, log_text


def clean_gasoline_supplied():
	source_path = DATA_DIR / "Gasoline_Supplied.csv"
	output_path = CLEANED_DIR / "Gasoline_Supplied_clean.csv"

	raw = _read_csv_with_detected_header(source_path, ["Month"])
	date_col = "Month"
	value_col = next(
		column
		for column in raw.columns
		if column != date_col and "link" not in str(column).lower() and "key" not in str(column).lower()
	)

	cleaned, diagnostics = _clean_frame(raw, date_col=date_col, value_cols=[value_col], freq="M")
	cleaned = cleaned.rename(columns={value_col: "gasoline_supplied_mbbl_per_day"})

	cleaned.to_csv(output_path, index=False)
	plot_path = _plot_time_series(cleaned, "Gasoline product supplied", "Gasoline_Supplied_clean.png")
	log_text = _build_dataset_log(
		"Gasoline product supplied",
		cleaned,
		diagnostics,
		"Column is standardized to gasoline_supplied_mbbl_per_day and keeps the original Mbbl/day unit.",
		output_path,
		plot_path,
	)
	return cleaned, output_path, plot_path, log_text


def clean_gdp_per_capita():
	source_path = DATA_DIR / "GDP-per-capita-wb_Quarterly.csv"
	output_path = CLEANED_DIR / "GDP-per-capita-wb_Quarterly_clean.csv"

	raw = pd.read_csv(source_path)
	date_col = next(
		column
		for column in raw.columns
		if str(column).strip().lower() in {"observation_date", "date", "period"}
	)
	value_col = next(column for column in raw.columns if column != date_col)

	cleaned, diagnostics = _clean_frame(raw, date_col=date_col, value_cols=[value_col], freq="Q")
	cleaned = cleaned.rename(
		columns={value_col: "gdp_per_capita_usd"}
	)

	cleaned.to_csv(output_path, index=False)
	plot_path = _plot_time_series(cleaned, "GDP per capita", "GDP-per-capita-wb_Quarterly_clean.png")
	log_text = _build_dataset_log(
		"GDP per capita",
		cleaned,
		diagnostics,
		"Column is standardized to gdp_per_capita_usd and kept in quarterly USD per capita.",
		output_path,
		plot_path,
	)
	return cleaned, output_path, plot_path, log_text


def run_econometric_tests(df, endog_col, exog_cols):
	lines = ["=== KIỂM ĐỊNH MÔ HÌNH KINH TẾ LƯỢNG ===", f"Biến phụ thuộc (Y): {endog_col}", f"Biến độc lập (X): {', '.join(exog_cols)}", ""]
	
	# Loại bỏ NA trước khi chạy OLS
	df_clean = df[[endog_col] + exog_cols].dropna()
	y = df_clean[endog_col]
	X = sm.add_constant(df_clean[exog_cols])
	
	# 1. Ma trận tương quan
	lines.append("--- 1. MA TRẬN TƯƠNG QUAN (CORRELATION MATRIX) ---")
	corr_matrix = df_clean.corr().round(4)
	lines.append(corr_matrix.to_string())
	lines.append("")
	
	# 2. VIF (Đa cộng tuyến)
	lines.append("--- 2. KIỂM ĐỊNH ĐA CỘNG TUYẾN (VIF) ---")
	vif_data = pd.DataFrame()
	vif_data["Variable"] = X.columns
	vif_data["VIF"] = [variance_inflation_factor(X.values, i) for i in range(X.shape[1])]
	lines.append(vif_data.round(4).to_string(index=False))
	lines.append("")
	
	# Chạy OLS để lấy phần dư cho các kiểm định phương sai thay đổi
	model = sm.OLS(y, X).fit()
	
	# 3. Breusch-Pagan Test
	lines.append("--- 3. KIỂM ĐỊNH PHƯƠNG SAI THAY ĐỔI (BREUSCH-PAGAN) ---")
	bp_test = het_breuschpagan(model.resid, model.model.exog)
	lines.append(f"LM Statistic: {bp_test[0]:.4f}")
	lines.append(f"LM-Test p-value: {bp_test[1]:.4f}")
	lines.append(f"F-Statistic: {bp_test[2]:.4f}")
	lines.append(f"F-Test p-value: {bp_test[3]:.4f}")
	lines.append("")
	
	# 4. White Test
	lines.append("--- 4. KIỂM ĐỊNH PHƯƠNG SAI THAY ĐỔI (WHITE) ---")
	try:
		white_test = het_white(model.resid, model.model.exog)
		lines.append(f"LM Statistic: {white_test[0]:.4f}")
		lines.append(f"LM-Test p-value: {white_test[1]:.4f}")
		lines.append(f"F-Statistic: {white_test[2]:.4f}")
		lines.append(f"F-Test p-value: {white_test[3]:.4f}")
	except Exception as e:
		lines.append(f"Không thể chạy White Test (thường do không đủ degrees of freedom): {e}")
	lines.append("")
	
	# 5. Kiểm định tính dừng chuỗi thời gian (ADF & PP)
	lines.append("--- 5. KIỂM ĐỊNH TÍNH DỪNG (STATIONARITY) CỦA CÁC CHUỖI ---")
	for col in [endog_col] + exog_cols:
		series = df_clean[col]
		lines.append(f"\n>> Biến: {col}")
		
		# ADF
		adf_result = adfuller(series, autolag='AIC')
		lines.append(" + Augmented Dickey-Fuller (ADF) Test:")
		lines.append(f"   ADF Statistic: {adf_result[0]:.4f}")
		lines.append(f"   p-value: {adf_result[1]:.4f}")
		lines.append("   Critical Values:")
		for key, val in adf_result[4].items():
			lines.append(f"     {key}: {val:.4f}")
			
		# PP
		pp_test = PhillipsPerron(series)
		lines.append(" + Phillips-Perron (PP) Test:")
		lines.append(f"   PP Statistic: {pp_test.stat:.4f}")
		lines.append(f"   p-value: {pp_test.pvalue:.4f}")
		
	report_text = "\n".join(lines) + "\n"
	return report_text


def estimate_log_diff_ols(df, endog_col, exog_cols, dummy_cols=None):
	if dummy_cols is None:
		dummy_cols = []
		
	lines = ["=== ƯỚC LƯỢNG MÔ HÌNH LOG-DIFFERENCE OLS (ROBUST SE) ===", f"Biến phụ thuộc (d_ln_Y): d(ln({endog_col}))"]
	exog_names = [f"d(ln({x}))" for x in exog_cols] + dummy_cols
	lines.append(f"Biến độc lập: {', '.join(exog_names)}")
	lines.append("")
	
	# Lấy các cột cần thiết
	cols_to_use = [endog_col] + exog_cols + dummy_cols
	# Giữ lại index gốc để merge lại sau khi lấy sai phân
	df_clean = df[cols_to_use].copy()
	
	# Loại bỏ NA và các giá trị <= 0 trước khi log cho biến liên tục
	for col in [endog_col] + exog_cols:
		df_clean = df_clean[df_clean[col] > 0]
	df_clean = df_clean.dropna()
		
	# Tạo DataFrame chứa log
	log_df = pd.DataFrame(index=df_clean.index)
	log_df[endog_col] = np.log(df_clean[endog_col])
	for col in exog_cols:
		log_df[col] = np.log(df_clean[col])
		
	# Lấy sai phân bậc 1 (difference) và drop NA
	diff_df = log_df.diff()
	
	# Thêm các biến dummy (không lấy sai phân)
	for dummy in dummy_cols:
		diff_df[dummy] = df_clean[dummy]
		
	diff_df = diff_df.dropna()
	
	y = diff_df[endog_col]
	X = diff_df[exog_cols + dummy_cols].copy()
	rename_dict = {col: f"d_ln_{col}" for col in exog_cols}
	X = X.rename(columns=rename_dict)
	
	X = sm.add_constant(X)
	
	# Ước lượng với Robust Standard Errors (HC3)
	model = sm.OLS(y, X).fit(cov_type='HC3')
	
	lines.append(model.summary().as_text())
	lines.append("")
	return "\n".join(lines) + "\n"


def main():
	CLEANED_DIR.mkdir(parents=True, exist_ok=True)
	PLOTS_DIR.mkdir(parents=True, exist_ok=True)

	gasoline_df, gasoline_path, gasoline_plot, gasoline_log = clean_regular_gasoline_prices()
	volume_df, volume_path, volume_plot, volume_log = clean_gasoline_supplied()
	gdp_df, gdp_path, gdp_plot, gdp_log = clean_gdp_per_capita()
	panel_df, panel_path, panel_plot, panel_log = build_quarterly_panel(gasoline_df, volume_df, gdp_df)

	# Tạo biến dummy cho COVID shock (2020-2021) và Energy shock (Nga - Ukraine, 2022)
	panel_df["covid_shock"] = ((panel_df["date"] >= "2020-01-01") & (panel_df["date"] <= "2021-12-31")).astype(int)
	panel_df["energy_shock"] = ((panel_df["date"] >= "2022-01-01") & (panel_df["date"] <= "2022-12-31")).astype(int)

	# Chạy kiểm định kinh tế lượng
	exog_cols = ["gasoline_real_usd_per_gal", "gdp_per_capita_usd"]
	dummy_cols = ["covid_shock", "energy_shock"]
	endog_col = "gasoline_supplied_mbbl_per_day"
	log_diff_log = estimate_log_diff_ols(panel_df, endog_col, exog_cols, dummy_cols)
	eco_log = run_econometric_tests(panel_df, endog_col, exog_cols + dummy_cols)

	results = [
		(gasoline_df, gasoline_path, gasoline_plot),
		(volume_df, volume_path, volume_plot),
		(gdp_df, gdp_path, gdp_plot),
		(panel_df, panel_path, panel_plot),
	]
	
	# Ghi log quá trình xử lý dữ liệu
	data_log_sections = [
		gasoline_log,
		volume_log,
		gdp_log,
		panel_log,
		"=== Output files ===\n" + "\n".join(
			f"- {output_path.name}: {len(cleaned_df)} dong | plot: {plot_path.name if plot_path is not None else 'none'}"
			for cleaned_df, output_path, plot_path in results
		),
	]
	_write_log_file(LOG_PATH, data_log_sections)

	# Ghi log kết quả kiểm định và ước lượng mô hình
	results_log_sections = [
		log_diff_log,
		eco_log,
	]
	_write_log_file(RESULTS_LOG_PATH, results_log_sections)


if __name__ == "__main__":
	main()
