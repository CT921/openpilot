# opview App API（TOP）

opview App 除了即時畫面，也能看行程、下載影片、直接改設定。這些 API 掛在 webrtcd 的 HTTP 伺服器上（port **5001**，和 `/stream` 同一個）。
路徑與 JSON 格式沿用 dragonpilot 的 dashy（port 5088），同一個 App 可以兩邊共用；TOP 多出來的部分標示「TOP」。

- 啟用：TOP 設定頁打開「啟用 opview」（`dp_dev_opview`）。打開後 webrtcd 停車時也會執行，即時串流仍只在行駛中。
- 找裝置：mDNS `_ssh._tcp`（opview 現有做法），連 `http://<ip>:5001`。

## 配對

除了 `/api/init` 和 `/nav`（只有網頁，沒有資料），其他路徑都要帶配對碼。`/stream` 看裝置的設定，由 `/api/init` 的 `top.stream_pairing` 回報（見下面的 `POST /stream`）。帶法兩種：

- Header `X-Opview-Token: <配對碼>`，或
- Query `?token=<配對碼>`（給播放器/下載器這類不能加 header 的用）

配對碼是 6 位數字，存在 `OpviewPairingCode`，第一次用時產生：

- C3/C3X：TOP 設定頁「啟用 opview」的說明文字最後一行
- C4：TOP 設定頁「配對碼」卡片（opview 或檔案服務器打開時，在它的右邊）
- 都有：裝置頁「導航與行車記錄」的 QR code 旁邊

要換一組：C3/C3X 在 TOP 設定頁「重設配對碼」（opview 或檔案服務器打開時，在它的下面），C4 點配對碼卡片。換了以後所有手機都要重新輸入（舊碼回 401 `unpaired`）。

fleetmanager（port 8082：行程、rlog、錯誤紀錄和導航頁）用的是同一組配對碼，瀏覽器配對一次全部通用，掃裝置上的 QR code 不用輸入。`/api/nav` 的錯誤格式和次數限制跟這裡相同，但是另一個程序，次數分開算。說明在 `openpilot/system/fleetmanager/README.md`。

### 配對錯誤

看 `code` 分辨原因，不要只看 HTTP 狀態碼：

| 狀態 | body | 什麼時候 | App 該做的 |
|---|---|---|---|
| 401 | `{"error": "pairing code required", "code": "unpaired"}` | 沒帶配對碼，或配對碼不對 | 跳出輸入配對碼 |
| 429 | `{"error": "too many wrong pairing codes", "code": "too_many_attempts", "retry_after": 600}` | 猜錯太多次，這段時間連正確的碼也不收 | 顯示「請 N 秒後再試」，**不要清掉存著的配對碼**，等 `retry_after` 秒（也在 `Retry-After` header）再送 |

猜錯次數的算法（`pairing.py` 的 `PairingGuard`）：

- 同一個 IP 在 10 分鐘內送出 **10 個不同的**錯誤配對碼，就開始回 429；最早那個錯誤滿 10 分鐘後，才能再試一次。
- 還沒配對過的所有 IP 合計，10 分鐘內最多 30 個不同的錯誤配對碼。這是防一直換 IP 猜的人；配對成功過的 IP 不受這條影響。
- 沒帶配對碼不算猜。同一個錯的碼重送也只算一次，所以裝置換了配對碼之後，App 用舊碼同時送很多請求不會被鎖。
- `/api/*`、`/media/*`、`/download/*` 和 `/stream`（要求配對碼時）一起算。webrtcd 重新啟動後重新計算。

## 語言

設定名稱、說明、選項、錯誤原因會依語言翻譯，優先順序：

1. `?lang=zh-CHT`（裝置語言代碼：`en` `zh-CHT` `zh-CHS` `ja` `ko` `de` …）
2. `Accept-Language`（`zh-TW` / `zh-HK` / `zh-Hant` → `zh-CHT`，`zh-CN` / `zh-Hans` → `zh-CHS`）
3. 裝置目前的語言

## 端點

### `GET /api/init`（不用配對碼）

```json
{"isOffroad": true,
 "top": {"api": 1, "pairing": true, "stream_pairing": false, "device_type": "tici", "version": "0.11.1", "dongle_id": "...",
         "hud": {"is_metric": true, "speed_limit_mode": 1, "tim_signals": true, "personality_wheel": true,
                 "long_control": true}}}
```

