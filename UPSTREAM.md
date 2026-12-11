# 跟進的官方 commit

每次合併官方後更新這份紀錄。合併方式見各 merge commit 的說明。

## 合併時一定要保留的

- **`openpilot/common/hardware/comma/hardware.h` 的 `{"tici", cereal::InitData::DeviceType::TICI}`**（`get_device_type()` 的對照表，上面有 TOP 的說明）。官方在 3b4077d31b（2026-06-20）把 comma three 從對照表拿掉；少了這行，openpilot 的 C++ 程式和 TOP 自己的安裝程式在 comma three 上一啟動就中止。AGNOS 14 以後的 comma three 只能用 TOP 的安裝程式（installer.comma.ai 給的那支在 comma three 上會中止），所以這行一掉，這些 comma three 就裝不了 TOP。這個檔案合併時有衝突，一律保留這行。`openpilot/common/hardware/comma/tests/test_device_map.py` 會檢查。
- **TOP 的安裝程式**：`tools/release/make_installer.py` 照 `openpilot/selfdrive/ui/installer/installer.cc` 預留的字串（`"?"` 後面 64 個空白）填入 repo 和分支。官方改了這段，`openpilot/selfdrive/ui/installer/tests/test_make_installer.py` 會失敗，要跟著改腳本。通用版只從這個分支（不用 libzmq）的 release 編出來，發佈流程見 `tools/release/remote_release.sh` 開頭的說明。
- **`openpilot/selfdrive/pandad/pandad.py` 的 `flash_usb_pandas()`**，以及 `flash_panda()` 開頭在 comma three 上先呼叫它的那段（上面標著 `TOP:`）。官方 #39089 起，`flash_panda` 一律用 GPIO（STM_RST_N、STM_BOOT0）讓 panda 進 ST 的 DFU 再刷。comma three 的 dos panda（STM32F4，接 USB）在車子 READY 時進不了 DFU（熄火時可以），所以 panda 韌體跟分支不符時（換分支或更新後），會一直出現 `panda didn't enter DFU`：畫面 NO PANDA，約每 7 秒重試一次，每次重置繼電器就響一次。TOP 的做法是：comma three 上有 USB panda 時，照 #39089 以前的方式，讓 app 跳回 bootstub 寫入新韌體（`Panda.flash()`），還開不起來再由 bootstub 自己切進 DFU（`Panda.recover()`）；走 SPI 的 tres、3X、four 照官方。這不是權限問題：AGNOS 20.8 的 USB 裝置是 664 root:root，comma 在 root 群組。官方改了 `flash_panda` 時，要把 comma three 這條路接回去。`openpilot/selfdrive/pandad/tests/test_pandad_flash.py` 會檢查。main-0.11.2 也有同樣的修正。

## main-0.11.3-dev（2026-12-11）

| repo | TOP 分支 | 跟進的官方 commit | 合併前的 TOP 基底 |
|---|---|---|---|
| openpilot | `main-0.11.3-dev` | commaai/openpilot master `4f3eb3f8fe76d8359ff7c14a57489bf269998250`（2026-12-10，mici DMoji: retune pose bias #39611），0.11.3 開發中，AGNOS 20.8，Springbock 模型 | `main-0.11.2` `0bdb187526a07e0468046f9349e73a29ac418c63`（官方 v0.11.2 `6939d172e85e3b91f16d90cc8de72e8f938cc196`）；依序合併官方 master `8f5859c9`、`21a937c1`（12-03）、`ad0171a7`、`c06483b9`（12-05）和 `4f3eb3f8`（12-11） |
| opendbc | `top-0.11.3-dev` | commaai/opendbc `66b4002800e30b0ca28f91f73e7dd872da147c76`（2026-11-25，safety: reset heartbeat mismatches on every engagement #4102），即官方 openpilot master 所 pin 的版本 | `top-0.11.2` `a2ad28a5240c75e7be8175ee9de520c7626b7394` |
| panda | `top-0.11.3-dev` | commaai/panda `2ac5253ddb7f7533b7f082796cb7016ef71fdd1e`（2026-11-27，reflash_internal_panda: support the upstream kernel's GPIO numbering #2494），即官方 openpilot master 所 pin 的版本 | `top-0.11.2` `25250556d28783c7c5b7daf4f453d2d4c144c912` |

