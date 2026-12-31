import math
import numpy as np
import time
import wave


from openpilot.cereal import log, messaging
from openpilot.common.basedir import BASEDIR
from openpilot.common.constants import CV
from openpilot.common.filter_simple import FirstOrderFilter
from openpilot.common.realtime import Ratekeeper
from openpilot.common.utils import retry
from openpilot.common.swaglog import cloudlog

from openpilot.selfdrive.ui import camera_voice_own
from openpilot.selfdrive.ui.camera_voice import LANGUAGES, CameraAnnouncer, CameraVoice, TicketAnnouncer
from openpilot.selfdrive.ui.lib import sound_volume
from openpilot.system import micd
from openpilot.common.params import Params
from openpilot.common.hardware import HARDWARE

SAMPLE_RATE = 48000
SAMPLE_BUFFER = 4096 # (approx 100ms)
MAX_VOLUME = 1.0
MIN_VOLUME = 0.1
ALERT_RAMP_TIME = 4 # seconds to ramp critical alerts to max volume
ALERT_MAX_TIME = 8 # seconds before critical alerts switch to the max sound
SELFDRIVE_STATE_TIMEOUT = 5 # 5 seconds
FILTER_DT = 1. / (micd.SAMPLE_RATE / micd.FFT_SAMPLES)

AMBIENT_DB = 22 # DB where MIN_VOLUME is applied
DB_SCALE = 30 # AMBIENT_DB + DB_SCALE is where MAX_VOLUME is applied

VOLUME_BASE = 20
if HARDWARE.get_device_type() == "tizi":
  AMBIENT_DB = 30
  VOLUME_BASE = 10

AudibleAlert = log.SelfdriveState.AudibleAlert
AlertStatus = log.SelfdriveState.AlertStatus
# internal sound keys, not AudibleAlerts
CRITICAL_MAX = -1
DM_CRITICAL_MAX = -2


sound_list: dict[int, tuple[str, int | None, float]] = {
  # AudibleAlert, file name, play count (none for infinite)
  AudibleAlert.engage: ("engage.wav", 1, MAX_VOLUME),
  AudibleAlert.disengage: ("disengage.wav", 1, MAX_VOLUME),
  AudibleAlert.refuse: ("refuse.wav", 1, MAX_VOLUME),

  AudibleAlert.prompt: ("warning.wav", 1, MAX_VOLUME),
  AudibleAlert.promptRepeat: ("warning.wav", None, MAX_VOLUME),
  AudibleAlert.promptDistracted: ("dm_warning.wav", None, MAX_VOLUME),

  AudibleAlert.preAlert: ("pre_alert.wav", 1, MAX_VOLUME),

  AudibleAlert.warningSoft: ("critical.wav", None, MAX_VOLUME),
  AudibleAlert.warningImmediateSystem: ("critical.wav", None, MAX_VOLUME),
  AudibleAlert.warningImmediateUser: ("dm_critical.wav", None, MAX_VOLUME),
  CRITICAL_MAX: ("critical_max.wav", None, MAX_VOLUME),
  DM_CRITICAL_MAX: ("dm_critical_max.wav", None, MAX_VOLUME),

  AudibleAlert.engageBrakehold: ("engage_brakehold.wav", 1, MAX_VOLUME),  # TOP
}

# critical alerts ramp up in volume, then switch to their max sound
critical_max_sounds = {
  AudibleAlert.warningSoft: CRITICAL_MAX,
  AudibleAlert.warningImmediateSystem: CRITICAL_MAX,
  AudibleAlert.warningImmediateUser: DM_CRITICAL_MAX,
}

# TOP: never quieter than soundd has them (AlertVolume), nor any other sound of an alert that's shown orange or red: steering that
# stops for a moment, a car in the blind spot and a lane departure share theirs with what isn't a warning. preAlert is the first for
# a driver who looks away
MUST_BE_HEARD = {AudibleAlert.promptRepeat, AudibleAlert.promptDistracted, AudibleAlert.warningSoft, AudibleAlert.warningImmediateSystem,
                 AudibleAlert.warningImmediateUser, AudibleAlert.preAlert}

