# opview App API（TOP）

opview App 除了即時畫面，也能看行程、下載影片、直接改設定。這些 API 掛在 webrtcd 的 HTTP 伺服器上（port **5001**，和 `/stream` 同一個）。
路徑與 JSON 格式沿用 dragonpilot 的 dashy（port 5088），同一個 App 可以兩邊共用；TOP 多出來的部分標示「TOP」。

- 啟用：TOP 設定頁打開「啟用 opview」（`dp_dev_opview`）。打開後 webrtcd 停車時也會執行，即時串流仍只在行駛中。
- 找裝置：mDNS `_ssh._tcp`（opview 現有做法），連 `http://<ip>:5001`。

## 配對

除了 `/api/init` 和 `/nav`（只有網頁，沒有資料），其他路徑都要帶配對碼。`/stream` 看裝置的設定，由 `/api/init` 的 `top.stream_pairing` 回報（見下面的 `POST /stream`）。帶法兩種：

- Header `X-Opview-Token: <配對碼>`，或
- Query `?token=<配對碼>`（給不能加 header 的播放器用。會留在網址裡，能用 header 就用 header）

配對碼是 6 位數字，存在 `OpviewPairingCode`，第一次用時產生：

- C3/C3X：TOP 設定頁「啟用 opview」的說明文字最後一行
- C4：TOP 設定頁「配對碼」卡片（opview 或檔案服務器打開時，在它的右邊）
- 都有：裝置頁「導航與行車記錄」的 QR code 旁邊

要換一組：C3/C3X 在 TOP 設定頁「重設配對碼」（opview 或檔案服務器打開時，在它的下面），C4 點配對碼卡片。換了以後所有手機都要重新輸入（舊碼回 401 `unpaired`）。裝置的金鑰（下面「確認是同一台裝置」）也會跟著換。

fleetmanager（port 8082：行程、rlog、錯誤紀錄和導航頁）用的是同一組配對碼，瀏覽器配對一次全部通用，掃裝置上的 QR code 不用輸入。`/api/nav` 的錯誤格式和次數限制跟這裡相同，但是另一個程序，次數分開算。說明在 `openpilot/system/fleetmanager/README.md`。

### 確認是同一台裝置

`dongle_id` 是裝置自己報的，`/api/init` 不用配對碼就讀得到，同一個網路上的別台機器可以照抄來冒充。所以 App 把存著的配對碼送出去之前，要先確認對方是當初配對的那一台：

1. 配對成功後，App 用配對碼讀一次 `GET /api/device_key`，回 `{"key": "<64 個十六進位字>"}`，跟配對碼一起存。這是裝置自己的亂數金鑰（`OpviewDeviceKey`），不會出現在別的地方。
2. 之後每次連線，App 產生新的亂數，問 `GET /api/init?nonce=<32～128 個小寫十六進位字>`，裝置多回一個 `top.proof`：
   `HMAC-SHA256(金鑰的 32 bytes, "opview <nonce> <位址>")` 的十六進位字。`<位址>` 是裝置收到這個連線的 IP，也就是 App 連的那個 IP。
3. App 用自己存的金鑰和實際連的 IP 算一次，相同才送配對碼。不同，或沒有 `proof`，就不要送，請使用者確認並重新輸入。

- 算進 IP，是因為冒充的機器可以把問題轉給真的裝置回答，但真的裝置答的是自己的 IP，不是冒充者的。
- 會對不起來的正常情況：裝置重設過配對碼（金鑰一起換），或裝回沒有這個功能的舊版 TOP。
- 還沒有金鑰（舊版 App 配對的）就照舊送，成功後讀一次金鑰存起來。`GET /api/device_key` 回 404 是舊版 TOP。
- 這不是加密：連線內容還是明文的 HTTP，能在同一個網路上攔截封包、或搶走裝置 IP 的人不在防範範圍內。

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
 "top": {"api": 1, "pairing": true, "stream_pairing": false, "camera_switch": true, "live_picture": true, "camera_voice": true, "home": true, "device_type": "tici", "version": "0.11.1", "dongle_id": "...",
         "hud": {"is_metric": true, "speed_limit_mode": 1, "speed_limit_sign": "cameras", "tim_signals": true, "personality_wheel": true,
                 "long_control": true}}}