`top.stream_pairing`：`/stream` 要不要帶配對碼（`true` 要）。沒有這個欄位是舊版 TOP，不用帶。

`top.hud` 是即時畫面畫 TOP HUD 用的裝置顯示設定：`is_metric`（公制）、`speed_limit_mode`（0 關／1 資訊／2 警告／3 輔助）、`tim_signals`（方向燈動畫）、`personality_wheel`（駕駛風格圖示和加速油門錶）、`long_control`（openpilot 控制油門煞車；`false` 時不顯示加速油門錶。沒有這個欄位是舊版 TOP，當作 `true`）。

有 `top` 欄位就是 TOP 裝置；dashy（dragonpilot）沒有這個欄位，回的是 `{"dp_dev_dashy": ..., "isOffroad": ...}`。

### `GET /api/settings`

```json
{"settings": [
  {"title": "TOP", "settings": [
    {"key": "NNFF", "type": "toggle_item", "title": "開啟 NNFF 控制器", "description": "...",
     "current_value": false, "icon": "...png", "enabled": true},
    {"key": "CarModel", "type": "select_item", "title": "車型", "current_value": "[-Not selected-]",
     "options": ["[-Not selected-]", "TOYOTA_COROLLA_TSS2", "..."], "enabled": true}
  ]},
  {"title": "切換", "settings": [
    {"key": "LongitudinalPersonality", "type": "text_spin_button_item", "title": "駕駛風格",
     "options": ["積極", "標準", "從容"], "current_value": 1, "enabled": true}
  ]},
  {"title": "速限控制", "settings": [
    {"key": "SpeedLimitValueOffset", "type": "spin_button_item", "min_val": -30, "max_val": 30, "step": 1,
     "suffix": " km/h", "current_value": 5, "enabled": true}
  ]}
]}
```

| type | 值 | 說明 |
|---|---|---|
| `toggle_item` | `true` / `false` | 開關 |
| `text_spin_button_item` | 整數，`options` 的索引 | 選項 |
| `spin_button_item` | 整數，`min_val`～`max_val` | 數值 |
| `select_item`（TOP） | 字串，`options` 其中之一 | 車型、離線地圖國家／州（項目多，請用可搜尋的清單） |
| `text_item`（TOP） | — | 唯讀文字（Mapd 版本） |
| `button_item`（TOP） | `true` | 動作：`current_value` 是狀態文字、`button` 是按鈕文字，先用 `confirm`／`confirm_button` 確認再寫入 |

- `description` 是 HTML（`<br>`、`<b>`）。
- `enabled: false` 表示目前不能從手機改，`disabled_reason` 說明原因（已翻譯）；沒有 `disabled_reason` 是唯讀項目（例如 `dp_dev_opview`，關掉會讓 App 斷線）。
- 子選項只有母選項開啟時才有：`CurveSpeedReset`（`CurveSpeedLearning`）、`FleetManagerPairing`（`fleetmanager`）、`OpviewStreamPairing`（`dp_dev_opview`）。所以改完一項要重新讀，項目會增減。
- 內容與裝置上的 TOP 設定頁、openpilot 常用開關、速限設定、導航地圖（OSM）頁一致。
- 導航地圖：`NavigationEnabled`（導航（alpha），最上面）、`SmartCruiseControlNav`（導航轉彎減速）、`NavTurnDesire`（導航轉彎）、`MapdVersion`、`OsmMaps`（刪除地圖）、`OsmDbUpdate`（下載／更新，選好國家才有）、`OsmLocationTitle`（國家）、
  `OsmStateTitle`（州，國家是美國才有）、`TwLimitsUpdate`（更新台灣速限資料，國家是台灣才有；`current_value` 是進度、資料日期或失敗原因）、
  `TwLimitsSource`（台灣地圖速限來源，同上）。國家／州清單由裝置從 mapd 的 GitHub 下載，沒有網路時無法選擇。
- 第一次讀可能要幾秒（產生車型清單、下載國家清單）。

### `GET /api/settings/params/{key}`

`{"key": "NNFF", "value": true}`

### `POST /api/settings/params/{key}`

