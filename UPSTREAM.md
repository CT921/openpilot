# 跟進的官方 commit

每次合併官方後更新這份紀錄。合併方式見各 merge commit 的說明。

## 合併時一定要保留的

- **`openpilot/common/hardware/comma/hardware.h` 的 `{"tici", cereal::InitData::DeviceType::TICI}`**（`get_device_type()` 的對照表，上面有 TOP 的說明）。官方在 3b4077d31b（2026-06-20）把 comma three 從對照表拿掉；少了這行，openpilot 的 C++ 程式和 TOP 自己的安裝程式在 comma three 上一啟動就中止。AGNOS 14 以後的 comma three 只能用 TOP 的安裝程式（installer.comma.ai 給的那支在 comma three 上會中止），所以這行一掉，這些 comma three 就裝不了 TOP。這個檔案合併時有衝突，一律保留這行。`openpilot/common/hardware/comma/tests/test_device_map.py` 會檢查。
- **TOP 的安裝程式**：`tools/release/make_installer.py` 照 `openpilot/selfdrive/ui/installer/installer.cc` 預留的字串（`"?"` 後面 64 個空白）填入 repo 和分支。官方改了這段，`openpilot/selfdrive/ui/installer/tests/test_make_installer.py` 會失敗，要跟著改腳本。通用版只從這個分支（不用 libzmq）的 release 編出來，發佈流程見 `tools/release/remote_release.sh` 開頭的說明。
- **`openpilot/selfdrive/pandad/pandad.py` 的 `flash_usb_pandas()`**，以及 `flash_panda()` 開頭在 comma three 上先呼叫它的那段（上面標著 `TOP:`）。官方 #39089 起，`flash_panda` 一律用 GPIO（STM_RST_N、STM_BOOT0）讓 panda 進 ST 的 DFU 再刷。comma three 的 dos panda（STM32F4，接 USB）在車子 READY 時進不了 DFU（熄火時可以），所以 panda 韌體跟分支不符時（換分支或更新後），會一直出現 `panda didn't enter DFU`：畫面 NO PANDA，約每 7 秒重試一次，每次重置繼電器就響一次。TOP 的做法是：comma three 上有 USB panda 時，照 #39089 以前的方式，讓 app 跳回 bootstub 寫入新韌體（`Panda.flash()`），還開不起來再由 bootstub 自己切進 DFU（`Panda.recover()`）；走 SPI 的 tres、3X、four 照官方。這不是權限問題：AGNOS 20.8 的 USB 裝置是 664 root:root，comma 在 root 群組。官方改了 `flash_panda` 時，要把 comma three 這條路接回去。`openpilot/selfdrive/pandad/tests/test_pandad_flash.py` 會檢查。main-0.11.2 也有同樣的修正。
- **`openpilot/system/hardware/hardwared.py` 處理 `OnroadCycleRequested` 時走 `top/system/onroad_cycle.py` 的 `take_onroad_cycle_request()`**（上面標著 `TOP:`，SubMaster 多訂 `topControlsState`）。openpilot 正在轉向時（engaged，或只有 ALKA 在轉）不重啟 onroad，請求留到停止轉向後再處理。否則重啟會讓轉向在行駛中斷掉。設定頁會重啟的開關在轉向時已經鎖住（官方的見下面「其他改到官方檔案的地方」），這裡是最後一道：模型切換（modeld、model manager）自己發的請求，和官方以後新增、還沒鎖的設定，都會等到停止轉向。官方改了這段時，要把這個檢查接回去。`top/system/tests/test_onroad_cycle.py` 會檢查。
- **`openpilot/common/hardware/comma/agnos.py` 的 `flash_and_swap()` 和 `swap()` 的重試上限**（`FLASH_TRIES`、`SWAP_TRIES`）。官方的 `--swap` 驗證不過就一直重刷、`abctl` 失敗就一直重試，加上 `launch_chffrplus.sh` 的 `agnos_flash` 重試，裝置會永遠停在開機 logo。官方改了這兩段時，要把上限接回去。`openpilot/common/hardware/comma/tests/test_agnos_tici.py` 會檢查。

## 其他改到官方檔案的地方

上面以外，review 修正（F-xx 是 review 的編號）還改了這些官方檔案。合併有衝突時照這裡接回去，括號裡的測試會檢查：