其他 submodule（msgq、rednose、teleoprtc、tinygrad）直接用官方 master 的 pin。

作法：比照 StarPilot，保留 chill 為預設、實驗模式為開關；官方的 Autospeed（CurveSpeed、AccelBoost）只在實驗模式作用。

例外：前車的未來軌跡，chill 也照官方 #39445（加上 #39542、#39558）用模型預測的前車加速度加雷達殘差，不再把雷達量到的前車加速度一直外推下去；走走停停時前車加速離開後又煞車，原本會一路追加速再急煞。TOP 的跟車距離比官方近，改從需要 2.0 m/s²（官方 2.5）的煞車就退回雷達軌跡（`LEAD_FALLBACK_RANGE`）。main-0.11.2 也做了同樣的修正。兩個分支都拿掉了 KRKeegan 的起步虛擬車距和 jerk 降權（sDSU 起步前饋已經負責起步加速）。

例外：根目錄的 `common/version.h`。官方 #39536 放的是連到 `openpilot/common/version.h` 的 symlink，TOP 改成一般檔案，只寫基底版本（`"0.11.3"`），由 `tools/release/root_version.sh` 從 `openpilot/common/version.h` 產生，`build_release.sh` 每次重寫。comma four 的 setup 向 installer.comma.ai 下載安裝程式，伺服器讀這個檔案，版本不是單純的 x.y.z（TOP 的 `0.11.3.0 DEV. - ... (CH3 Model)`）或沒有這個檔案就回 409「Incompatible openpilot version.」；comma 3/3X 不檢查。編譯（SConstruct 先找 `#openpilot`）、UI 和 updated 讀的仍是 `openpilot/common/version.h`。main-0.11.2 也一樣（`"0.11.2"`）。

例外：`.lfsconfig` 保留 TOP 的 `url`/`pushurl`（指向 comma 的 Hugging Face），其餘跟官方 #39591 一樣，包括 `fetchexclude = *`。`.lfsconfig` 沒有指向外部的 LFS 伺服器時，GitHub 會要求每個新的 LFS pointer 的物件都在這個 repo 的 GitHub LFS 上，否則拒收 push（GH008）；官方模型只放在 Hugging Face 的 bucket，例如 Springbock 的 `big_driving_tinygrad.pkl`（730 MB）。`fetchexclude = *` 讓一般的 git lfs 一個 LFS 檔都不抓、只留 pointer：少了它，電腦上用一般 git lfs 的 clone 在 `git pull` 時會向舊位址要 bucket 才有的物件，404 之後 checkout 停在一半（2026-12-11 的合併就這樣）。LFS 檔一律由分支自己的 `tools/lfs.sh`（`lfs.py`，只讀 git config，不讀 `.lfsconfig` 的 `fetchexclude`）從 bucket 抓：updated、安裝程式、op.sh、`remote_release.sh` 本來就這樣，電腦上的 clone 跑一次 `./tools/lfs.sh pull`。從 TOP01120 以前的 release 用舊 updater 直接切到開發分支時，LFS 檔會是 pointer，要再跑 `./tools/lfs.sh pull`；沒有 `fetchexclude` 時，同樣的切換會在 bucket 才有的檔案 404。合併官方時這個檔案保留 TOP 的 `url`/`pushurl`，其餘跟官方。