Body `{"value": <值>}`，成功回 `{"status": "success", "key": "NNFF", "value": true}`。
寫入規則和裝置設定頁相同（例如 NNFF 會清除學習值並重新啟動 openpilot、鎖住轉向延遲學習；實驗模式需要 openpilot 縱向控制，和裝置上一樣沒有另外的確認步驟）。車型在裝置開機時讀取：只能在 openpilot 沒上路時（IsOffroad）改，重新開機後生效。強制離線（force offroad）也算沒上路，那時車子可能還發動著。

| 狀態碼 | 意思 |
|---|---|
| 400 | 值的型別或範圍不對、body 不是 JSON |
| 403 | 不在清單裡的 key |
| 409 | 目前不能改（`error` 是已翻譯的原因，例如行駛中不能改需要重啟的項目和車型） |

改完請重新讀 `/api/settings`：有些設定會連動其他項目（例如 NNFF 與轉向延遲學習）。

### `GET /api/routes`（TOP）

依行程分組的片段清單，新的在前：

```json
{"routes": [
  {"route": "0000002a--b4c8e1f2d3", "start": "2026-11-27 08:01", "end": "2026-11-27 08:40",
   "duration": 2340, "size": 1234567890, "playable": true,
   "segments": [{"name": "0000002a--b4c8e1f2d3--0", "index": 0, "size": 61234567,
                 "files": {"qcamera.ts": 2345678, "fcamera.hevc": 55555555, "qlog.zst": 123456}}]}
]}
```

- `start`/`end` 是由檔案時間推算的本地時間；裝置沒對時前，時間可能不準。
- 片段檔案：`qcamera.ts`（小，可直接播）、`fcamera.hevc`（前鏡頭原始畫質）、`ecamera.hevc`（廣角）、`dcamera.hevc`（車內）、`qlog.zst` / `rlog.zst`（紀錄）。

### `GET /api/files?path=<路徑>`（dashy）

列出一個資料夾，資料夾在前、新的在前：

`{"path": "", "files": [{"name": "...", "is_dir": true, "mtime": "2026-11-27 08:01", "size": 0}]}`

路徑超出紀錄資料夾回 404。

### `GET /api/manifest.m3u8`

HLS 播放清單，給 `video_player` 之類的播放器：

- `?route=<route>`（TOP）：整趟行程的 `qcamera.ts` 串成一個清單
- `?file=<片段>/qcamera.ts`（dashy）：單一片段

清單裡的影片網址會自動帶上 `token`，播放器只要能開清單網址（`...m3u8?route=...&token=...`）就能播。

### `GET /media/<片段>/<檔案>`、`GET /download/<片段>/<檔案>`

- `/media`：直接回檔案（播放用）
- `/download`：同一個檔案，加上 `Content-Disposition: attachment`，檔名如 `0000002a--b4c8e1f2d3--7_fcamera.hevc`

行駛中（`isOffroad: false`）不能下載，`.hevc` / `.zst` 也不能讀，回 `409 {"code": "onroad"}`，避免和錄影搶磁碟；`qcamera.ts` 行駛中仍可播放。

### `POST /api/road_level`（TOP）

高架與平面（或快速公路與側車道）重疊的路段，告訴裝置車子在哪一條：body `{"level": "elevated"}`（高架）或 `{"level": "surface"}`（平面），成功回 `{"status": "success", "level": "elevated"}`，其他值回 400。

- 要不要顯示按鈕看即時畫面的 `liveMapDataTOP.roadLevel`：`none` 這裡只有一條路（不顯示）、`elevated`／`surface` 地圖目前用哪一條、`either` 還分不出來。`roadLevelChosen` 是駕駛選的（裝置或手機）。
- 選擇只在這段路有效：上下匝道、轉彎或只剩一條路時自動解除，不用再按一次。沒有第二條路（`none`）時送了也沒作用，也不會留到後面的路段。

實驗模式和駕駛風格（跟車距離）用 `POST /api/settings/params/ExperimentalMode`（`true`／`false`）和 `LongitudinalPersonality`（0 積極、1 標準、2 從容），現在的值在即時畫面的 `selfdriveState`。

加速個性用 `POST /api/settings/params/AccelPersonality`：0 運動、1 普通、2 節能，3 預設。**只有三段，3（預設，`stock`）是關閉個性化加速**，沒有另外的開關。

