# 給 Claude：TOP（這個 openpilot fork）

## 合併官方 commaai/openpilot

- 有 `UPSTREAM.md` 就先讀：TOP 改了哪些官方檔案、為什麼，以及合併時一定要保留的東西。
- 解衝突時，不要默默拿掉標著 `TOP:` 的程式碼；真的要拿掉，先問使用者。
- 一定要保留 `openpilot/common/hardware/comma/hardware.h` 裡 `get_device_type()` 的 `{"tici", cereal::InitData::DeviceType::TICI}`（上面有 TOP 的說明）。官方已經拿掉 comma three，這行一掉，comma three 就跑不了 openpilot，TOP 的安裝程式在 comma three 上也會中止。
- 一定要保留 `openpilot/selfdrive/pandad/pandad.py` 的 `flash_usb_pandas()`，以及 `flash_panda()` 開頭在 comma three 上先呼叫它的那段（上面標著 `TOP:`）。官方 #39089 起，一律用 GPIO 讓 panda 進 DFU 再刷；comma three 的 dos panda（接 USB）在車子發動時進不了 DFU，換分支或更新後就一直 NO PANDA，繼電器每幾秒響一次。官方改了 `flash_panda` 時，要把 comma three 這條路接回去。
- 一定要保留 `openpilot/system/hardware/hardwared.py` 用 `take_onroad_cycle_request()` 處理 `OnroadCycleRequested`（標著 `TOP:`）：openpilot 轉向中（含只有 ALKA 在轉）不重啟 onroad，否則切設定會讓轉向在行駛中斷掉。也要保留 `openpilot/common/hardware/comma/agnos.py` 的重試上限（`FLASH_TRIES`、`SWAP_TRIES`），否則刷 AGNOS 失敗時裝置會永遠停在開機 logo。
- 合併完跑 `openpilot/common/hardware/comma/tests/test_device_map.py`、`openpilot/selfdrive/pandad/tests/test_pandad_flash.py`、`openpilot/selfdrive/ui/installer/tests/test_make_installer.py`、`top/system/tests/test_onroad_cycle.py` 和 `openpilot/common/hardware/comma/tests/test_agnos_tici.py`。