例外：設定裡駕駛個性的說明（`toggles.py`、`top/system/opview_api/settings.py`）。官方 #39585 改成「Relaxed 跟 Standard 同距離、只是加速較緩」，因為官方的 Relaxed 和 Standard 都是 1.45 s；TOP 的 Relaxed 是 1.8 s、Standard 1.35 s，仍保留「Relaxed 離前車較遠」的原說明。

例外：巡航加速的速度誤差，chill 也照官方 #39589 用規劃器的預測車速（`v_desired_filter.x`），轉彎、滑行和加速表的限制仍用實際車速。0.11.2 的巡航算法直接用實際車速，車速的起伏會原樣回到加速命令；Prius v 在 chill、前方沒車、93 km/h 定速時因此以約 1.3 Hz 前後晃（騎馬感）。main-0.11.2 也做了同樣的修正。

## comma three（C3）

**C3 用安裝畫面裝本 fork 的任何 main 分支都要能開機。** C3 的開機鏈跟 main-0.11.2 一樣，寫在 `agnos_tici.json`：xbl、xbl_config、aop、devcfg 用 AGNOS 19.9 的，abl、boot 用 12.8 的（新版 abl 在 C3 上會停在 logo，`INCOMPATIBLE_TICI_ABL` 和 3X/four 原廠的 abl 一律拒刷），只有 system 跟這個分支的 AGNOS（20.8）。兩個分支之間切換只換 system；`agnos.py` 套用 `agnos_tici.json` 裡的每個分區，所以從舊分支用設定切換過來也一樣。本身就帶 12.8 abl 的 AGNOS（release-tici、-c3 分支）照原樣刷。AGNOS 20 以新核心為前提重寫（拿掉 udev、改用 boot.sh）；第一次在 C3 上刷 20.7 時曾不斷重啟，當時用的是 20.7 新的 xbl（f289f018c2fd）配 12.8 的 abl，這個組合現在不會再刷上去（再發生的話，連點逗號清空後先用 SSH 看 `/sys/fs/pstore` 裡有沒有上一次的核心記錄）。

各 main 分支（main、main-0.10.3、main-0.11.0、main-0.11.1、main-0.11.2、main-0.11.3-dev，和 c3）的 `launch_chffrplus.sh` 在 C3 上：
- 換 AGNOS（升級或退回）時，`agnos_update` 在每種機型上都用目前這版 AGNOS 自己的 updater（`/usr/comma/updater`，AGNOS 16 起內建，為它自己那版做的），照常顯示「需要更新」、點 Install 後顯示進度。updater 不帶自己的 UI 函式庫，只能在做它的那版 AGNOS 上跑：跨過 AGNOS 20（換成 raylib_nb）時，分支自己的 updater 兩個方向都會當掉，例如 3X 從官方較新的 release（20.6）裝回 0.11.2，會出現 `module 'pyray' has no attribute 'GuiTextAlignment'` 並停在逗號。C3 從 20 起畫面要經過旋轉器，LD_PRELOAD `tici_rotator.c`；沒有自己 updater 的舊 AGNOS：C3 在 12.8、13.1 用 weston 的 updater（`updater_weston`，舊分支本來就有，新分支加上同一個 LFS 檔），3X/four 用分支自己的。
- updater 沒開始刷就結束（當掉），改由 `agnos_flash` 不顯示畫面直接 `agnos.py --swap`（期間停在開機 logo 幾分鐘），不會一直重跑卡在逗號。C3 另外在 5 分鐘內沒人點 Install 時也這樣做（畫面可能是黑的，或沒人在）；3X/four 的畫面正常，會一直等人點。較舊分支（main 到 main-0.11.1、c3）的 `agnos.py` 改成用到 casync 時才 import 它，獨立刷寫只要標準庫和 requests，在 AGNOS 20 的 Python 上也跑得動。
- 某次下載或刷寫失敗（例如剛開機 WiFi 還沒連上）會自動再試，等同 updater 畫面上的重試。