- 現在實際在用的是即時畫面的 `longitudinalPlanTOP.accelPersonality`（`sport`／`normal`／`eco`／`stock`），送出後約 1 秒內會跟上；車上的駕駛模式按鈕（`ToyotaDriveMode`）也會改它，只會是前三段。
- 油門錶只在開啟時顯示：`stock` 不顯示，也沒得點。點一下換下一段：運動→普通→節能→運動，不會點到「預設」。開和關都在設定頁。

### `POST /stream`

即時畫面，維持 opview 現有格式。TOP 的 HUD 另外要 `bridge_services_out` 加上 `longitudinalPlanTOP`、`liveMapDataTOP`、`topControlsState`、`carControl`（只對 TOP 裝置要求：dragonpilot 的 webrtcd 沒有這些服務會回錯誤）。

**配對碼**：由裝置的「opview 即時畫面需要配對碼」開關決定（`OpviewStreamPairing`，TOP 設定頁，也能從 `/api/settings` 改）。預設開啟（2026-12-24 起；`map` 分支更早的版本預設關閉，那時存下的「關」更新後不會變，要自己打開）。舊版 opview 不會帶，看不到即時畫面：topview 0.2.0（含）以前都是，`main` 的 21e0373 起會帶。這種手機要更新 App，或在裝置上關掉這個開關。

- 帶法和 `/api/*` 一樣：header `X-Opview-Token: <配對碼>`（或 `?token=`）。關閉時帶了也沒關係，裝置不檢查，所以 App 有配對碼就一律帶上最簡單。
- 開啟時沒帶、帶錯回 401，猜錯太多次回 429，格式同上面的「配對錯誤」。這兩種回覆會關掉連線（`Connection: close`）。
- 還沒配對的 App：先看 `/api/init`，`top.stream_pairing` 是 `true` 就先請使用者輸入配對碼，再開即時畫面。
- 正在看的畫面也算：開關打開或裝置換了配對碼之後，當初沒帶對配對碼的連線約 1 秒內中斷，data channel 先收到 `{"type": "disconnect", "data": "pairing code required"}`。App 比對的是這段文字的開頭，所以一個字、一個空格都不能改（`pairing.py` 的 `STREAM_UNPAIRED`，有測試比對原文）。App 收到後 1 秒重新連線，有碼就帶上，沒碼或碼不對就請使用者輸入。連線時就帶上配對碼的不受影響（換碼則全部要重新配對）。所以即使 `stream_pairing` 是 `false`，有配對碼就帶上。

**只能看，不能送**：從區網來的 `/stream` 一律忽略 `bridge_services_in`（不會報錯，照常回 answer），`raw: true` 也一樣，所以手機送不進任何 openpilot 訊息（例如 `testJoystick`）。data channel 上控制畫面本身的訊息照舊：`livestreamCameraSwitch`、`livestreamSettings`、`livestreamVideoEnable`、`clockSync`、`enableTimingSei`。

`POST /notify`（把訊息轉給所有正在看的畫面）只接受裝置自己的程序，區網來的回 403。

comma connect 經過裝置上的 athenad（127.0.0.1）連進來，不檢查配對碼，`bridge_services_in` 也照舊。在電腦上用 `openpilot/system/webrtc/bridge.py --send` 的，要改走 SSH 通道（`ssh -L 5001:localhost:5001`，IP 填 127.0.0.1）。

## 導航（TOP，C3/C3X/C4，不需要 comma prime）

手機瀏覽器開 `http://<裝置 IP>:8082/nav`（fleetmanager，跟裝置同一個 Wi-Fi 或熱點；裝置設定「導航與行車記錄」的 QR code 開的首頁上也有「Navigation」）。opview 的 `http://<裝置 IP>:5001/nav` 是同一個頁面、同一套 API（`NavAPI.actions()`）。兩個都是第一次會要配對碼，存在手機瀏覽器裡。開啟導航時也會開啟 opview，導航開著時 opview 關不掉（topview App 透過 opview 設目的地；配對碼在「導航（alpha）」的說明裡）。頁面上可以：