- `openpilot/selfdrive/pandad/pandad.py` 的 `forced_flash()`：行駛中（不是 `IsOffroad`）拒絕設定頁的「刷寫 Panda」，寫 `refused: onroad`；panda 回報 ignition 時也拒絕（`panda_ignition()`，讀不到就只看 IsOffroad），寫 `refused: ignition on`。`main()` 開頭用 `drop_stale_flash_request()` 丟掉 pandad.py 啟動前留下的請求（F-11；`test_pandad_flash.py`）。請求（`PandaFlashRequest`，FLOAT）存的是 pandad.py 最晚要接手的 `time.monotonic()`：`take_flash_request()` 丟掉過期的，接手時把 `PandaFlashResult` 寫成 `taken`，按鈕看到才改等結果，所以不會在按鈕回報失敗之後才開始刷（B-67）。
- `openpilot/system/webrtc/webrtcd.py`：Host／Origin 只接受裝置自己的位址或區網名稱（`top/system/local_host.py`）、request body 最多 1 MiB、連線 60 秒沒有收送就關掉（`SOCKET_TIMEOUT`）；`WebrtcdHandler` 繼承 `top/system/request_deadline.py` 的 `RequestDeadline`：request 從進來到開始回覆最多 60 秒，一點一點送的 request 會被切斷、不處理，開始回覆後不限（F-25、F-27；`test_opview_api.py`、`test_local_host.py`、`test_request_deadline.py`）。
- `openpilot/system/manager/process.py`：`NativeProcess` 也接受 `restart_if_crash`；`process_config.py` 的 fleetmanager、mapd，以及 mapd_manager、model_manager、locationd_llk 用它，mapd 另外要有 `OsmLocal`（選了地圖區域）才跑（F-31、F-40、B-76；`test_restart_crashed.py`、`test_process_config_top.py`）。
- `openpilot/system/hardware/power_monitoring.py`：`busy_offroad()`：模型下載/編譯中或更新中，offroad 開機時間從 `MAX_TIME_OFFROAD_S` 延到 `MAX_TIME_OFFROAD_BUSY_S`。`DrivingModelStatus` 要帶 `t`（model_manager 忙碌時每 30 秒重寫），超過 `BUSY_MODEL_STALE_S` 就不算忙，死掉的 model_manager 留下的狀態不會每次都讓裝置多開一小時（B-76；`test_power_monitoring.py`）。
- `openpilot/selfdrive/modeld/modeld.py`：自選模型（F-09、B-07；`test_driving_models.py`、`test_model_checks.py`）：
  - 載入時先比對輸入輸出（`model_checks.interface_problems`：host 填的 desire/traffic_convention/action_t 要是 8/2/2 個 float32、light_img 要 uint8，lane_lines_prob/meta/lead_prob 寬度要剛好、action 至少 2），warmup 的輸出再走一遍 `get_action_from_model`、`fill_model_msg`、`fill_driving_model_data`、`fill_pose_msg`（`exercise_outputs`，含 finite 檢查）。載不起來就 `discard_failed_compile()` 丟掉編譯檔、重編一次，期間用原廠模型。
  - `ModelState.check_finite`：自選模型每幀都檢查輸出是否 finite（原本只有 chestnut）。行駛中出錯（主迴圈 except 的 `picked_failed`）就丟掉/放棄它、當場換原廠模型，不讓 modeld 一直重啟。
  - `compile_loaded()` 延到自選模型發佈 `LOADED_AFTER_FRAMES` 幀後才呼叫（`PickedModel.frame_published`），不是一載入就清 failed marker。第二次失敗時 marker 寫 `gave up`，modeld 不再載入、model_manager 不再重編（狀態 `given_up`）；設定裡重新選它（同一個也行）會用現有的編譯檔再試一次（`retry_given_up`），再失敗就直接放棄、不重編。
  - 官方改了 `fill_model_msg`/`get_action_from_model` 讀的輸出或 host 輸入時，`model_checks.py` 的 `HOST_INPUT_SIZES`/`OUTPUT_WIDTHS` 要跟著改（`GENERATION` 也要加一）。