AGNOS 20 的 modem 服務（`/usr/comma/modem.py`）是為 3X/four 寫的，在 C3 的 EG25 上會打開 SIM 偵測（`AT+QSIMDET=1,0`），C3 沒接偵測腳位，數據機會當成 SIM 被拔掉，SIM 讀取都回 `+CME ERROR: 13`；20.7 另外會設成 ECM（`usbnet` 1，在較舊的 AGNOS 上 usb1 會搶走 WiFi 的預設路由，官方在 20.8 已整個退回 PPP）。數據機會一直記著這些設定，換 AGNOS 版本也還在。所以 `set_tici_gpios` 在放開 hub 之前，用 `/run` 裡的 drop-in 讓 modem 服務改跑 `top/system/hardware/tici_modem_service.py`，到下次重開為止：照跑 AGNOS 自己的 modem.py（20.8 是 PPP），只是 `_configure_modem` 不送 SIM 偵測，並在讀 SIM 之前把 20.7 留下的 ECM 和 SIM 偵測改回來（重置一次）。AGNOS 的 modem.py 如果在 `_configure_modem` 以外的地方動到這些設定（像 20.7 的資料設定），這個服務就不跑，數據機維持原狀：沒有行動網路，但不會變成 ECM。main-0.11.2 啟動時也會改回這兩個設定；更舊的分支沒有這個處理。換 AGNOS 版本時，要用新的 modem.py 重跑 `top/system/hardware/tests/test_tici_modem_service.py`（測試裡附了 20.8 的原檔）。

AGNOS 20 的 `boot.sh` 只替 3X/four 設定 GPIO：C3 的內建 panda 和數據機接在一顆 USB hub 後面，AGNOS 12.x 開機時會把 hub 的 reset（GPIO 30）拉高，20 沒做，所以 panda 進不了 DFU、數據機沒有 IMEI 而無法註冊。`launch_chffrplus.sh` 的 `set_tici_gpios` 補上 GPIO 30，並 export pigeond 要用的 u-blox 腳位（32、33）。註冊改等數據機的 IMEI（`top/system/hardware/tici_modem.py`），沒插 SIM 時直接問數據機；沒註冊成功的 C3 每次啟動都會再試。

官方 UI 改用 CPU 繪圖後（raylib `399a3d3`，openpilot `ed7db706d`），畫面交給顯示旋轉器（sde_rotator）轉成直向；C3 的舊 tici 核心上旋轉器曾經每格都回 EIO，螢幕出不來（AGNOS 20.4 起的 updater 畫面也一樣），到 AGNOS 20.8 同一台 C3 的旋轉器又能用了。`launch_chffrplus.sh` 在 C3 上編譯 `top/system/hardware/tici_rotator.c` 並 `LD_PRELOAD`：
- 預設交給旋轉器。msgq 每送一則訊息就用 SIGUSR2 叫醒訂閱的執行緒（UI 每秒幾百次），落在等旋轉完成的期間，核心就記一行 `<SDEROT_ERR> fail dqbuf ... r:-512` 再重等，每秒約 90 行，journald 吃掉約 10% 的核心、rlog 每分鐘多約 5 MB；等待期間先擋住 SIGUSR2，等完馬上送達。
- 旋轉器有一格失敗（raylib 丟掉那一格並重啟佇列），之後就改由 CPU 做同樣的旋轉，螢幕照樣出得來。實測 C3 用旋轉器時 UI 每格省約 12 ms CPU（87% → 70%）。
- `/data/tici_cpu_rotator` 一律用 CPU；`/data/tici_hw_rotator` 只用旋轉器、失敗也不換（測試用）；`/data/tici_display_rot180` 畫面再轉 180 度。

之後官方再改 raylib 的 COMMA 顯示路徑時要一起檢查。

## 開機時的保護（參考 ajouatom/openpilot carrot-wip）