- 開關導航（`NavigationEnabled`，同設定「導航地圖」頁最上面的「導航（alpha）」）
- 找目的地：貼 Google 地圖／Apple 地圖的分享連結（整段分享文字也可以，會找出裡面的網址；短網址只跟著轉到 Google、Apple 的網域；連結不限 256 字，地點的座標常在很長的名稱後面），或輸入「緯度, 經度」；這兩種不需要 Mapbox token。輸入地名搜尋要 Mapbox token（Search Box API，以目前位置附近優先）。
- 設定、清除目的地，最近 10 個、最愛 20 個（`NavPlaces`）
- 填 Mapbox token（`NavMapboxToken`，只接受 `pk.` 開頭的公開 token；存之前用 Mapbox 的 Tokens API 驗證，連不上就先存著）。頁面和 log 只出現遮住的 `pk.eyJ1…abcd`。

路線和地圖的來源（`top/selfdrive/navigation/sources.py`）：

- 路線：先問 comma（有 prime 的照官方）。comma 回 401/402/403 而且有填 token，改問 Mapbox Directions，這次開機之後都直接問 Mapbox。路線指示的語言跟裝置語言（繁中用 Mapbox 的 `zh-TW`）。
- 地圖（mapsd 畫的 256×256 路線圖）：依序用
  1. 離線地圖 `/data/navigation/offline.pmtiles`（有就用，完全不用網路）
  2. comma 的地圖（有 prime）
  3. mapd 的離線地圖（設定「導航地圖」選的國家，`/data/media/0/osm/offline`；不用網路也不用 token。`top/selfdrive/navigation/mapd_offline.py` 直接讀 mapd 每 0.25 度一格的資料，一格約 0.2 秒，車子到了才讀。只有一般道路到巷道，沒有服務道路，也沒有道路等級：依路線編號、車道數、速限分三種粗細）
  4. Mapbox 向量圖磚（有填 token；快取在 `/data/navigation/mapbox`，最多 64 MB）
- 有 mapd 地圖時，沒有 prime 也只需要 Mapbox token 來算路線；路線還是要 comma 或 Mapbox，沒有離線路線。
- C3/C3X 面板上的地圖（navmapd，`top/selfdrive/navigation/display_map.py`）：Google 地圖風格，建築（平面的輪廓；立體的在 C3 太慢，一張要約 0.12 秒）、水域、公園、路名，
  從車後上方看、車頭朝上，車速越快看得越遠。來源同上，但有 token 時 Mapbox 排在 mapd 前面（mapd 的資料只有道路：只有 mapd 時就只畫道路、沒有路名）。
  路線一設好，就先抓路線前方 20 km 的圖磚（每次 8 張，走了 8 km 再抓下一段）。每秒最多畫 5 張，最多用一個核心的 30%；
  在裝置上量速度：`cd /data/openpilot && python3 -m openpilot.top.selfdrive.navigation.benchmark_display_map`。
  沒有 navmapd 的畫面（還沒有圖磚、沒有 GPS）時，面板顯示 mapsd 的圖。

離線地圖的做法（在電腦上，用 [pmtiles](https://github.com/protomaps/go-pmtiles) 從 Protomaps 每日建置的全球檔切出台灣）：

```
pmtiles extract https://build.protomaps.com/<日期>.pmtiles taiwan.pmtiles --bbox=119.3,21.8,122.1,25.4 --maxzoom=15
scp taiwan.pmtiles comma@<裝置 IP>:/data/navigation/offline.pmtiles
```

`POST` 的 body 都是 JSON 物件，錯誤回 `{"error": "...", "code": "..."}`：

| 路徑 | 說明 |
|---|---|
| `GET /api/nav` | 狀態：`enabled`、`destination`、`token`（遮住的）、`offline_map`（`present`、`size`：PMTiles 檔；`mapd`：有 mapd 的離線地圖）、`position`、`recent`、`favorites` |
| `POST /api/nav/search` | `{"query": "...", "language": "zh-Hant"}` → `{"source": "coordinates" \| "link" \| "mapbox", "results": [...]}` |
| `POST /api/nav/destination` | `{"latitude", "longitude", "name"}`，寫 `NavDestination` |
| `POST /api/nav/destination/clear` | 清除目的地 |
| `POST /api/nav/favorite` | `{"action": "add" \| "remove", "latitude", "longitude", "name"}` |
| `POST /api/nav/token` | `{"token": "pk...."}`，空字串是移除 |
| `POST /api/nav/enabled` | `{"enabled": true}`，開關導航（`NavigationEnabled`） |

導航只顯示，不會依路線轉向或煞車。