- `openpilot/selfdrive/controls/plannerd.py`：Speed Limit Assist 的按鈕只在 `selfdriveStateTOP` 有新訊息時更新（F-07；`test_speed_limit_assist.py`）。
- `openpilot/selfdrive/controls/plannerd.py`：兩個 GPS 服務（`gpsLocationExternal`、`gpsLocation`，`GPS_SERVICES`）都訂閱，排除在有效性檢查之外；速限和 SCC-M 讀實際有在送的那一個（`top/selfdrive/controls/lib/speed_limit/helpers.py` 的 `gps_service`）。原本只訂閱開始時 `UbloxAvailable` 對應的那一個，控制器各自再讀一次，讀到的不同或之後切換時，地圖速限和 SCC-M 整趟失效（B-27；`test_gps_service.py`）。合併時官方若改了 plannerd 的 GPS 訂閱，保留兩個都訂閱。
- `openpilot/selfdrive/controls/lib/latcontrol_torque.py`：NNFF 算出不是數字（NaN、inf）時，兩個 PID 重來，改用官方的扭矩控制器直到解除；`update_torque_parameters()` 的 latAccelFactor、latAccelOffset、friction 有一個不是數字，或 latAccelFactor ≤ 0，三個都不收、保留原值，跟上一組沒用的值相同就不再記 log（中間來過正常值也不重置）；latAccelFactor、friction 超出 torqued 自己的範圍（車子離線值的 ±50%、±80%，`TORQUED_*_SANITY`，等於 torqued 的 qlog sanity）也不收。`takes_torqued_values()`：useParams 為 false 時，只有 NN 路徑在跑（`use_nn`）才用 torqued 的值（F-22；`test_latcontrol.py`）。
- `openpilot/selfdrive/controls/controlsd.py`：torqued 的值用 `LaC.takes_torqued_values(useParams)` 決定，不再每秒讀 NNFF 參數（NNFF 開但這台車沒有 NN 模型時，原本也會用 torqued 不建議用的值；torqued、lagd 用 `nnff_active()`，判定一致）（F-22；`test_latcontrol.py`）。
- `openpilot/selfdrive/controls/lib/drive_helpers.py` 的 `clip_curvature()`、`controlsd.py`、`latcontrol.py`／`latcontrol_pid.py`／`latcontrol_torque.py`／`latcontrol_curvature.py` 的 `reset_integrals()`：一幀 NaN 或 inf 的曲率（自選模型、maneuver plan、lane centering）或 roll 不再讓橫向整趟失效。官方 `clip_curvature()` 用上一幀曲率算上下限，NaN 之後每幀都是 NaN，解除也救不回；PID 積分解除時也不重設（官方也是）。不是有限值的輸入當作這一幀沒有要求，上一幀曲率是 NaN 就從量到的曲率重來，扭矩輸出不是有限值就重設積分和請求歷史。controlsd 換掉的非有限值，每種最多每 10 秒記一筆 log（`top/selfdrive/controls/lib/not_finite_log.py`），不再每幀洗版（B-01；`test_lateral_not_finite.py`、`test_lane_centering.py`、`test_not_finite_log.py`）。
- `openpilot/selfdrive/controls/lib/longitudinal_planner.py`：巡航加速度的減速下限取所有啟用中的 SCC／SLA 控制器要的減速（`LongitudinalPlannerTOP._decel_floor()`），最多到 `A_TOP_TARGET_MIN`（-1.2），不再只取 v_target 最低的那一個。SLA 原本交出自己上一幀的輸出，最多只煞到官方的 -0.5，到不了 resolver 以 -1.0 算的速限；set speed 或 SLA 比彎道目標低一點時，彎道要的煞車也被丟掉（B-02、B-03；`top/selfdrive/controls/lib/tests/test_decel_floor.py`）。
- `openpilot/selfdrive/controls/lib/longitudinal_planner.py`：carState 的 vCruise 用 TOP 的 `set_speed_kph()` 判斷，-1（車上沒有設定速度）、NaN、inf 跟官方的未設定（255）一樣當作未初始化。原本 -1 讓巡航往 -0.28 m/s 煞，NaN 讓巡航加速度一直是 NaN、SCC／SLA 永遠排不到第一（B-28；`top/selfdrive/controls/lib/tests/test_planner_messages.py`）。
- `openpilot/selfdrive/controls/lib/longitudinal_planner.py` 的 sng_e2e：停車時（前方有車，或判斷是紅燈）把 ExperimentalMode 打開，畫面看得到；車子開動（離開靜止 0.5 s）後關掉；停著時只有「停下時就在前面的那台前車」開走（雷達一路追著、中間沒有跳動，比停下時遠 1.5 m 且超過 5 m、超過 3 km/h 持續 0.3 s，`top/selfdrive/controls/lib/sng_lead.py`）才關掉、交給 ACC 跟上，其餘由模型決定。12/17 以前任何前車超過 5 m、3 km/h 或綠燈（模型路徑）就關掉：機車鑽到前面的機車停等區會被當成前車開走（或讓紅燈判斷消失），ACC 就在紅燈時往前開；d983eb69 改成全交給模型後，塞車時前車慢慢開走，模型一直不放（00000023--26/--27/--30，駕駛踩油門）。`openpilot/common/params_keys.h` 的 `SngExperimental` 記住是 sng 打開的：plannerd 重啟或斷電時還開著，下次啟動會關掉。車子開動後一律關掉、改回 ACC，不管是誰打開的（TOP01130 也是；12/12 不動參數，開著的就整趟都在實驗模式）（`top/selfdrive/controls/tests/test_sng_e2e.py`）。
- `openpilot/selfdrive/controls/lib/desire_helper.py`：TOP 的 nudgeless 自動變道（打方向燈 0.5 秒後自己變道）。preLaneChange 中駕駛踩煞車、往反方向打方向盤時重新計時；方向燈直接換邊時，新的一邊重新等 0.5 秒、重新看那一邊的盲點（B-10；`top/selfdrive/controls/tests/test_desire_helper.py`）。
- `openpilot/selfdrive/car/card.py`：寫完 CarParams 後呼叫 `top/selfdrive/car/car_model_check.py` 的 `check_car_model()`：設定裡強制的車型和車子 ECU 韌體對到的車不同時，設 `Offroad_CarModelMismatch` 離線警示（`alerts_offroad.json`、`params_keys.h` 各加一筆）（F-14；`test_car_model_check.py`）。
- `openpilot/selfdrive/car/cruise.py`：`update_v_cruise()` 多一個 `reverse_acc`（ReverseAccChange：openpilot 自己設巡航速度的車，短按、長按的步進對調；Toyota 的步進由車子決定，走 opendbc 的旗標）。大的步進和官方一樣是 5（km/h 或 mph），TOP 原本公制是 10：開關關閉時是長按，打開時（預設）是短按。現有非 Toyota、openpilot 自己設速度的公制使用者會感覺到，發布說明要寫（F-18；`test_top_cruise_step.py`）。
- `openpilot/selfdrive/car/cruise.py` 的 Speed Limit Assist 設定速度（`update_speed_limit_assist_v_cruise_non_pcm/pcm`）：沒有速限（`speed_limit_final_last_kph` 是 0）時不設（`speed_limit_final_last_valid`）。原本 SLA 在沒有速限時變成 active，會把巡航速度設成 `v_cruise_min`（0），規劃器就往 0 煞（B-19；`test_speed_limit_assist.py` 的 `test_cruise_helper_not_set_to_no_limit`）。
- `openpilot/common/params_keys.h`：加 `OsmDownloadIncomplete`（B-29：`top/mapd/mapd_manager.py` 記錄最後一次地圖下載還沒完整下載完，離線警示 `Offroad_OSMUpdateRequired` 一直亮到重新下載完；`test_mapd_cleanup.py`）。
- `openpilot/common/hardware/comma/amplifier.py`：沒有設定的機型不動擴大機，不再 KeyError 讓 hardwared 一啟動就當（F-72；`top/system/hardware/tests/test_amplifier_model.py`）。
- `openpilot/selfdrive/ui/layouts/settings/device.py`、`mici/.../device_layout.py`：「刷寫 Panda」要熄火才能按（`top/system/flash_panda.py` 的 `flash_allowed()`，F-11；`test_pandad_flash.py`）。確認時、`flash_panda.py` 停掉 ./pandad 之前（從 pandaStates 讀 ignition）、刷完要重開機之前都會再查一次，車子已發動就不重開（B-67）。
- 會重啟 openpilot 的官方設定，官方只在 engaged 時鎖，TOP 在 ALKA 單獨轉向時也鎖（`top_common.py` 的 `restart_locked()`，F-17；`test_top_restart_lock.py`）：
  - `openpilot/selfdrive/ui/layouts/settings/toggles.py`：啟用 openpilot、錄車內鏡頭、錄音。鎖改成即時判斷（lambda），因為這頁只在 engaged 變化時更新。
  - `openpilot/selfdrive/ui/layouts/settings/developer.py`：openpilot 縱向控制（Alpha），開關和確認對話框都檢查（對話框開著時可能開始轉向）。
  - `openpilot/selfdrive/ui/layouts/settings/device.py`：重設校正（按下時和確認時都檢查）。
  - `mici/.../driving.py`：啟用 openpilot。`mici/.../developer.py`：縱向／橫向操控模式、縱向控制（Alpha，確認頁也檢查）。
  - `mici/.../device_layout.py`：錄車內鏡頭、錄音；重設校正（`EngagedConfirmationButton(..., restart=True)`）。
  - 重開機、關機、強制離線、移除 openpilot 只看 engaged：這些是確認後要整個停掉 openpilot，結果是預期的；設定開關則是改設定時順便重啟，使用者不一定預期。tici 的移除 openpilot 官方沒鎖，TOP 補成跟 mici 一樣（`openpilot/selfdrive/ui/layouts/settings/software.py`，按鈕和確認都檢查）。刷寫 Panda 本來就要熄火（上一條）。
  - 測試逐頁數這些檔案（加上 software.py、TOP 的 top.py）裡的鎖（只看 engaged 的、轉向鎖、即時判斷的），合併拿掉或改回只看 engaged 會失敗。它只看這幾頁的文字：設定從需要重啟的清單拿掉、或在其他頁新增設定，抓不到，要靠各自的行為測試；數字對不上時先看是不是官方新增了要重啟的設定。