def check_selfdrive_timeout_alert(sm):
  ss_missing = time.monotonic() - sm.recv_time['selfdriveState']

  if ss_missing > SELFDRIVE_STATE_TIMEOUT:
    if sm['selfdriveState'].enabled and (ss_missing - SELFDRIVE_STATE_TIMEOUT) < 10:
      return True

  return False


class Soundd:
  def __init__(self):
    self.load_sounds()
    self.params = Params()

    self.current_alert = AudibleAlert.none
    self.current_sound = AudibleAlert.none
    self.current_volume = MIN_VOLUME
    self.current_sound_frame = 0
    self.must_be_heard = False  # TOP: the one being played

    self.ramp_start_volume = MIN_VOLUME
    self.ramp_start_time = 0.

    self.selfdrive_timeout_alert = False
    self.pending_stop = False

    self.spl_filter_weighted = FirstOrderFilter(0, 2.5, FILTER_DT, initialized=False)

    self.quiet_drive = False
    self.update_quiet_drive()

    # TOP: the speed camera ahead, in words
    self.camera_announcer, self.ticket_announcer = CameraAnnouncer(), TicketAnnouncer()
    _, own = camera_voice_own.load() or ("", {})  # the phone's voice, sent by topview
    self.camera_voice = CameraVoice(SAMPLE_RATE, own)
    self.camera_voice_on = False
    self.update_camera_voice_settings()
    self.alert_percent = sound_volume.percent(self.params, sound_volume.ALERTS)
    self.camera_percent = sound_volume.percent(self.params, sound_volume.CAMERA)

  def update_volumes(self, standing: bool):
    """TOP: read again while running. A change is heard, where nothing else sounds and the car stands still: on the road
    it's the sound of an alert, or of a camera passed, that isn't there (set from the phone, by a passenger)"""
    alert_percent, camera_percent = (sound_volume.percent(self.params, param) for param in (sound_volume.ALERTS, sound_volume.CAMERA))
    alerts, camera = alert_percent != self.alert_percent, camera_percent != self.camera_percent
    self.alert_percent, self.camera_percent = alert_percent, camera_percent
    if not standing or self.current_alert != AudibleAlert.none or self.camera_voice.playing:
      return
    if alerts:
      self.update_alert(AudibleAlert.prompt)
    elif camera:
      self.camera_voice.say(["camera"] if self.camera_voice.words else ["passed"], True)

  def update_camera_voice_settings(self):
    # TOP: read again while running, as QuietDrive
    self.camera_voice_on = self.params.get_bool("SpeedCameraVoice")
    self.camera_voice.words = self.params.get("LanguageSetting", return_default=True) in LANGUAGES

  def update_camera_voice(self, sm, now):
    """TOP: what there is to say of the speed camera ahead"""
    if not sm.updated['liveMapDataTOP']:
      return
    if not self.camera_voice_on or self.camera_percent == 0:  # turned on, or up from nothing, on the way to a camera: told of it then
      self.camera_announcer, self.ticket_announcer = CameraAnnouncer(), TicketAnnouncer()
      return
    if (lost := self.camera_voice.lost) is not None:  # an alert sounded instead: again, by where the car is now
      self.camera_voice.lost = None
      lost()
    car_state, plan = sm['carState'], sm['longitudinalPlanTOP']
    speed = max(car_state.vEgoCluster, car_state.vEgo) if sm.alive['carState'] else 0.
    offset = max(plan.speedLimit.resolver.speedLimitOffset, 0.) if sm.alive['longitudinalPlanTOP'] else 0.
    camera, enforcement = sm['liveMapDataTOP'].speedCamera, sm['liveMapDataTOP'].enforcement
    names, at_once = self.camera_announcer.update(camera, speed * CV.MS_TO_KPH, offset * CV.MS_TO_KPH, now)
    if names and not self.camera_voice.say(names, at_once, undo=self.camera_announcer.undo):
      self.camera_announcer.undo()
    # what else is fined for: after it, when there's nothing to be said of the camera
    names = self.ticket_announcer.update(enforcement, camera, speed * CV.MS_TO_KPH, now)
    if names and self.camera_voice.say(names, False, minor=True, undo=lambda: self.ticket_announcer.undo()):
      self.ticket_announcer.said(enforcement, now)

  def update_quiet_drive(self):
    # TOP: read again while running (once a second in soundd_thread), the toggle may change onroad
    try:
      self.quiet_drive = self.params.get_bool("QuietDrive")
    except Exception:
      self.quiet_drive = False

  def load_sounds(self):
    self.loaded_sounds: dict[int, np.ndarray] = {}

    # Load all sounds
    for sound in sound_list:
      filename, _, _ = sound_list[sound]

      with wave.open(BASEDIR + "/openpilot/selfdrive/assets/sounds/" + filename, 'r') as wavefile:
        assert wavefile.getnchannels() == 1
        assert wavefile.getsampwidth() == 2
        assert wavefile.getframerate() == SAMPLE_RATE

        length = wavefile.getnframes()
        self.loaded_sounds[sound] = np.frombuffer(wavefile.readframes(length), dtype=np.int16).astype(np.float32) / (2**16/2)

  def alert_sounds(self) -> bool:
    """TOP: whether an alert's sound is being played. One played once is over before its alert is"""
    if self.current_alert == AudibleAlert.none:
      return False
    num_loops = sound_list[self.current_alert][1]
    return num_loops is None or self.current_sound_frame < num_loops * len(self.loaded_sounds[self.current_sound])

  def get_sound_data(self, frames): # get "frames" worth of data from the current alert sound, looping when required

    ret = np.zeros(frames, dtype=np.float32)
    camera = self.camera_voice.frames(frames, held=self.alert_sounds())  # TOP: where no alert sounds
    if camera is not None:
      return camera * sound_volume.camera_volume(self.current_volume, self.camera_percent)

    if self.current_alert != AudibleAlert.none:
      num_loops = sound_list[self.current_alert][1]
      sound_data = self.loaded_sounds[self.current_sound]
      written_frames = 0

      current_sound_frame = self.current_sound_frame % len(sound_data)
      loops = self.current_sound_frame // len(sound_data)

      while written_frames < frames and (num_loops is None or loops < num_loops):
        available_frames = sound_data.shape[0] - current_sound_frame
        frames_to_write = min(available_frames, frames - written_frames)
        ret[written_frames:written_frames+frames_to_write] = sound_data[current_sound_frame:current_sound_frame+frames_to_write]
        written_frames += frames_to_write
        self.current_sound_frame += frames_to_write
        current_sound_frame = self.current_sound_frame % len(sound_data)
        loops = self.current_sound_frame // len(sound_data)
        if self.pending_stop and current_sound_frame == 0:
          self.current_alert = AudibleAlert.none
          self.pending_stop = False
          break

    # TOP: QuietDrive mutes the engage and disengage sounds alone, without touching current_volume: setting that to 0 kept
    # the next alerts silent until the microphone's sound pressure came back (never on a unit without one)
    if self.quiet_drive and self.current_alert in (AudibleAlert.engage, AudibleAlert.disengage):
      return ret * 0.
    return ret * sound_volume.alert_volume(self.current_volume, self.alert_percent, self.must_be_heard)  # TOP

  def callback(self, data_out: np.ndarray, frames: int, time, status) -> None:
    if status:
      cloudlog.warning(f"soundd stream over/underflow: {status}")
    data_out[:frames, 0] = self.get_sound_data(frames)

  def update_alert(self, new_alert, warning=False):
    current_alert_played_once = self.current_alert == AudibleAlert.none or self.current_sound_frame >= len(self.loaded_sounds[self.current_sound])
    # let looping sounds finish the current loop instead of cutting off mid tone
    if new_alert == AudibleAlert.none and self.current_alert != AudibleAlert.none and sound_list[self.current_alert][1] is None:
      if current_alert_played_once:
        self.pending_stop = True
      else:
        self.current_alert = AudibleAlert.none
        self.current_sound_frame = 0
      return
    self.pending_stop = False
    if warning and self.current_alert == new_alert:  # with the sound that's being played
      self.must_be_heard = True
    if self.current_alert != new_alert and (new_alert != AudibleAlert.none or current_alert_played_once):
      self.must_be_heard = warning or new_alert in MUST_BE_HEARD
      if new_alert in critical_max_sounds:
        self.ramp_start_volume = self.current_volume
        self.ramp_start_time = time.monotonic()
      self.current_alert = new_alert
      self.current_sound = new_alert
      self.current_sound_frame = 0

  def get_audible_alert(self, sm):
    if sm.updated['selfdriveState']:
      new_alert = sm['selfdriveState'].alertSound.raw
      self.update_alert(new_alert, sm['selfdriveState'].alertStatus != AlertStatus.normal)
    elif check_selfdrive_timeout_alert(sm):
      self.update_alert(AudibleAlert.warningImmediateSystem)
      self.selfdrive_timeout_alert = True
    elif self.selfdrive_timeout_alert:
      self.update_alert(AudibleAlert.none)
      self.selfdrive_timeout_alert = False

  def calculate_volume(self, weighted_db):
    volume = ((weighted_db - AMBIENT_DB) / DB_SCALE) * (MAX_VOLUME - MIN_VOLUME) + MIN_VOLUME
    return math.pow(VOLUME_BASE, (np.clip(volume, MIN_VOLUME, MAX_VOLUME) - 1))

  @retry(attempts=10, delay=3)
  def get_stream(self, sd):
    # reload sounddevice to reinitialize portaudio
    sd._terminate()
    sd._initialize()
    return sd.OutputStream(channels=1, samplerate=SAMPLE_RATE, callback=self.callback, blocksize=SAMPLE_BUFFER)

  def soundd_thread(self):
    # sounddevice must be imported after forking processes
    import sounddevice as sd
    micd.patch_sounddevice(sd)

    sm = messaging.SubMaster(['selfdriveState', 'soundPressure', 'liveMapDataTOP', 'carState', 'longitudinalPlanTOP'])

    with self.get_stream(sd) as stream:
      rk = Ratekeeper(20)

      cloudlog.info(f"soundd stream started: {stream.samplerate=} {stream.channels=} {stream.dtype=} {stream.device=}, {stream.blocksize=}")
      while True:
        sm.update(0)

        # freeze volume during alerts to avoid mic feedback increasing volume
        if sm.updated['soundPressure']:
          self.spl_filter_weighted.update(sm["soundPressure"].soundPressureWeightedDb)
          if self.current_alert == AudibleAlert.none and not self.camera_voice.playing:
            self.current_volume = self.calculate_volume(float(self.spl_filter_weighted.x))

        if rk.frame % 20 == 0:
          self.update_quiet_drive()
          self.update_camera_voice_settings()
          self.update_volumes(standing=sm.alive['carState'] and sm['carState'].standstill)

        self.get_audible_alert(sm)
        self.update_camera_voice(sm, time.monotonic())

        if self.current_alert in critical_max_sounds:
          elapsed = time.monotonic() - self.ramp_start_time
          ramp_vol = float(np.interp(elapsed, [0, ALERT_RAMP_TIME], [self.ramp_start_volume, MAX_VOLUME]))
          self.current_volume = max(self.current_volume, ramp_vol)
          max_sound = critical_max_sounds[self.current_alert]
          if elapsed >= ALERT_MAX_TIME and self.current_sound != max_sound:
            self.current_sound = max_sound
            self.current_sound_frame = 0

        rk.keep_time()

        assert stream.active


def main():
  s = Soundd()
  s.soundd_thread()


if __name__ == "__main__":
  main()
