# 給 Claude：TOP（這個 openpilot fork）

## 合併官方 commaai/openpilot

- 有 `UPSTREAM.md` 就先讀：TOP 改了哪些官方檔案、為什麼，以及合併時一定要保留的東西。
- 解衝突時，不要默默拿掉標著 `TOP:` 的程式碼；真的要拿掉，先問使用者。
- 一定要保留 `openpilot/common/hardware/comma/hardware.h` 裡 `get_device_type()` 的 `{"tici", cereal::InitData::DeviceType::TICI}`（上面有 TOP 的說明）。官方已經拿掉 comma three，這行一掉，comma three 就跑不了 openpilot，TOP 的安裝程式在 comma three 上也會中止。
- 一定要保留 `openpilot/selfdrive/pandad/pandad.py` 的 `flash_usb_pandas()`，以及 `flash_panda()` 開頭在 comma three 上先呼叫它的那段（上面標著 `TOP:`）。官方 #39089 起，一律用 GPIO 讓 panda 進 DFU 再刷；comma three 的 dos panda（接 USB）在車子發動時進不了 DFU，換分支或更新後就一直 NO PANDA，繼電器每幾秒響一次。官方改了 `flash_panda` 時，要把 comma three 這條路接回去。
- 一定要保留 `openpilot/system/hardware/hardwared.py` 用 `take_onroad_cycle_request()` 處理 `OnroadCycleRequested`（標著 `TOP:`）：openpilot 轉向中（含只有 ALKA 在轉）不重啟 onroad，否則切設定會讓轉向在行駛中斷掉。也要保留 `openpilot/common/hardware/comma/agnos.py` 的重試上限（`FLASH_TRIES`、`SWAP_TRIES`），否則刷 AGNOS 失敗時裝置會永遠停在開機 logo。
- 合併完跑 `openpilot/common/hardware/comma/tests/test_device_map.py`、`openpilot/selfdrive/pandad/tests/test_pandad_flash.py`、`openpilot/selfdrive/ui/installer/tests/test_make_installer.py`、`top/system/tests/test_onroad_cycle.py`、`openpilot/common/hardware/comma/tests/test_agnos_tici.py` 和 `openpilot/selfdrive/ui/tests/test_chinese_translations.py`（官方新加的 C4 文字沒有包 `tr()`，照下面「改畫面文字」處理）。

## 改畫面文字（C3／C3X 和 C4 都要顧到）

C4（mici）的畫面是另一套程式（`openpilot/selfdrive/ui/mici/`），文字和 C3／C3X 分開寫。改了一邊，就要看另一邊有沒有同樣的文字或功能，不要漏掉 C4。

1. 顯示的英文一律包在 `tr()`；先放在常數、之後才顯示的用 `tr_noop()`，顯示時再 `tr()`。不要直接寫在 `gui_label()`、`UnifiedLabel()`、`BigButton()`、`set_text()` 這類呼叫裡。
2. 文字裡有數值時，用 `tr("... {}").format(...)`，不要翻譯 f-string。
   - `events.py` 的警示用 f-string 組成（例如 `f"Drive above {speed} to engage"`）：在 `openpilot/selfdrive/ui/onroad/alert_renderer.py` 的 `ALERT_TEMPLATES` 加一條同樣的樣板。
   - `events.py` 裡直接寫繁中的 TOP 警示：其他語言照原樣顯示，簡中要在 `app_zh-CHS.po` 翻（第 3 步會加進去）；有數值的一樣加樣板。
   - 其他程式傳來的文字（eSIM 錯誤、開機畫面、更新版本的日期）：用 `openpilot/system/ui/lib/tr_filled.py`。
3. 跑 `python openpilot/selfdrive/ui/translations/update_translations.py`，再到 `app_zh-CHT.po` 和 `app_zh-CHS.po` 補上新的 `msgstr`。繁中、簡中都不能留空；簡中用大陸用語（设备、网络、限速、校准、二维码）。
4. 跑這些測試，CI 也會跑，漏翻就失敗：
   - `openpilot/selfdrive/ui/tests/test_chinese_translations.py`：繁中、簡中都有翻、C4 沒有沒包 `tr()` 的文字、警示樣板都在。
   - `openpilot/selfdrive/ui/tests/test_translations.py`：`{}` 等佔位符沒有改掉。
   - `top/system/ui/tests/test_font_coverage.py`：字型裡有這些字，沒有的會畫成方框。
   - `openpilot/selfdrive/ui/tests/test_mici_hud_layout.py`：C4 行車畫面的元件不重疊，開導航（鏡頭只剩 275 px 寬）也一樣。行車畫面加了新元件，把它加進這個測試。
5. 看 C4 的中文畫面放不放得下、有沒有疊在一起（C4 螢幕只有 536×240）：`TOP_UI_LANGUAGE=zh-CHT` 跑 `openpilot/selfdrive/ui/tests/test_ui/top_mici_screenshots.py`（設定頁）和 `top_mici_onroad_screenshots.py`（行車畫面、警示、導航）。CI 的 UI report 也有，在 `top_zh-CHT`。新的頁面或警示，把它加進這兩支的清單。
6. 改不了的：AGNOS 自己的安裝和重設畫面、comma 編好的更新程式（`mici_setup.py`、`mici_reset.py`、`mici_updater.py`）、comma 伺服器送來的通知、法規文件。國家和州名是 mapd 清單的英文名稱。