- `openpilot/selfdrive/test/longitudinal_maneuvers/maneuver.py`：`_make_messages()` 多送 carControl、carStateTOP、liveMapDataTOP、gpsLocation、gpsLocationExternal（TOP 的 planner 讀這些）。這些測試給 planner 的是 dict 不是 SubMaster，所以 TOP planner 路徑上的程式不能只靠 `sm.alive`／`sm.valid`（speed_limit_resolver 的 `current()` 把 dict 當成訊息都是新的）。這組測試要 acados、本機跑不了；`top/selfdrive/controls/lib/tests/test_planner_messages.py` 用同一組服務在本機跑 TOP planner，官方改了訊息清單它會失敗（F-15 後的 CI 失敗）。
- `launch_chffrplus.sh`：`lite_env`（`LITE` 是空的或 0 就不算 lite，F-71）、`agnos_update` 的等待上限、`agnos_flash` 的次數上限（見上面 comma three 一節；`test_launch_recovery.py`、`test_launch_updater.py`）。
- `openpilot/cereal/messaging/__init__.py`：`wait_for_readers_to_update` 的 `timeout` 型別改成 `float`（呼叫端傳小數，ty 會報錯）。
- `scripts/lint/lint.sh`：ruff、ty 和其他檢查也掃 `top/`，大檔上限 2500 KB（F-12）。

