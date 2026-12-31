# 測速點語音

`openpilot/selfdrive/ui/camera_voice.py` 播放，內容和時機寫在那裡。24 kHz、16 bit、單聲道；`soundd` 讀進來時轉成 48 kHz。

- 語音：用 [Kokoro](https://github.com/hexgrad/kokoro) v1.1-zh（模型 Apache-2.0，[sherpa-onnx](https://github.com/k2-fsa/sherpa-onnx) 的 `kokoro-multi-lang-v1_1`）在電腦上合成，說話者 3、速度約 1.05；再剪掉前後空白、調成一樣的音量。輸入文字用簡體（它的字典只有簡體）。
- 播放時（`louder()`）再去掉車機小喇叭播不出來的低音並加大音量，手機語音也一樣；音量由 `SpeedCameraVolume` 決定（`openpilot/selfdrive/ui/lib/sound_volume.py`），車內安靜時有下限，不像警示音會跟著變小。
- `passed.wav`、`fast.wav`：程式產生的兩個短音。

使用者可以在 topview 把整套換成自己手機的語音（例如台灣口音），存在車機的 `/data/media/0/camera_voice.npz`，不進 repo：`openpilot/selfdrive/ui/camera_voice_own.py`。

要加一句：用同一個說話者合成，檔名加進 `camera_voice.py` 的 `WORDS`，句子加進 `camera_voice_own.py` 的 `sentences()`。多了句子以後，使用者傳過的手機語音會不完整，改用內建的，topview 會提醒重傳；意思有現成的句子能代替時，寫進 `camera_voice_own.py` 的 `LATER`，就繼續用他的聲音；沒有能代替的寫進 `SINCE`，有那些字的整句改用內建的，其他句還是他的聲音（闖紅燈等取締的 12 句）。測試（`openpilot/selfdrive/ui/tests/test_camera_voice.py`）會檢查檔案和名單一致、速限資料裡的每一種速限都有聲音。