- 時間下限（`clock_floor`）：斷電後裝置可能從很舊的時間開機（C3 從 AGNOS 映像的時間），在 NTP 連上前 HTTPS（AGNOS 下載、git）會把憑證當成「尚未生效」，SCons 也會看到「未來的檔案」。開機時如果時間比目前程式碼最後一個 commit 還早，就調到那個 commit 的時間，只會往前，不會往回；之後交給 NTP。
- 編譯中斷復原（`build_openpilot`）：安裝後第一次在車機上編譯要好幾分鐘，途中熄火斷電，SCons 放進快取（`/data/scons_cache`）的檔案可能只寫了一部分，之後每次都會拿來用。編譯期間 `/data/top_build.interrupted` 存在；下次開機若還在，就刪掉它之後寫進快取的檔案和 `.sconsign.dblite`，用其餘的快取重新編譯（時間被往回撥過就整個快取重來）。
- 認不出機型就不刷 AGNOS（參考 StarPilot testing 的 `AGNOS_UPDATE_POLICY=retain`）：裝置型號（`/sys/firmware/devicetree/base/model`）不是 `comma tici`、`comma tizi`、`comma mici` 時，`launch_chffrplus.sh` 保留現有的 AGNOS 照常啟動；`agnos.py` 的 `load_manifest` 也會在讀寫任何分區之前拒絕（`check_hardware`），所以 updater、`updated` 的背景下載、切換分支都不會刷。沒有 `/AGNOS` 的 PC 不受影響。
- 沒有照搬的：port 6999 的復原網頁終端機（沒有認證、對所有網路開放）、強制開 SSH 並放入公開的 setup 金鑰、開機時從網路 pip 安裝套件、不詢問就刷 AGNOS。C3 的效能調整（鏡頭前處理移到內建 GPU、UI 核心）在我們這裡不適用：沒有外接 eGPU 時前處理本來就在內建 GPU，UI 也已由官方固定在自己的核心，C3 多出的是 `tici_rotator.c` 的 CPU 旋轉，量過之後改成預設交給旋轉器（見上）。

## 駕駛模型清單

設定 → TOP 的「駕駛模型」從清單選模型：原廠模型一定在第一個，其他的來自裝置安裝來源 repo（`GitRemote`）的 `models` 分支上的 `driving_models.json`（`manifest_url()`；裝置還沒抓到時用 `top/selfdrive/modeld/driving_models.json`）：從公開 repo 裝的抓公開 repo 的清單，測試機抓測試 repo 的，程式碼裡不寫帳號。`remote_release.sh publish` 會把測試 repo 的 `models` 分支一起推到公開 repo，只更新清單時用 `remote_release.sh publish`（不帶分支）。每一項是一個 ONNX 的下載位址、sha256 和大小；`model_manager` 透過非計量網路下載、用這個分支的 tinygrad 編譯（啟用中暫停），好了以後在車停著且未啟用時重啟 onroad 讓 modeld 載入，載入失敗就用原廠模型。新增模型只要改清單。

合併官方時，如果 modeld 的輸入輸出變了（`parse_model_outputs.py`、`ModelState.run` 填的輸入、warp 尺寸），把 `driving_models.py` 的 `GENERATION` 加一，清單裡只把適用新 modeld 的項目改成新的 generation；舊 generation 的項目在新分支上不會出現，已選的會退回原廠模型。改了 SConscript 的編譯旗標要一起改 `QCOM_COMPILE_FLAGS`（有測試檢查）。

sunnypilot 自家的模型（像 Chronos）多一個 `light_img` 輸入：主相機另外裁一張 512×256 的紅綠燈視角（`top/selfdrive/modeld/light_warp.py`，跟 sunnypilot modeld_v2 的 `light_frame.py` 同一個視角），SConscript 為每種相機多編一組 `driving_lightwarp_*.pkl`，modeld 遇到有這個輸入的模型才會用。模型多出來的遞迴狀態（`state_*` 搭配 `next_state_*` 輸出）modeld 本來就會自動接上。