process replay 在 fork 上不跑（`tests.yaml` 的 `if: github.repository == 'commaai/openpilot'`，官方的 ci-artifacts 參考檔不在 fork 上），所以 controls、cereal schema 這些改動沒有 replay 的回歸基準（F-13）。取而代之的是 `top/` 和各檔案旁的單元測試，以及用實車 rlog 跑的模擬；改到控制的合併，要在實車上看過再發布。

## main-0.11.3-dev（2026-12-17）

| repo | TOP 分支 | 跟進的官方 commit | 合併前的 TOP 基底 |
|---|---|---|---|
| openpilot | `main-0.11.3-dev` | commaai/openpilot master `6c03e6e9c2501340804721e3d69432996ac21758`（2026-12-16，modeld: run the big model on chestnut again #39650），官方已發布 1.0，TOP 跟著改成 `1.0.0.0`（release 分支 TOP1000），AGNOS 20.8，Scarab 模型 | `main-0.11.2` `0bdb187526a07e0468046f9349e73a29ac418c63`（官方 v0.11.2 `6939d172e85e3b91f16d90cc8de72e8f938cc196`）；依序合併官方 master `8f5859c9`、`21a937c1`（12-03）、`ad0171a7`、`c06483b9`（12-05）、`4f3eb3f8`（12-11）和 `6c03e6e9`（12-17） |
| opendbc | `top-0.11.3-dev` | commaai/opendbc `66b4002800e30b0ca28f91f73e7dd872da147c76`（2026-11-25，safety: reset heartbeat mismatches on every engagement #4102），即官方 openpilot master 所 pin 的版本 | `top-0.11.2` `a2ad28a5240c75e7be8175ee9de520c7626b7394` |
| panda | `top-0.11.3-dev` | commaai/panda `2ac5253ddb7f7533b7f082796cb7016ef71fdd1e`（2026-11-27，reflash_internal_panda: support the upstream kernel's GPIO numbering #2494），即官方 openpilot master 所 pin 的版本 | `top-0.11.2` `25250556d28783c7c5b7daf4f453d2d4c144c912` |

其他 submodule（msgq、rednose、teleoprtc、tinygrad）直接用官方 master 的 pin。

作法：比照 StarPilot，保留 chill 為預設、實驗模式為開關；官方的 Autospeed（CurveSpeed、AccelBoost）只在實驗模式作用。

例外：前車的未來軌跡，chill 也照官方 #39445（加上 #39542、#39558）用模型預測的前車加速度加雷達殘差，不再把雷達量到的前車加速度一直外推下去；走走停停時前車加速離開後又煞車，原本會一路追加速再急煞。TOP 的跟車距離比官方近，改從需要 2.0 m/s²（官方 2.5）的煞車就退回雷達軌跡（`LEAD_FALLBACK_RANGE`）。main-0.11.2 也做了同樣的修正。兩個分支都拿掉了 KRKeegan 的起步虛擬車距和 jerk 降權（sDSU 起步前饋已經負責起步加速）。