```

`top.stream_pairing`：`/stream` 要不要帶配對碼（`true` 要）。沒有這個欄位是舊版 TOP，不用帶。

`top.camera_switch`：`true` 是即時畫面可以在同一條連線上換鏡頭，換好會通知（見 `POST /stream`）。沒有這個欄位是舊版 TOP，用另一顆鏡頭重新連線。

`top.live_picture`：`true` 是即時畫面可以在同一條連線上停送和恢復影像（見 `POST /stream` 的「停送影像」）。沒有這個欄位是舊版 TOP。

`top.camera_voice`：`true` 是測速點語音可以換成手機的聲音（見「測速點語音」）。沒有這個欄位是舊版 TOP。

`top.home`：`true` 是有 App 首頁用的 `/api/home` 和 `/api/ssh`（見「首頁」和「SSH」；TOP 1.0.0.2、topview 0.3.0 起）。沒有這個欄位是舊版 TOP。

`top.hud` 是即時畫面畫 TOP HUD 用的裝置顯示設定：`is_metric`（公制）、`speed_limit_mode`（0 關／1 資訊／2 警告／3 輔助）、`speed_limit_sign`（`cameras`：即時畫面的 `liveMapDataTOP.speedCamera.known` 是 `true` 時，只在測速點前顯示速限牌；`always`：一直顯示。沒有這個欄位是舊版 TOP，當作 `always`）、`tim_signals`（方向燈動畫）、`personality_wheel`（駕駛風格圖示和加速油門錶）、`long_control`（openpilot 控制油門煞車；`false` 時不顯示加速油門錶。沒有這個欄位是舊版 TOP，當作 `true`）。

有 `top` 欄位就是 TOP 裝置；dashy（dragonpilot）沒有這個欄位，回的是 `{"dp_dev_dashy": ..., "isOffroad": ...}`。

### `GET /api/settings`

```json
{"settings": [
  {"title": "裝置", "settings": [
    {"key": "LanguageSetting", "type": "text_spin_button_item", "title": "裝置語言",
     "options": ["English", "...", "中文（繁體）", "..."], "current_value": 8, "enabled": true}
  ]},
  {"title": "加減速與跟車", "settings": [
    {"key": "LongitudinalPersonality", "type": "text_spin_button_item", "title": "駕駛風格",
     "options": ["積極", "標準", "從容"], "current_value": 1, "enabled": true}
  ]},
  {"title": "車輛", "settings": [
    {"key": "CarModel", "type": "select_item", "title": "車型", "current_value": "[-Not selected-]",
     "options": ["[-Not selected-]", "TOYOTA_COROLLA_TSS2", "..."], "enabled": true}
  ]},
  {"title": "轉向與變換車道", "settings": [
    {"key": "NNFF", "type": "toggle_item", "title": "開啟 NNFF 控制器", "description": "...",
     "current_value": false, "icon": "...png", "enabled": true}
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
- 配對碼的兩個開關（`OpviewStreamPairing`、`FleetManagerPairing`）開著時是 `enabled: false`，寫入回 409：為了安全，只能在裝置上關（拿到過配對碼的人，不能從手機把即時畫面和行車影片開放給整個網路）。關著時可以從手機打開。
- 裝置語言（`LanguageSetting`）：車機自己的語言，值是 `options` 的索引，不是語言代碼；只能在 openpilot 沒上路時改。C3／C3X 的畫面直接換，C4 的畫面會重新啟動（`selfdrive/ui/lib/language.py`）。API 回的文字照樣跟手機語言。
- 子選項只有母選項開啟時才有：`CurveSpeedReset`（`CurveSpeedLearning`）、`FleetManagerPairing`（`fleetmanager`）、`OpviewStreamPairing`（`dp_dev_opview`）。所以改完一項要重新讀，項目會增減。
- 內容與裝置上的 TOP 設定頁、openpilot 常用開關、速限設定、導航地圖（OSM）頁一致，但手機上是同一頁，所以**照用途分組、排序**（`settings.py` 的 `SECTIONS`），不照裝置的分頁：App 和網頁照收到的順序顯示就好。沒有項目可顯示的組不會送。新增設定時把它加進 `SECTIONS`（沒加會排在最後的「TOP」，`test_opview_api.py` 會失敗）。
- 導航與地圖：`NavigationEnabled`（導航（alpha），「導航與路況」最上面）、`SmartCruiseControlNav`（導航轉彎減速）、`NavTurnDesire`（導航轉彎）、`MapdVersion`、`OsmMaps`（刪除地圖）、`OsmDbUpdate`（下載／更新，選好國家才有）、`OsmLocationTitle`（國家）、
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
   "start_time": 1795766460.0, "end_time": 1795768800.0,
   "duration": 2340, "size": 1234567890, "playable": true,
   "segments": [{"name": "0000002a--b4c8e1f2d3--0", "index": 0, "size": 61234567,
                 "files": {"qcamera.ts": 2345678, "fcamera.hevc": 55555555, "qlog.zst": 123456}}]}
]}
```

- `start_time`/`end_time`：由檔案時間推算的 Unix 時間（秒），App 用它換成手機的時區；整趟都沒對時的是 `null`。舊版 TOP 沒有這兩個欄位。
- `start`/`end`：同一個時間的文字，是裝置的時區（UTC），不是使用者的；沒對時的是空字串。`/api/files` 的 `mtime` 也是 UTC。
- 片段檔案：`qcamera.ts`（小，可直接播）、`fcamera.hevc`（前鏡頭原始畫質）、`ecamera.hevc`（廣角）、`dcamera.hevc`（車內）、`qlog.zst` / `rlog.zst`（紀錄）。

### `GET /api/files?path=<路徑>`（dashy）

列出一個資料夾，資料夾在前、新的在前：

`{"path": "", "files": [{"name": "...", "is_dir": true, "mtime": "2026-11-27 08:01", "size": 0}]}`

路徑超出紀錄資料夾回 404。

### `GET /api/manifest.m3u8`

HLS 播放清單，給 `video_player` 之類的播放器：

- `?route=<route>`（TOP）：整趟行程的 `qcamera.ts` 串成一個清單
- `?file=<片段>/qcamera.ts`（dashy）：單一片段

用 `?token=` 開清單時，清單裡的影片網址也會帶上 `token`，播放器只要能開清單網址（`...m3u8?route=...&token=...`）就能播。用 header 開清單時不會帶，播放器要在每個影片請求都送同一個 header（Android 的 ExoPlayer 會）。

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

**國道即時路況**（`top/mapd/freeway_traffic`）：即時畫面的 `freewayTrafficTOP`，每秒一次，只在設定 `FreewayTraffic`（裝置的「導航地圖」、手機的「導航與路況」裡，選了台灣地圖才有）打開並且行駛中時才有。`valid` 是 `false` 就不要顯示（不在國道上，或還沒有資料）。

- `items` 最重要的在前面，最多 4 筆。車機只顯示前兩筆，再照距離排。
- `kind`：`jam`（低於 40）、`slow`（低於 60）、`closed`、`accident`、`roadwork`、`control`、`obstacle`（散落物）、`breakdown`（故障車）、`disaster`、`weather`、`exitJam`（出口壅塞）、`other`。
- `distance` 公尺，0 是已經在裡面；`length` 公尺，從那裡（或車子這裡）開始還有多長，0 是一個點；`speed` km/h，0 是不知道。
- `lanes` 占用的車道，從內側數起的 `1,2,3`，`LS`、`RS` 是內、外側路肩，`all` 全部，空的是沒有或沒說。`place` 是路段（`林口–桃園`）或交流道名稱。
- `road`（`1`、`1H` 是國道 1 號高架、`2A` 是國道 2 甲…）、`kilometresUp`（`true` 是南下、東向）、`kilometre` 是車子在哪裡；`speedSource`、`eventSource` 是 `freewayBureau`（高公局）、`tdx` 或 `none`。

### `POST /stream`

測速點：`liveMapDataTOP.speedCamera` 是現在要提示的測速點（說明在 `top/mapd/tw_limits/README.md` 的「測速點提示」）。`ahead` 為 `true` 時有 `limit`（m/s）、`distance`（m）、`average`（區間測速的起點）、`mobile`（只是警察常擺移動式的地點，不一定有；不知道速限時 `limit` 是 0，牌子畫道路的速限，也不知道才畫 `---`）；`inStretch` 為 `true` 時在區間測速裡，有 `stretchLimit`、`stretchLength`、`stretchLeft`、`stretchAverage`（還不知道時是 0）。語音由車機說，App 只畫。隧道裡沒有定位時這個訊息的 `valid` 是 `false`，測速點仍照行駛的距離繼續倒數，所以看各欄位自己的 `ahead`、`inStretch`，不要因為 `valid` 不畫。

闖紅燈等其他取締：`liveMapDataTOP.enforcement`，`ahead` 為 `true` 時有 `distance`（m）和 `kinds`（同一個地點取締的種類，至少一種）：`redLight` 闖紅燈、`distance` 車距、`laneChange` 變換車道、`pedestrian` 禮讓行人、`turn` 違規轉彎、`signs` 標誌標線、`junction` 路口淨空、`parking` 違規停車、`banned` 禁行車種、`seatbelt` 安全帶、`tooSlow` 車速過慢、`other` 其他科技執法。之後可能再加，App 不認得的當作 `other`。和測速點各自獨立，可能同時有；沒有這個欄位是舊版 TOP。設定 `EnforcementWarning` 關掉時 `ahead` 一直是 `false`。

即時畫面，維持 opview 現有格式。TOP 的 HUD 另外要 `bridge_services_out` 加上 `longitudinalPlanTOP`、`liveMapDataTOP`、`topControlsState`、`carControl`，要國道路況的話再加 `freewayTrafficTOP`（只對 TOP 裝置要求：dragonpilot 的 webrtcd 沒有這些服務會回錯誤）。

**配對碼**：由裝置的「opview 即時畫面需要配對碼」開關決定（`OpviewStreamPairing`，TOP 設定頁；`/api/settings` 只能打開，關掉只能在裝置上）。預設開啟（2026-12-24 起；`map` 分支更早的版本預設關閉，那時存下的「關」更新後不會變，要自己打開）。舊版 opview 不會帶，看不到即時畫面：topview 0.2.0（含）以前都是，`main` 的 21e0373 起會帶。這種手機要更新 App，或在裝置上關掉這個開關。

- 帶法和 `/api/*` 一樣：header `X-Opview-Token: <配對碼>`（或 `?token=`）。關閉時帶了也沒關係，裝置不檢查，所以 App 有配對碼就一律帶上最簡單。
- 開啟時沒帶、帶錯回 401，猜錯太多次回 429，格式同上面的「配對錯誤」。這兩種回覆會關掉連線（`Connection: close`）。
- 還沒配對的 App：先看 `/api/init`，`top.stream_pairing` 是 `true` 就先請使用者輸入配對碼，再開即時畫面。
- 正在看的畫面也算：開關打開或裝置換了配對碼之後，當初沒帶對配對碼的連線約 1 秒內中斷，data channel 先收到 `{"type": "disconnect", "data": "pairing code required"}`。App 比對的是這段文字的開頭，所以一個字、一個空格都不能改（`pairing.py` 的 `STREAM_UNPAIRED`，有測試比對原文）。App 收到後 1 秒重新連線，有碼就帶上，沒碼或碼不對就請使用者輸入。連線時就帶上配對碼的不受影響（換碼則全部要重新配對）。所以即使 `stream_pairing` 是 `false`，有配對碼就帶上。

**只能看，不能送**：從區網來的 `/stream` 一律忽略 `bridge_services_in` 和 `raw`（不會報錯，照常回 answer），所以手機送不進任何 openpilot 訊息（例如 `testJoystick`）。data channel 上控制畫面本身的訊息照舊：`livestreamCameraSwitch`、`livestreamPicture`、`livestreamSettings`、`livestreamVideoEnable`、`clockSync`、`enableTimingSei`。

**換鏡頭**：不用重新連線。在 data channel 送 `{"type": "livestreamCameraSwitch", "data": {"camera": "wideRoad"}}`（或 `road`），裝置會跟那顆鏡頭要一張關鍵影格，從那張開始送，同時在 data channel 回 `{"type": "livestreamCamera", "data": {"camera": "wideRoad"}}`。App 收到後才改用那顆鏡頭的參數畫車道線，車道線和畫面就不會錯開。App 比對的是這段文字的開頭，一個空格都不能改（`stream.py` 的 `CAMERA_SWITCHED`，有測試比對原文）。3 秒內沒收到就用那顆鏡頭重新連線。

**停送影像**：App 在背景只為了提醒而連著時，在 data channel 送 `{"type": "livestreamPicture", "data": {"enabled": false}}`，裝置就只送資料、不送影像，2 分鐘後編碼器也停（以前沒人看也照樣編碼和傳送，約用掉一顆核心的 30%）。回到前景送 `true`，影像從下一張關鍵影格開始；編碼器已經停掉的話要等它啟動，大約幾秒。停送時不要換鏡頭：回覆要等那顆鏡頭的第一張影像。官方的 `livestreamVideoEnable` 會連資料一起停，不能用在這裡；兩個都開著才送影像。

**同時只有一支手機**：另一支連上時，前一支的 data channel 會收到 `{"type": "disconnect", "data": "Another device has connected, closing this session."}`，然後連線關閉。App 收到後要停下來等使用者自己接回去，不要自動重連，不然兩支會一直互搶。

**只送 App 會畫的欄位**：從區網來的 `/stream`，各服務只送 `stream.py` 的 `DISPLAY_FIELDS`（和 `model_for_display`）列出的欄位，JSON 不加空格，`controlsState` 不送；資料量從約 2.5 Mbps 降到 1.2 Mbps（實車紀錄）。表裡沒有的服務（`selfdriveState`、`liveMapDataTOP`、`navInstruction`、`liveCalibration`、`freewayTrafficTOP`）整筆送。**App 要用新的欄位時，先加進 `DISPLAY_FIELDS`**。comma connect 不變。

**只給得到 App 會畫的服務**：從區網來的 `/stream`（有沒有配對碼都一樣），`bridge_services_out` 裡只有 `stream.py` 的 `LAN_SERVICES`（App 現在要的那 15 種）會送，其他的略過、不報錯；鏡頭只有 `road` 和 `wideRoad`。`raw: true` 不算，一律照上面裁剪過的欄位送 JSON。關掉「即時畫面需要配對碼」時，同一個網路上的任何人都連得到，所以不給 GPS 位置、原始 CAN、車內鏡頭這些。**App 要用新的服務時，先加進 `LAN_SERVICES`**。

**沒人看就不編碼**：`stream_encoderd` 只在有 App 開著即時畫面時執行（`OpviewWatching`，webrtcd 每秒更新），最後一支離開（或停送影像）2 分鐘後停止。所以停一段時間後第一次連線，影像會比資料晚一點出現。車內鏡頭只給 comma connect 用：從區網連線時要 `driver` 給的是 `road`，換鏡頭成 `driver` 則略過。

`POST /notify`（把訊息轉給所有正在看的畫面）只接受裝置自己的程序，區網來的回 403。

comma connect 經過裝置上的 athenad（127.0.0.1）連進來，不檢查配對碼，`bridge_services_in` 也照舊。在電腦上用 `openpilot/system/webrtc/bridge.py --send` 的，要改走 SSH 通道（`ssh -L 5001:localhost:5001`，IP 填 127.0.0.1）。

## 導航（TOP，C3/C3X/C4，不需要 comma prime）

手機瀏覽器開 `http://<裝置 IP>:8082/nav`（fleetmanager，跟裝置同一個 Wi-Fi 或熱點；裝置設定「導航與行車記錄」的 QR code 開的首頁上也有「Navigation」）。opview 的 `http://<裝置 IP>:5001/nav` 是同一個頁面、同一套 API（`NavAPI.actions()`）。兩個都是第一次會要配對碼，存在手機瀏覽器裡。開啟導航時也會開啟 opview，導航開著時 opview 關不掉（topview App 透過 opview 設目的地；配對碼在「導航（alpha）」的說明裡）。頁面上可以：

- 開關導航（`NavigationEnabled`，同設定「導航地圖」頁最上面的「導航（alpha）」）
- 找目的地：貼 Google 地圖／Apple 地圖的分享連結（整段分享文字也可以，會找出裡面的網址；短網址只跟著轉到 Google、Apple 的網域；連結不限 256 字，地點的座標常在很長的名稱後面），或輸入「緯度, 經度」；這兩種不需要 Mapbox token。輸入地名搜尋要 Mapbox token（Search Box API，以目前位置附近優先）。
- 設定、清除目的地，最近 10 個、最愛 20 個（`NavPlaces`）
- 選了台灣地圖時，開關國道即時路況，填交通部 TDX 的金鑰（可不填）
- 填 Mapbox token（`NavMapboxToken`，只接受 `pk.` 開頭的公開 token；存之前用 Mapbox 的 Tokens API 驗證，連不上就先存著）。頁面和 log 只出現遮住的 `pk.eyJ1…abcd`。

路線和地圖的來源（`top/selfdrive/navigation/sources.py`）：

- 路線：先問 comma（有 prime 的照官方）。comma 回 401/402/403 而且有填 token，改問 Mapbox Directions，這次開機之後都直接問 Mapbox。路線指示的語言跟裝置語言（繁中用 Mapbox 的 `zh-TW`）。
- 地圖（C4 面板用 mapsd 畫的 256×256 路線圖；C3/C3X 用 navmapd，見下）：依序用
  1. 離線地圖 `/data/navigation/offline.pmtiles`（有就用，完全不用網路）
  2. comma 的地圖（有 prime）
  3. mapd 的離線地圖（設定「導航地圖」選的國家，`/data/media/0/osm/offline`；不用網路也不用 token。`top/selfdrive/navigation/mapd_offline.py` 直接讀 mapd 每 0.25 度一格的資料，一格約 0.2 秒，車子到了才讀。只有一般道路到巷道，沒有服務道路、高架和隧道的標示。道路等級和路名照 mapd v2 的資料；v1 的舊資料沒有等級，依路線編號、車道數、速限分三種粗細）
  4. Mapbox 向量圖磚（有填 token；快取在 `/data/navigation/mapbox`，最多 64 MB）
- 有 mapd 地圖時，沒有 prime 也只需要 Mapbox token 來算路線；路線還是要 comma 或 Mapbox，沒有離線路線。
- C3/C3X 面板上的地圖（navmapd，`top/selfdrive/navigation/display_map.py`）：Google 地圖風格，建築（平面的輪廓；立體的在 C3 太慢，一張要約 0.12 秒）、水域、公園、路名，
  從車後上方看、車頭朝上，車速越快看得越遠。來源同上，但有 token 時 Mapbox 排在 mapd 前面（mapd 的資料只有道路和路名：只有 mapd 時沒有建築、水域、公園）。
  路線一設好，就先抓路線前方 20 km 的圖磚（每次 8 張，走了 8 km 再抓下一段）。每秒最多畫 5 張，最多用一個核心的 30%（停著、畫面沒變時不重畫）；
  在裝置上量速度：`cd /data/openpilot && python3 -m openpilot.top.selfdrive.navigation.benchmark_display_map`。
  連不到 comma 或 Mapbox（沒網路）時，那幾塊先用 mapd 的離線地圖（快速道路一樣是黃色，也有路名；第一次等 3 秒，之後不等），每 10 秒再試一次，連上就換回來；存在裝置上的圖磚照用。Mapbox 拒絕 token 時，那趟就都用 mapd 的（都要有下載離線地圖）。
  C3/C3X 不跑 mapsd（沒有人看它的圖，有路線時卻要用掉半顆核心以上），navmapd 當掉會自動重開；沒有它的畫面時，面板說明在等什麼。

離線地圖的做法（在電腦上，用 [pmtiles](https://github.com/protomaps/go-pmtiles) 從 Protomaps 每日建置的全球檔切出台灣）：

```
pmtiles extract https://build.protomaps.com/<日期>.pmtiles taiwan.pmtiles --bbox=119.3,21.8,122.1,25.4 --maxzoom=15
scp taiwan.pmtiles comma@<裝置 IP>:/data/navigation/offline.pmtiles
```

`POST` 的 body 都是 JSON 物件，錯誤回 `{"error": "...", "code": "..."}`：

| 路徑 | 說明 |
|---|---|
| `GET /api/nav` | 狀態：`enabled`、`destination`、`token`（遮住的）、`offline_map`（`present`、`size`：PMTiles 檔；`mapd`：有 mapd 的離線地圖）、`freeway`（`available`：選了台灣地圖、`enabled`、`tdx_key`：有沒有金鑰）、`position`、`recent`、`favorites` |
| `POST /api/nav/search` | `{"query": "...", "language": "zh-Hant"}` → `{"source": "coordinates" \| "link" \| "mapbox", "results": [...]}`。`link` 另外有 `same_name`：分享文字的第一行跟連結自己的地名是同一個地方（文字可以亂寫，不同時 App 要先給使用者看找到的地點） |
| `POST /api/nav/destination` | `{"latitude", "longitude", "name"}`，寫 `NavDestination` |
| `POST /api/nav/destination/clear` | 清除目的地 |
| `POST /api/nav/favorite` | `{"action": "add" \| "remove", "latitude", "longitude", "name"}` |
| `POST /api/nav/token` | `{"token": "pk...."}`，空字串是移除 |
| `POST /api/nav/freeway` | `{"enabled": true}`，開關國道即時路況（`FreewayTraffic`） |
| `POST /api/nav/tdx_key` | `{"client_id": "...", "client_secret": "..."}`，交通部 TDX 的金鑰，兩個都空是移除。回 `{"tdx_key": true, "verified": true}`（`null`：問不到 TDX，先存著）；TDX 不接受時回 400：`tdx_invalid` 找不到這個 Client Id 或還沒生效、`tdx_secret` Client Secret 不對、`tdx_refused` 其他原因（例如連線被拒），少填或格式不對回 400 `tdx_format`。任何地方都不會回傳金鑰本身 |
| `POST /api/nav/enabled` | `{"enabled": true}`，開關導航（`NavigationEnabled`） |

導航只顯示，不會依路線轉向或煞車。

## 軟體更新（TOP）

手機上看有沒有新版 TOP、下載並安裝（`update.py`）。跟其他路徑一樣要配對碼；安裝只能在停車時，下載可以在開車時先做（`later`）。

| 端點 | 用途 |
|---|---|
| `GET /api/update` | 目前狀態。停車時，超過 1 小時沒查過會順便在背景查（`checking` 是 true，過一下再問一次） |
| `POST /api/update/check` | 馬上再查一次（行駛中回 409 `onroad`；5 秒內問過、或正在更新時不重查，直接回目前狀態） |
| `POST /api/update/start` | `{"branch": "TOP1002", "commit": "b1513ce"}`，下載這一版，好了就重開機換上。只接受 `updates` 裡有的 |
| `POST /api/update/install` | `{"branch": "TOP1002", "commit": "b1513ce"}`，已經下載好的（`ready`），重開機換上。`ready` 已經是別的版本時回 409 `update_gone`；舊版 App 不帶，換上當時的 `ready` |
| `POST /api/update/later` | `{"branch": "TOP1002", "commit": "b1513ce"}`，**開車時下載並準備好，下次開機換上**（見下面）。行駛中也可以；可以是手機自己查到、車機還沒查過的。`"metered": true`：同意用手機熱點或行動網路下載 AGNOS |
| `POST /api/update/cancel` | 取消上面那一項（已經在安裝時回 409 `update_busy`） |

```json
{
  "offroad": true, "disabled": false, "metered": false,
  "installed": {"version": "1.0.0.1 DEV. - 2026.12.24 (Scarab Model)", "branch": "TOP1001", "commit": "b1513ce",
                "topview": "0.2.1", "topview_url": "https://github.com/CT921/opview", "topview_out": true},
  "updates": [{"kind": "release", "branch": "TOP1002", "commit": "1a2b3c4", "version": "1.0.0.2 DEV. - 2026.12.30",
               "model": "Scarab Model", "date": 1798600000, "summary": "Update to T.O.P v1.0.0.2 DEV. - 2026.12.30", "release": true}],
  "checking": false, "checked_ago": 42, "check_failed": false,
  "state": "", "target": "", "target_commit": "", "ready": null, "failed": "", "error": "", "later": null
}
```

- **怎麼算新版**：看車機的 `origin`（ct921 裝的看 ct921，tto1979 裝的看 tto1979）上 `TOP` 加數字的分支，比 commit 標題裡的版本號（`Update to T.O.P v1.0.0.2 …`），不比分支名稱（`TOP010110` 是 0.10.1.10）。只抓這些 commit，不動 `/data/openpilot`。
- `updates`：`kind` 是 `release`（版本號比較新，換到那個分支）或 `branch`（目前這個分支有新的 commit）。`release` 是 false 的是開發分支，topview 只列在更新頁，不跳提示。
- `state`：空字串、`starting`、`downloading`、`finalizing`、`parking`、`restarting`。`parking`：在離線模式、車子發動著，等車子停好排入 P 檔（或熄火）才重開機，因為重開機後 openpilot 會自己恢復運作。車機自己在下載時也會是 `downloading`。
- `target`、`target_commit`：從手機要求的那一版（最後一次）。`ready` 跟它一樣，才是「下次開機會裝上你確認的那一版」。
- `failed`：`update_changed`（下載期間、或重開機前那 5 秒分支又有新的 commit，下載到的不是駕駛確認的那一版。不會重開機，新的那一版在 `updates`，請駕駛再確認一次。換分支的更新，下載到的那一版也不會在下次開機時裝上；車機原本那個分支的，更新程式本來就會自己下載、下次開機裝上）、`update_failed`（`error` 是 git 的原因）、`update_no_answer`（更新程式沒回應、中途當掉，或 3 小時還沒完成）、`update_onroad`（車子發動了，中斷。如果已經下載好、正要重開機，`ready` 還在，那一版在下次開機時裝上）、`update_disabled`（下載期間裝置關閉了更新，不會重開機）。除了前面說的這一種，失敗時目前的版本不受影響，目標分支會改回來。
- 不能做時回 409：`onroad`、`update_busy`、`update_gone`（不是查到的版本，請再查一次）、`update_disabled`（`DisableUpdates`）。
- `installed.topview` 是這版 TOP 搭配的 topview，寫在 `top/TOPVIEW`；`topview_out` 是那一版發佈了沒有。`updates` 不帶搭配的 topview：**TOP 更新完，topview 才提示更新自己**。

真正的下載和安裝是官方的 `updated.py`，跟車機「軟體」頁按下載、安裝一樣（包含 AGNOS）。

**`later`：開車時下載並準備好，下次開機就是新版。** 很多人沒有接 comma power，熄火就斷電；有接的，熄火約 6 分鐘後也會關機，手機和熱點早就跟著人離開。`updated.py` 只在熄火時執行，等不到。所以這條路不靠熄火後的時間，也不經過 `updated.py`（`top/system/update_ahead.py`，放在 `/data/top_update`）：

1. **下載**：只抓新版有、裝置沒有的部分（TOP1001 到 TOP1002 是 23 MB）。
2. **AGNOS 不一樣時**：映像檔也在開車時下載（約 1 GB，斷了會接著抓，可以分幾趟車），再寫到沒在用的那一邊。連線是計量網路（手機熱點、行動網路）時先等駕駛同意（`ask`）。
3. **準備**：在 `/data/openpilot` 旁邊做出完整的新版，跟 git 對過，才標記好了（`ready`）。
4. **下次開機**：`launch_chffrplus.sh` 的 `install_ahead` 把兩個資料夾一步對調（`exchange.py`），不用等；不能一步做完就不換，不會有「斷電後沒有 `/data/openpilot`」的時候。AGNOS 不一樣時照原本的流程再重開機一次。熄火後裝置還有電的話，10 秒後自己重開機換上；車子發動著、只是切到離線模式時不會。

- 隨時斷電都沒關係：沒做完的不會用，下次開車接著做。中途改裝了別的版本，做好的那一份也不會用。
- 開車時：最低優先順序、只用小核心，寫入限制在 12 MB/s（`Pace`）。TOP 的部分約半分鐘。
- 重開機後沒有換上最多試 2 次，做不出來最多試 3 次，之後 `failed` 是 `update_failed`。

`later` 是 `null`，或：

```json
{"branch": "TOP1002", "commit": "04491f4", "version": "1.0.0.2 DEV. - 2026.12.31", "model": "Scarab Model",
 "ready": true, "state": "waiting", "percent": null, "agnos": false, "bytes": null, "ask": false, "error": ""}
```

- `state`：`waiting`（等網路或等同意；`ready` 時是等下次開機）、`downloading`、`preparing`（這兩個有 `percent`）、`installing`（正要重開機）。
- `agnos`：會一起換 AGNOS；`bytes` 是還要下載的量（還不知道時是 `null`）；`ask`：要駕駛同意用計量網路，用 `later` 帶 `"metered": true` 回答。`error` 是 `space` 時：空間不夠，要留 2 GB，騰出來就會繼續。
- 只接受發佈的分支（`TOP` 加數字）；開發分支回 409 `update_gone`，用 `start`。
- 裝好、取消、`DisableUpdates` 打開，或失敗（`failed`）時變回 `null`。`ready` 的那一版也可以用 `start` 馬上重開機換上（車子熄火，或在離線模式）。
- 沒有 `later` 這個欄位的是更早的 TOP。

發新版時，要換搭配的 topview 就改 `top/TOPVIEW`（`tools/release/build_release.sh` 把它原樣寫進發佈的 commit）。

這版 TOP 有移動測速（`speedCamera.mobile`）和取締提示（`enforcement`）：topview 0.3.0 起才會畫（`main` 的 3912435，2026-12-26 之後編的也會）。已發佈的 0.2.1 和更早的不讀 `speedCamera`，測速點、移動測速和取締都不畫，也不會畫錯；車機自己的畫面和語音不受影響。只有自己從 `main` 編的 99e8416 到 d911a86 之前（2026-12-25 到 12-26）會把移動測速寫成「測速照相」、不知道速限時牌子畫 0。TOP 1.0.0.2 的 `top/TOPVIEW` 是 0.3.0：topview v0.3.0 要一起發佈，發佈說明寫明兩邊一起更新。

## 首頁（TOP）

| 方法和路徑 | 說明 |
|---|---|
| `GET /api/home` | `{"offroad": true, "offroad_mode": false, "car_model": "TOYOTA_PRIUS_V", "car": "TOYOTA_PRIUS_V"}`。`offroad`：openpilot 沒在跑（熄火，或離線模式）。`offroad_mode`：離線模式開著（車子發動也不啟動 openpilot，重新開機後恢復）。`car_model`：指定的車型，空字串是自動辨識。`car`：上次辨識到的車，還沒辨識過是空字串 |
| `POST /api/home/offroad_mode` | `{"enabled": true}`，跟裝置設定裡的「離線模式」同一個設定。回新的狀態，不能切換時設定不變（見下面） |

手機不一定在駕駛手上，所以這兩個方向都是確定安全才做，不知道就不做：

- **打開**（openpilot 會停）：openpilot 正在控制方向（包括只有 ALKA）時回 409 `engaged`。`selfdriveState` 或 `topControlsState` 有一個沒送來（0.5 秒內沒有新的，例如正在啟動或當掉）就不知道有沒有在控制，回 409 `steering_unknown`。`IsOffroad` 時沒有東西會控制方向，直接打開。
- **關閉**（openpilot 會啟動，ALKA 開著時車子一動就自己開始控制方向，不用再按什麼）：車子發動著就要在 P 檔而且停著，否則回 409 `not_parked`。openpilot 沒在跑時沒有 `carState`，所以直接讀車子送出的 CAN，用跟 `card` 一樣的解析；3 秒內讀不齊、不認得的車、熊貓沒回應都算不是。熄火時不檢查。行駛中要關閉，在裝置上按。

換車型用 `POST /api/settings/params/CarModel`。

## SSH（TOP）

給 App 的終端機和檔案管理器用。手機自己產生一組 ed25519 金鑰，私鑰留在手機，只送公鑰。**配對碼不能開放 SSH**：它只有 6 碼，傳送時沒有加密，而 SSH 能動裝置上的所有東西。要有人在裝置的「TOP」設定頁按「允許」（要熄火），並核對兩邊顯示的代碼一樣。

| 方法和路徑 | 說明 |
|---|---|
| `GET /api/ssh` | `{"enabled": true, "user": "comma", "port": 22, "ready": true}`。`enabled`：SSH 開著。`ready`：有主機金鑰了 |
| `POST /api/ssh/key` | `{"key": "ssh-ed25519 AAAA..."}` → 上面的再加 `state`（`none`／`waiting` 等人允許／`allowed`）和 `code`（要核對的代碼，由公鑰算出，例如 `MZAC-ZFDI-YWEU`） |
| `POST /api/ssh/request` | `{"key": "...", "name": "Pixel 8"}`，請裝置允許，從第一次要求起 10 分鐘內有效，重複要求不會延長。openpilot 在跑時（`IsOffroad` 是 false）回 409 `onroad`；別的手機正在等回 409 `ssh_busy`；10 分鐘到了沒人允許，同一支手機要等 1 分鐘才能再要求，讓別的手機輪得到，回 409 `ssh_wait`。只收 ed25519 公鑰（400 `ssh_key`） |
| `POST /api/ssh/forget` | `{"key": "..."}`，這支手機不再使用。只要公鑰，不驗私鑰：它只會移除，而且這裡不會告訴任何手機別人的公鑰 |
| `POST /api/ssh/host` | `{"nonce": "<32～128 個小寫十六進位字>"}` → `{"host_key": "ssh-ed25519 AAAA...", "proof": "..."}`。`proof` 是 HMAC-SHA256，金鑰是 `/api/device_key` 的那一把，內容是 `opview ssh <nonce> <host_key>`。App 驗過才連，而且只連這把主機金鑰的裝置。SSH 沒開過回 409 `ssh_off` |

允許之後公鑰寫在 `GithubSshKeys`（sshd 讀的），註解是 `topview <手機名稱>`，並打開 SSH。在裝置上重新輸入或移除 GitHub 帳號不會動到手機的公鑰；「TOP」頁的「移除」刪掉全部手機的，不動 GitHub 的。按「允許」時會再看一次：畫面上那支手機的要求過期了、或自己取消了，就不允許，並提示重新要求。重設配對碼會取消正在等的要求，已經允許的手機不變。程式：`top/system/opview_api/ssh.py`、`home.py`。

要知道的三件事：

- **`onroad` 只擋「要求允許」**。已經允許的手機，行駛中照樣可以連 SSH，跟 GitHub 的金鑰一樣：AGNOS 只看 `SshEnabled`，不管有沒有在開車。
- 最後一把公鑰移除時會關閉 SSH（還有 GitHub 的就不關）。但**正在使用的連線不會被切斷**，AGNOS 關 SSH 時也留著它們，要等它自己斷線或重新開機。
- 能用 SSH 就能改裝置上的任何東西，包括再放一把公鑰進去。允許過不信任的手機，光按「移除」不夠，要重灌。

## 測速點語音（TOP）

把車機的測速點語音換成手機的文字轉語音，例如台灣口音（`camera_voice.py`，處理和存檔在 `openpilot/selfdrive/ui/camera_voice_own.py`）。手機念好每一句傳過來，全部到齊才換上，之後車機自己播，不需要手機。跟其他路徑一樣要配對碼；只能在停車時換，下次發動開始用。

| 端點 | 用途 |
|---|---|
| `GET /api/camera_voice` | 目前狀態和要念的句子 |
| `POST /api/camera_voice/start` | 開始傳：先前傳了沒用上的丟掉 |
| `POST /api/camera_voice/clip` | `{"name": "camera", "wav": "<base64>"}`，一次一句（webrtcd 一次最多收 1 MiB） |
| `POST /api/camera_voice/save` | `{"voice": "cmn-tw-x-ctc-local"}`，換上。回傳狀態 |
| `POST /api/camera_voice/reset` | 改回內建的。回傳狀態 |

```json
{"offroad": true, "spoken": true, "voice": null, "incomplete": false, "missing": [], "sample": "前方五百公尺，測速照相，限速七十公里。",
 "sentences": [{"name": "ahead_200", "text": "前方兩百公尺，"}, {"name": "camera", "text": "測速照相，"}]}
```

- `voice`：現在用的手機語音的名稱，`null` 是內建的。`incomplete`：TOP 更新後句子變多了，要重傳；重傳前用內建的。`missing`：之後才加、那個聲音沒有的句子（「常有移動測速」），照樣用那個聲音，先說別的句子代替（「測速照相」）；沒有能代替的（「闖紅燈」等 12 句），那句話整句用內建的聲音。重傳就有。
- `spoken`：`SpeedCameraVoice` 開著而且車機語言是中文。不是的話只有短提示音，換了也聽不到。
- `wav`：16 bit PCM，單聲道或雙聲道，8～48 kHz，最長 8 秒。車機會剪掉前後空白、調成一樣的音量、轉成 24 kHz。
- 不能做時的 `code`：409 `onroad`、`voice_missing`（還有句子沒傳）；400 `voice_name`（不是句子的名稱）、`voice_clip`（不是這種 WAV）、`voice_silent`（沒有聲音）。
