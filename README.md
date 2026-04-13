## Cài đặt dự án

# Cài uv nếu máy chưa có

Windows (PowerShell):
```powershell
powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
```

macOS / Linux:
```bash
curl -LsSf https://astral.sh/uv/install.sh | sh
```

Kiểm tra cài đặt:
```bash
uv --version
```

# Tạo môi trường ảo (tùy chọn)
uv venv .venv

# Kích hoạt môi trường ảo cho dự án
source .venv/bin/activate  # (Windows: .venv\Scripts\activate)

# Cài các phụ thuộc
uv pip install -r requirements.txt

## Cách chạy

Chạy script làm sạch dữ liệu:

```bash
python main.py
```

Sau khi chạy xong:
- Các file dữ liệu đã làm sạch sẽ được lưu trong thư mục `cleaned_data/`
- Các biểu đồ theo thời gian của từng dataset sẽ được lưu trong thư mục `plots/`
- File log mô tả quá trình làm sạch và thống kê mô tả sẽ được lưu tại `data_cleaning_log.txt`
- File log kết quả kiểm định và ước lượng mô hình log-log OLS được lưu tại `econometric_results.txt`

## Mô tả thư mục data

Thư mục `data/` chứa 4 tập dữ liệu gốc dùng cho phân tích:

### 1. Diesel_Fuel_Retail_Prices.csv
- Nguồn: EIA
- Tần suất: tháng
- Nội dung chính: giá bán lẻ dầu diesel tại Mỹ
- Các cột dữ liệu chính:
	- `Month`: thời gian theo tháng
	- `Real Values`: giá thực tế đã điều chỉnh
	- `Nominal Values`: giá danh nghĩa

### 2. Regular_Gasoline_Retail_Prices.csv
- Nguồn: EIA
- Tần suất: tháng
- Nội dung chính: giá bán lẻ xăng thường tại Mỹ
- Các cột dữ liệu chính:
	- `Month`: thời gian theo tháng
	- `Real Values`: giá thực tế đã điều chỉnh
	- `Nominal Values`: giá danh nghĩa

### 3. Gasoline_Supplied.csv
- Nguồn: EIA
- Tần suất: tháng
- Nội dung chính: lượng xăng thành phẩm được cung ứng ra thị trường tại Mỹ
- Cột dữ liệu chính:
	- `Month`: thời gian theo tháng
	- Cột giá trị: lượng xăng được cung ứng, đơn vị gốc là `Mbbl/d`

### 4. GDP-per-capita-wb_Quarterly.csv
- Nguồn: World Bank / FRED format
- Tần suất: quý
- Nội dung chính: GDP bình quân đầu người của Mỹ
- Các cột dữ liệu chính:
	- `observation_date`: thời gian theo quý
	- Cột giá trị GDP per capita

## Mô tả thư mục cleaned_data

Thư mục `cleaned_data/` chứa các file sau khi đã được làm sạch, lọc giai đoạn từ đầu năm 2010 đến hết năm 2024, xử lý missing values, loại bỏ trùng lặp và loại bỏ outliers theo IQR.

### 1. Diesel_Fuel_Retail_Prices_clean.csv
- Dữ liệu dầu diesel sau làm sạch
- Các cột:
	- `date`: mốc thời gian theo tháng sau chuẩn hóa định dạng ngày
	- `diesel_real_usd_per_gal`: giá dầu diesel thực tế, đơn vị USD/gallon, đã điều chỉnh theo giá thực

### 2. Regular_Gasoline_Retail_Prices_clean.csv
- Dữ liệu giá xăng thường sau làm sạch
- Các cột:
	- `date`: mốc thời gian theo tháng sau chuẩn hóa định dạng ngày
	- `gasoline_real_usd_per_gal`: giá xăng thường thực tế, đơn vị USD/gallon, đã điều chỉnh theo giá thực

### 3. Gasoline_Supplied_clean.csv
- Dữ liệu lượng xăng được cung ứng sau làm sạch
- Các cột:
	- `date`: mốc thời gian theo tháng sau chuẩn hóa định dạng ngày
	- `gasoline_supplied_mbbl_per_day`: lượng xăng thành phẩm được cung ứng ra thị trường, đơn vị nghìn thùng/ngày (`Mbbl/d`)

### 4. GDP-per-capita-wb_Quarterly_clean.csv
- Dữ liệu GDP per capita theo quý sau làm sạch
- Các cột:
	- `date`: mốc thời gian theo quý sau chuẩn hóa về ngày cuối quý
	- `gdp_per_capita_usd`: GDP bình quân đầu người của Mỹ, đơn vị USD/người

### 5. energy_macro_panel_2010_2024_quarterly.csv
- File gộp 4 dataset theo quý để phục vụ phân tích kinh tế lượng hoặc trực quan hóa dữ liệu
- Tần suất: quý
- Các cột:
	- `date`: mốc thời gian theo quý, dùng làm khóa ghép giữa các dataset
	- `diesel_real_usd_per_gal`: giá dầu diesel thực tế trung bình theo quý, đơn vị USD/gallon
	- `gasoline_real_usd_per_gal`: giá xăng thường thực tế trung bình theo quý, đơn vị USD/gallon
	- `gasoline_supplied_mbbl_per_day`: lượng xăng được cung ứng trung bình theo quý, đơn vị nghìn thùng/ngày (`Mbbl/d`)
	- `gdp_per_capita_usd`: GDP bình quân đầu người theo quý, đơn vị USD/người

## Ghi chú

- File panel theo quý hiện chỉ giữ các quý mà cả 4 dataset đều có dữ liệu.
- Nếu một dataset nguồn kết thúc sớm hơn, file panel cũng sẽ kết thúc tại thời điểm dataset đó không còn dữ liệu.
- Thư mục `plots/` bao gồm các file `.png` biểu diễn chuỗi thời gian cho từng dataset sau khi làm sạch.