例外：MPC 的危險區和平滑權重（`long_mpc.py`）。官方 `LEAD_DANGER_FACTOR` 0.75，TOP 0.9；距離比舒適距離近時（`CLOSE_RELIEF_BP`，障礙物距離 ÷ 舒適距離 0.7–1.0），`A_CHANGE_COST` 乘上 0.1–1.0（jerk 不變），每輪在 `update()` 算出障礙物後重設權重。TOP 的跟車距離比官方近，危險區又要到 0.75 才作用，前車慢慢減速或停止加速時，plan 綁著上一輪的加速度慢慢改，距離一路縮短（TOP01130 rlog 00000012--38/--55：23–30 km/h 時只剩 6–7 m，前車 -2 m/s² 一煞，駕駛接手後最近 2.6/3.7 m）。閉迴路重播（不接手）1.5/2.8 m → 3.2/5.2 m；走走停停模擬比 -2.5 急的煞車 5 → 1、起步不變；官方 adversarial maneuver 全過（最近 1.3 → 3.6 m）。`test_longitudinal.py` 加了這兩種情境（`create_close_follow_maneuvers`，最近距離至少停車距離減 1.3 m）。前車沒有在靠近、也沒有在煞車時（`LEAD_EASE_T`：前車 1 秒後的速度〔含它的加速度〕比本車慢 1 m/s 到同速之間漸進；前車減速 -0.3 到 -1 m/s² 之間漸漸取消），這兩項漸漸退回官方的（不減權重、0.75），用決定障礙物的那台雷達前車判斷（`get_lead_ease`）：00000015--33 有車在 5.7 m 切入、跟本車差不多快且在加速，計畫還是 -0.96，駕駛踩了油門（重播 -0.68；--31 的切入 -0.74 → -0.57）；--38/--55 不接手重播 3.88/4.75 → 3.74/4.73 m，走走停停模擬與起步不變，官方 adversarial maneuver 全過（最近 3.52 → 3.50 m）。合併官方時，官方改了 `set_weights`/`set_cost_weights` 或危險區，要把這兩項接回去。aggressive 的 `T_FOLLOW` 是 0.9（main-0.11.2 是 1.0）。

例外：TOP 的下坡功能讀的 pitch（`top/selfdrive/controls/lib/pitch_offset.py`）。官方 locationd（deviceMotion）經外參校正的 pitch，比 GPS 爬升率 ÷ 車速和 locationd_llk（有 GPS）一直多約 0.02–0.035 rad（偏上坡），行進或停車都一樣（comma three 和 3X，六段 rlog）：真的 -5% 下坡讀成 -2%，long MPC 的下坡加距離和加停車距離（從 2–3% 起）沒作用。controlsd 拿 locationd_llk（gpsOK 且 valid 時）當參考，學這個偏移（外參要已校準、pitch 要來自跟這筆 llk 同時的 deviceMotion，`learn_now()`）（20 s 平均，冷啟動 5 s），存在 `PitchOffset` param；`topControlsState.pitch` 是扣掉偏移的 pitch。改到官方檔案的地方：`controlsd.py`（訂閱 liveLocationKalman，不列入檢查；給 LongControl/Smooth Stops 的 pitch；發布 topControlsState.pitch）、`plannerd.py`（訂閱 topControlsState，不列入檢查）、`longitudinal_planner.py`（MPC 的 `pitch_rad` 用 `top_pitch()`，沒有 topControlsState 時退回 carControl 的；官方的 coast accel 仍用 carControl 的 pitch）、`maneuver.py`（送 topControlsState）。第 38 段閉迴路重播：不接手的最近距離 3.2 → 4.1 m。

例外：根目錄的 `common/version.h`。官方 #39536 放的是連到 `openpilot/common/version.h` 的 symlink，TOP 改成一般檔案，只寫基底版本（`"1.0.0"`），由 `tools/release/root_version.sh` 從 `openpilot/common/version.h` 產生，`build_release.sh` 每次重寫。comma four 的 setup 向 installer.comma.ai 下載安裝程式，伺服器讀這個檔案，版本不是單純的 x.y.z（TOP 的 `1.0.0.0 DEV. - ... (Scarab Model)`）或沒有這個檔案就回 409「Incompatible openpilot version.」；comma 3/3X 不檢查。編譯（SConstruct 先找 `#openpilot`）、UI 和 updated 讀的仍是 `openpilot/common/version.h`。main-0.11.2 也一樣（`"0.11.2"`）。

例外：`.lfsconfig` 保留 TOP 的 `url`/`pushurl`（指向 comma 的 Hugging Face），其餘跟官方 #39591 一樣，包括 `fetchexclude = *`。`.lfsconfig` 沒有指向外部的 LFS 伺服器時，GitHub 會要求每個新的 LFS pointer 的物件都在這個 repo 的 GitHub LFS 上，否則拒收 push（GH008）；官方模型只放在 Hugging Face 的 bucket，例如 Springbock 的 `big_driving_tinygrad.pkl`（730 MB）。`fetchexclude = *` 讓一般的 git lfs 一個 LFS 檔都不抓、只留 pointer：少了它，電腦上用一般 git lfs 的 clone 在 `git pull` 時會向舊位址要 bucket 才有的物件，404 之後 checkout 停在一半（2026-12-11 的合併就這樣）。LFS 檔一律由分支自己的 `tools/lfs.sh`（`lfs.py`，只讀 git config，不讀 `.lfsconfig` 的 `fetchexclude`）從 bucket 抓：updated、安裝程式、op.sh、`remote_release.sh` 本來就這樣，電腦上的 clone 跑一次 `./tools/lfs.sh pull`。從 TOP01120 以前的 release 用舊 updater 直接切到開發分支時，LFS 檔會是 pointer，要再跑 `./tools/lfs.sh pull`；沒有 `fetchexclude` 時，同樣的切換會在 bucket 才有的檔案 404。合併官方時這個檔案保留 TOP 的 `url`/`pushurl`，其餘跟官方。

