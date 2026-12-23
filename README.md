# 省道速限資料

給 TOP（openpilot）車機用的省道、快速公路速限。車機按「更新」時先向公路局下載；公路局的網站有時會把程式當成機器人擋下，不給檔案，這時改用這個分支的 `tw_limits.json.gz`。國道、測速照相和臺北市車機自己抓得到，不在這裡。

## 目前的資料

<!-- data -->
| 資料日期 | 速限牌 | 路線 | 來源 |
|---|---|---|---|
| 2026-11-20 | 11,515 | 95 | 隨 TOP 附的 |
<!-- /data -->

## 自動更新

每週向公路局要一次。拿到就檢查、轉換並提交到這裡；沒拿到就保留原來的，下週再試，不重試也不繞過網站的檢查。超過 75 天沒更新，自動工作會顯示失敗。

## 手動更新

1. 用瀏覽器下載這兩個檔（點連結沒反應時，到資料集頁面按 CSV）：
   - [省道速限圖資](https://www.thb.gov.tw/Common/ThbOpenDataService.ashx?SN=488&format=4&rel=156903)（[資料集 105021](https://data.gov.tw/dataset/105021)）
   - [省道里程坐標（里程牌標誌）](https://www.thb.gov.tw/Common/ThbOpenDataService.ashx?SN=484&format=4&rel=156905)（[資料集 7040](https://data.gov.tw/dataset/7040)）
2. 開啟 [manual 資料夾的上傳頁](../../upload/tw-limits/manual)，把兩個檔拖進去，按「Commit changes」。
3. 等一兩分鐘，上面的「目前的資料」換成今天的日期就好了。

檔名不用改，程式看欄位分辨；不要用 Excel 開過再存。用完的檔案會自動從 `manual` 移除。只放一個也可以，另一個會向公路局下載，沒拿到就留著等你補上。結果和失敗原因寫在 [Actions](../../actions/workflows/tw_limits_data.yaml) 每次執行的摘要。

## 來源與授權

交通部公路局「省道速限圖資」、「省道里程坐標(里程牌標誌)」，依[政府資料開放授權條款－第 1 版](https://data.gov.tw/license)使用，經轉換格式與篩選。實際速限以現場標誌為準。