例外：設定裡駕駛個性的說明（`toggles.py`、`top/system/opview_api/settings.py`）。官方 #39585 改成「Relaxed 跟 Standard 同距離、只是加速較緩」，因為官方的 Relaxed 和 Standard 都是 1.45 s；TOP 的 Relaxed 是 1.8 s、Standard 1.35 s，仍保留「Relaxed 離前車較遠」的原說明。

例外：巡航加速的速度誤差，chill 也照官方 #39589 用規劃器的預測車速（`v_desired_filter.x`），轉彎、滑行和加速表的限制仍用實際車速。0.11.2 的巡航算法直接用實際車速，車速的起伏會原樣回到加速命令；Prius v 在 chill、前方沒車、93 km/h 定速時因此以約 1.3 Hz 前後晃（騎馬感）。main-0.11.2 也做了同樣的修正。

## comma three（C3）

**C3 用安裝畫面裝本 fork 的任何 main 分支都要能開機。** C3 的開機鏈跟 main-0.11.2 一樣，寫在 `agnos_tici.json`：xbl、xbl_config、aop、devcfg 用 AGNOS 19.9 的，abl、boot 用 12.8 的（新版 abl 在 C3 上會停在 logo，`INCOMPATIBLE_TICI_ABL` 和 3X/four 原廠的 abl 一律拒刷），只有 system 跟這個分支的 AGNOS（20.8）。兩個分支之間切換只換 system；`agnos.py` 套用 `agnos_tici.json` 裡的每個分區，所以從舊分支用設定切換過來也一樣。本身就帶 12.8 abl 的 AGNOS（release-tici、-c3 分支）照原樣刷。AGNOS 20 以新核心為前提重寫（拿掉 udev、改用 boot.sh）；第一次在 C3 上刷 20.7 時曾不斷重啟，當時用的是 20.7 新的 xbl（f289f018c2fd）配 12.8 的 abl，這個組合現在不會再刷上去（再發生的話，連點逗號清空後先用 SSH 看 `/sys/fs/pstore` 裡有沒有上一次的核心記錄）。

各 main 分支（main、main-0.10.3、main-0.11.0、main-0.11.1、main-0.11.2、main-0.11.3-dev，和 c3）的 `launch_chffrplus.sh` 在 C3 上：
- 換 AGNOS（升級或退回）時，`agnos_update` 在每種機型上都用目前這版 AGNOS 自己的 updater（`/usr/comma/updater`，AGNOS 16 起內建，為它自己那版做的），照常顯示「需要更新」、點 Install 後顯示進度。updater 不帶自己的 UI 函式庫，只能在做它的那版 AGNOS 上跑：跨過 AGNOS 20（換成 raylib_nb）時，分支自己的 updater 兩個方向都會當掉，例如 3X 從官方較新的 release（20.6）裝回 0.11.2，會出現 `module 'pyray' has no attribute 'GuiTextAlignment'` 並停在逗號。C3 從 20 起畫面要經過旋轉器，LD_PRELOAD `tici_rotator.c`；沒有自己 updater 的舊 AGNOS：C3 在 12.8、13.1 用 weston 的 updater（`updater_weston`，舊分支本來就有，新分支加上同一個 LFS 檔），3X/four 用分支自己的。
- updater 沒開始刷就結束（當掉），改由 `agnos_flash` 不顯示畫面直接 `agnos.py --swap`（期間停在開機 logo 幾分鐘），不會一直重跑卡在逗號。C3 另外在 5 分鐘內沒人點 Install 時也這樣做（畫面可能是黑的，或沒人在）；3X/four 的畫面正常，等人點 30 分鐘（`AGNOS_UPDATER_WAIT`），沒人點或 updater 卡住也一樣改由 `agnos_flash` 刷（以前會一直等，停在開機 logo）。updater 已經開始刷（`agnos.py --swap` 在跑）就等它刷完，不管多久；剛好在時限到的那一刻點 Install 也一樣。刷完失敗、updater 停在失敗畫面時，刷寫結束 60 秒後（`AGNOS_UPDATER_DONE_WAIT`）改由 `agnos_flash` 刷，不再一直停在那個畫面。較舊分支（main 到 main-0.11.1、c3）的 `agnos.py` 改成用到 casync 時才 import 它，獨立刷寫只要標準庫和 requests，在 AGNOS 20 的 Python 上也跑得動。
- 某次下載或刷寫失敗（例如剛開機 WiFi 還沒連上）會自動再試，等同 updater 畫面上的重試。main-0.11.3-dev 起每次開機最多試 6 次（`AGNOS_FLASH_TRIES`，1 到 999），每次只刷一遍（`agnos.py --swap --flash-tries 1`，不再乘上 `agnos.py` 自己的 3 次），兩次之間從 10 秒起加倍等（10+20+40+80+160，共 310 秒）。每一遍裡，每個分區下載失敗會再試，最多 10 次、每次等 10 秒（`agnos.py` 的 `flash_agnos_update`，官方的行為）。所以網路一直不通時，最壞是約 60 次下載嘗試、6×100 秒加上前面的 310 秒，共約 910 秒（另加每次連線本身的逾時）；下載都成功但驗證不過時，是 6 次完整下載（整個 AGNOS 約 1 GB）。都失敗就用現有的 AGNOS 照常啟動 openpilot，下次開機再試：刷的是另一個 slot，驗證完才切換，正在用的這個沒動過。以前會一直試下去，停在開機 logo，只能用 USB 重刷。

AGNOS 20 的 modem 服務（`/usr/comma/modem.py`）是為 3X/four 寫的，在 C3 的 EG25 上會打開 SIM 偵測（`AT+QSIMDET=1,0`），C3 沒接偵測腳位，數據機會當成 SIM 被拔掉，SIM 讀取都回 `+CME ERROR: 13`；20.7 另外會設成 ECM（`usbnet` 1，在較舊的 AGNOS 上 usb1 會搶走 WiFi 的預設路由，官方在 20.8 已整個退回 PPP）。數據機會一直記著這些設定，換 AGNOS 版本也還在。所以 `set_tici_gpios` 在放開 hub 之前，用 `/run` 裡的 drop-in 讓 modem 服務改跑 `top/system/hardware/tici_modem_service.py`，到下次重開為止：照跑 AGNOS 自己的 modem.py（20.8 是 PPP），只是 `_configure_modem` 不送 SIM 偵測，並在讀 SIM 之前把 20.7 留下的 ECM 和 SIM 偵測改回來（重置一次）。AGNOS 的 modem.py 如果在 `_configure_modem` 以外的地方動到這些設定（像 20.7 的資料設定），這個服務就不跑，數據機維持原狀：沒有行動網路，但不會變成 ECM。main-0.11.2 啟動時也會改回這兩個設定；更舊的分支沒有這個處理。換 AGNOS 版本時，要用新的 modem.py 重跑 `top/system/hardware/tests/test_tici_modem_service.py`（測試裡附了 20.8 的原檔）。

AGNOS 20 的 `boot.sh` 只替 3X/four 設定 GPIO：C3 的內建 panda 和數據機接在一顆 USB hub 後面，AGNOS 12.x 開機時會把 hub 的 reset（GPIO 30）拉高，20 沒做，所以 panda 進不了 DFU、數據機沒有 IMEI 而無法註冊。`launch_chffrplus.sh` 的 `set_tici_gpios` 補上 GPIO 30，並 export pigeond 要用的 u-blox 腳位（32、33）。註冊改等數據機的 IMEI（`top/system/hardware/tici_modem.py`），沒插 SIM 時直接問數據機；沒註冊成功的 C3 每次啟動都會再試。

官方 UI 改用 CPU 繪圖後（raylib `399a3d3`，openpilot `ed7db706d`），畫面交給顯示旋轉器（sde_rotator）轉成直向；C3 的舊 tici 核心上旋轉器曾經每格都回 EIO，螢幕出不來（AGNOS 20.4 起的 updater 畫面也一樣），到 AGNOS 20.8 同一台 C3 的旋轉器又能用了。`launch_chffrplus.sh` 在 C3 上編譯 `top/system/hardware/tici_rotator.c` 並 `LD_PRELOAD`：
- 預設交給旋轉器。msgq 每送一則訊息就用 SIGUSR2 叫醒訂閱的執行緒（UI 每秒幾百次），落在等旋轉完成的期間，核心就記一行 `<SDEROT_ERR> fail dqbuf ... r:-512` 再重等，每秒約 90 行，journald 吃掉約 10% 的核心、rlog 每分鐘多約 5 MB；等待期間先擋住 SIGUSR2，等完馬上送達。
- 旋轉器有一格失敗（raylib 丟掉那一格並重啟佇列），之後就改由 CPU 做同樣的旋轉，螢幕照樣出得來。實測 C3 用旋轉器時 UI 每格省約 12 ms CPU（87% → 70%）。
- `/data/tici_cpu_rotator` 一律用 CPU；`/data/tici_hw_rotator` 只用旋轉器、失敗也不換（測試用）；`/data/tici_display_rot180` 畫面再轉 180 度：raylib 設給旋轉器的角度加 180 再交給 driver，CPU 也照同樣的角度轉；driver 不接受時改由 CPU 轉（B-79，以前只有 CPU 轉）。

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
